"""Mietspiegel Wohnlage for each listing.

The street and house number decide when they match an address of the Wohnlagen list.
Otherwise a listing with a building or street point takes the most common Wohnlage within
75 m, and then the most common one in its Planungsraum. A listing located only by postcode
takes the most common Wohnlage of that postcode, and one located only by district that of
its Bezirk. West/Ost, which picks the 1973 to 1990 rows, comes from the same addresses.
"""

import logging
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from immo_scanner.db.models import Listing
from immo_scanner.reference.mietspiegel import WOHNLAGEN
from immo_scanner.reference.milieuschutz import address_parts, street_key

log = logging.getLogger(__name__)

ADDRESS = "address"
NEARBY = "nearby"
AREA = "area"
POSTCODE = "postcode"
DISTRICT = "district"
NEARBY_RADIUS_M = 75
# A point this precise stands for the building or at least its street.
POINT_PRECISIONS = ("source", "exact", "street")
# Ties go to the middle class, then the others in table order.
_TIE_ORDER = ("mittel", "einfach", "gut")

_HOUSE_NUMBER = re.compile(r"\d+")

_ANY_ADDRESS_SQL = text("SELECT EXISTS (SELECT 1 FROM mietspiegel_wohnlagen)")
_STREET_ROWS_SQL = text(
    """
    SELECT street_key, house_number, plz, wol, region
    FROM mietspiegel_wohnlagen
    WHERE street_key = ANY(:keys) AND house_number IS NOT NULL
    """
)
_NEARBY_SQL = text(
    """
    SELECT l.id, w.wol, w.region, count(*) AS n
    FROM listings l
    JOIN mietspiegel_wohnlagen w
      ON ST_DWithin(w.geom, l.geom, 0.002)
     AND ST_DWithin(w.geom::geography, l.geom::geography, :radius)
    WHERE l.id = ANY(:ids) AND l.geom IS NOT NULL
    GROUP BY l.id, w.wol, w.region
    """
)
_AREA_SQL = text(
    """
    SELECT l.id, w.wol, w.region, count(*) AS n
    FROM listings l
    JOIN LATERAL (
        SELECT p.geom FROM lor_planungsraeume p WHERE ST_Contains(p.geom, l.geom) LIMIT 1
    ) p ON true
    JOIN mietspiegel_wohnlagen w ON ST_Contains(p.geom, w.geom)
    WHERE l.id = ANY(:ids) AND l.geom IS NOT NULL
    GROUP BY l.id, w.wol, w.region
    """
)
_POSTCODE_SQL = text(
    """
    SELECT plz AS key, wol, region, count(*) AS n
    FROM mietspiegel_wohnlagen
    WHERE plz = ANY(:keys)
    GROUP BY plz, wol, region
    """
)
_LISTING_BEZIRK_SQL = text(
    """
    SELECT l.id, p.bezirk
    FROM listings l
    JOIN LATERAL (
        SELECT p.bezirk FROM lor_planungsraeume p WHERE ST_Contains(p.geom, l.geom) LIMIT 1
    ) p ON true
    WHERE l.id = ANY(:ids) AND l.geom IS NOT NULL
    """
)
_BEZIRK_SQL = text(
    """
    SELECT bezirk AS key, wol, region, count(*) AS n
    FROM mietspiegel_wohnlagen
    WHERE bezirk = ANY(:keys)
    GROUP BY bezirk, wol, region
    """
)

Counts = Iterable[tuple[str | None, str | None, int]]
Candidate = tuple[str | None, str | None, str | None]


def house_number(value: object) -> int | None:
    """The numeric part of a WFS house number: `001` is 1, `012A` is 12."""
    if value is None:
        return None
    match = _HOUSE_NUMBER.search(str(value))
    return int(match.group(0)) if match else None


def majority(counts: Counts) -> tuple[str, str | None] | None:
    """Most common Wohnlage and most common region, from (wol, region, count) rows."""
    by_wol: Counter[str] = Counter()
    by_region: Counter[str] = Counter()
    for wol, region, count in counts:
        if wol in WOHNLAGEN and count:
            by_wol[wol] += count
            if region:
                by_region[region] += count
    if not by_wol:
        return None
    wol = max(by_wol, key=lambda key: (by_wol[key], -_TIE_ORDER.index(key)))
    region = max(by_region, key=lambda key: (by_region[key], key)) if by_region else None
    return wol, region


class AddressIndex:
    """Wohnlagen keyed by (street key, house number), each with its postcode and region."""

    def __init__(self, rows: Iterable[Mapping[str, object]]) -> None:
        self.by_key: dict[tuple[str, int], list[Candidate]] = defaultdict(list)
        for row in rows:
            number = row.get("house_number")
            key = row.get("street_key")
            if key and isinstance(number, int):
                self.by_key[(str(key), number)].append(
                    (_text(row.get("plz")), _text(row.get("wol")), _text(row.get("region")))
                )

    def match(
        self, address: str | None, postcode: str | None = None
    ) -> tuple[str, str | None] | None:
        """Wohnlage for a crawled address, or None when no street and number match.

        A range such as `27/29` counts every number in it. With several postcodes for
        the same street and number, the listing's postcode picks among them.
        """
        if not address:
            return None
        found: list[Candidate] = []
        for street, numbers, _looks_like_street in address_parts(address):
            key = street_key(street)
            for number in numbers:
                candidates = self.by_key.get((key, number), [])
                if postcode:
                    same = [item for item in candidates if item[0] == postcode]
                    candidates = same or candidates
                found.extend(candidates)
        return majority((wol, region, 1) for _plz, wol, region in found)


def street_keys(addresses: Iterable[str | None]) -> list[str]:
    keys = {
        street_key(street)
        for address in addresses
        if address
        for street, numbers, _ in address_parts(address)
        if numbers
    }
    return sorted(key for key in keys if key)


def apply_wohnlage(session: Session, only_missing: bool = False) -> int:
    """Set Wohnlage, region and precision on listings. Returns how many changed.

    `only_missing` skips listings that already matched their address. Does nothing
    while the Wohnlagen list is not loaded.
    """
    if not _has_addresses(session):
        return 0
    query = select(Listing)
    if only_missing:
        query = query.where(or_(Listing.wohnlage.is_(None), Listing.wohnlage_precision != ADDRESS))
    listings: Sequence[Listing] = session.scalars(query).all()
    if not listings:
        return 0
    keys = street_keys(listing.address for listing in listings)
    rows = session.execute(_STREET_ROWS_SQL, {"keys": keys}).mappings().all() if keys else []
    index = AddressIndex(rows)

    results: dict[int, tuple[str, str | None, str]] = {}
    located: list[int] = []
    by_postcode: dict[int, str] = {}
    by_district: list[int] = []
    for listing in listings:
        hit = index.match(listing.address, listing.postcode)
        if hit is not None:
            results[listing.id] = (hit[0], hit[1], ADDRESS)
        elif listing.geom is not None and listing.geo_precision in POINT_PRECISIONS:
            located.append(listing.id)
        elif listing.postcode and listing.geo_precision != DISTRICT:
            by_postcode[listing.id] = listing.postcode
        elif listing.geom is not None:
            by_district.append(listing.id)
    for listing_id, hit in _grouped(session, _NEARBY_SQL, located).items():
        results[listing_id] = (hit[0], hit[1], NEARBY)
    rest = [listing_id for listing_id in located if listing_id not in results]
    for listing_id, hit in _grouped(session, _AREA_SQL, rest).items():
        results[listing_id] = (hit[0], hit[1], AREA)
    postcodes = _keyed(session, _POSTCODE_SQL, set(by_postcode.values()))
    for listing_id, postcode in by_postcode.items():
        if (hit := postcodes.get(postcode)) is not None:
            results[listing_id] = (hit[0], hit[1], POSTCODE)
    bezirk_of = (
        {
            int(row.id): row.bezirk
            for row in session.execute(_LISTING_BEZIRK_SQL, {"ids": by_district})
            if row.bezirk
        }
        if by_district
        else {}
    )
    bezirke = _keyed(session, _BEZIRK_SQL, set(bezirk_of.values()))
    for listing_id, bezirk in bezirk_of.items():
        if (hit := bezirke.get(bezirk)) is not None:
            results[listing_id] = (hit[0], hit[1], DISTRICT)

    changed = 0
    for listing in listings:
        wol, region, precision = results.get(listing.id, (None, None, None))
        if (listing.wohnlage, listing.wohnlage_region, listing.wohnlage_precision) != (
            wol,
            region,
            precision,
        ):
            listing.wohnlage = wol
            listing.wohnlage_region = region
            listing.wohnlage_precision = precision
            changed += 1
    return changed


def _grouped(session: Session, query, ids: list[int]) -> dict[int, tuple[str, str | None]]:
    if not ids:
        return {}
    params = {"ids": ids, "radius": NEARBY_RADIUS_M}
    counts: dict[int, list[tuple[str | None, str | None, int]]] = defaultdict(list)
    for row in session.execute(query, params):
        counts[int(row.id)].append((row.wol, row.region, int(row.n)))
    found = {}
    for listing_id, items in counts.items():
        hit = majority(items)
        if hit is not None:
            found[listing_id] = hit
    return found


def _keyed(session: Session, query, keys: set[str]) -> dict[str, tuple[str, str | None]]:
    if not keys:
        return {}
    counts: dict[str, list[tuple[str | None, str | None, int]]] = defaultdict(list)
    for row in session.execute(query, {"keys": sorted(keys)}):
        counts[str(row.key)].append((row.wol, row.region, int(row.n)))
    found = {}
    for key, items in counts.items():
        hit = majority(items)
        if hit is not None:
            found[key] = hit
    return found


def _has_addresses(session: Session) -> bool:
    try:
        with session.begin_nested():
            return bool(session.execute(_ANY_ADDRESS_SQL).scalar())
    except Exception:
        log.info("Mietspiegel Wohnlagen are not loaded")
        return False


def _text(value: object) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None
