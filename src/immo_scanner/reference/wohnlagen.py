"""Wohnlagen nach Adressen zum Berliner Mietspiegel 2026, from the Geoportal WFS.

About 400,000 address points, each with its Wohnlage (einfach, mittel, gut) and whether
it counts as West or Ost for the 1973 to 1990 rows. The service returns them page by
page. A run that ends with fewer addresses than the service promised writes nothing.
"""

import json
import logging
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import delete, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from immo_scanner.config import get_settings
from immo_scanner.db.models import AreaIndicator, MietspiegelWohnlage
from immo_scanner.db.session import session_scope
from immo_scanner.enrich.wohnlage import apply_wohnlage, house_number
from immo_scanner.reference.mietspiegel import (
    OST,
    WOHNLAGEN,
    YEAR,
    normalize_region,
    normalize_wohnlage,
)
from immo_scanner.reference.milieuschutz import street_key

log = logging.getLogger(__name__)

TOPIC = "mietspiegel"
SOURCE = f"Mietspiegel {YEAR} (Wohnlagen nach Adressen)"
_INSERT_CHUNK = 10000
_RETRIES = 3

INDICATORS = {
    "einfach": ("wohnlage_einfach_pct", "Wohnlage einfach"),
    "mittel": ("wohnlage_mittel_pct", "Wohnlage mittel"),
    "gut": ("wohnlage_gut_pct", "Wohnlage gut"),
}
OST_INDICATOR = ("wohnlage_ost_pct", "Addresses on the Ost table (1973 to 1990)")

_PLR_COUNTS_SQL = text(
    """
    SELECT p.plr_id, w.wol, w.region, count(*) AS n
    FROM mietspiegel_wohnlagen w
    JOIN lor_planungsraeume p ON ST_Contains(p.geom, w.geom)
    GROUP BY p.plr_id, w.wol, w.region
    """
)


def feature_row(feature: Mapping[str, Any]) -> dict | None:
    """One GeoJSON feature as a table row, or None without key, street, Wohnlage or point."""
    props = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    coords = geometry.get("coordinates") if geometry.get("type") == "Point" else None
    key = _text(props.get("schluessel"))
    street = _text(props.get("strasse"))
    wol = normalize_wohnlage(props.get("wol"))
    if not key or not street or wol is None or not coords or len(coords) < 2:
        return None
    lon, lat = float(coords[0]), float(coords[1])
    hnr = _text(props.get("hnr"))
    return {
        "schluessel": key,
        "plz": _text(props.get("plz")),
        "strasse": street,
        "street_key": street_key(street),
        "hnr": (hnr.lstrip("0") or hnr) if hnr else None,
        "house_number": house_number(hnr),
        "wol": wol,
        "region": normalize_region(props.get("stadtteil")),
        "bezirk": _text(props.get("bezname")),
        "plr_name": _text(props.get("plr_name")),
        "geom": f"SRID=4326;POINT({lon} {lat})",
    }


def page_url(base: str, start: int, count: int) -> str:
    return f"{base}&SORTBY=schluessel&COUNT={count}&STARTINDEX={start}"


def fetch_pages(base: str, page_size: int) -> Iterator[tuple[list[dict], int | None]]:
    """Feature pages in key order, each with the service's `numberMatched`."""
    settings = get_settings()
    start = 0
    with httpx.Client(timeout=600, headers={"User-Agent": settings.http_contact_agent}) as client:
        while True:
            payload = _get_json(client, page_url(base, start, page_size))
            features = payload.get("features") or []
            yield features, _int(payload.get("numberMatched"))
            if len(features) < page_size:
                return
            start += len(features)


def read_file(path: Path) -> tuple[list[dict], int | None]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("features") or [], _int(payload.get("numberMatched"))


def plr_share_rows(counts: Iterator[Mapping[str, Any]] | list) -> list[dict]:
    """Wohnlage shares and the Ost share per Planungsraum, as area_indicators rows."""
    per_plr: dict[str, dict[str, int]] = {}
    for row in counts:
        plr_id = str(row["plr_id"])
        bucket = per_plr.setdefault(plr_id, {"total": 0, OST: 0, **dict.fromkeys(WOHNLAGEN, 0)})
        n = int(row["n"])
        bucket["total"] += n
        if row["wol"] in WOHNLAGEN:
            bucket[row["wol"]] += n
        if row["region"] == OST:
            bucket[OST] += n
    base = {
        "level": "plr",
        "topic": TOPIC,
        "unit": "pct",
        "ref_date": str(YEAR),
        "source": SOURCE,
    }
    rows = []
    for plr_id, bucket in sorted(per_plr.items()):
        total = bucket["total"]
        if not total:
            continue
        pairs = [(INDICATORS[wol], bucket[wol]) for wol in WOHNLAGEN] + [
            (OST_INDICATOR, bucket[OST])
        ]
        for (indicator, label), count in pairs:
            rows.append(
                {
                    **base,
                    "area_id": plr_id,
                    "indicator": indicator,
                    "label": label,
                    "value": round(count / total * 100, 1),
                }
            )
    return rows


def store_plr_shares(session: Session) -> int:
    rows = plr_share_rows(session.execute(_PLR_COUNTS_SQL).mappings().all())
    session.execute(delete(AreaIndicator).where(AreaIndicator.topic == TOPIC))
    if rows:
        session.execute(insert(AreaIndicator), rows)
    return len(rows)


def load_wohnlagen(file: Path | None = None) -> int:
    """Replace the address table, the Planungsraum shares, and every listing's Wohnlage."""
    settings = get_settings()
    pages = (
        iter([read_file(file)])
        if file
        else fetch_pages(settings.wohnlagen_wfs_url, settings.wohnlagen_page_size)
    )
    seen: set[str] = set()
    expected: int | None = None
    with session_scope() as session:
        session.execute(delete(MietspiegelWohnlage))
        for features, matched in pages:
            expected = matched if matched is not None else expected
            rows = []
            for feature in features:
                row = feature_row(feature)
                if row is not None and row["schluessel"] not in seen:
                    seen.add(row["schluessel"])
                    rows.append(row)
            for start in range(0, len(rows), _INSERT_CHUNK):
                session.execute(insert(MietspiegelWohnlage), rows[start : start + _INSERT_CHUNK])
            log.info("Wohnlagen: %d addresses so far", len(seen))
        if not seen:
            raise RuntimeError("No Wohnlagen parsed")
        require_complete(len(seen), expected)
        shares = store_plr_shares(session)
        changed = apply_wohnlage(session)
    log.info("Stored %d Planungsraum Wohnlage shares, updated %d listings", shares, changed)
    with session_scope() as session:
        session.execute(text("REFRESH MATERIALIZED VIEW listing_features"))
    return len(seen)


def require_complete(found: int, expected: int | None, tolerance: float = 0.99) -> None:
    """Refuse a load that kept clearly fewer addresses than the service reported.

    A few features without a Wohnlage or point are dropped, so 99% is enough.
    """
    if expected and found < expected * tolerance:
        raise RuntimeError(f"Wohnlagen download has {found} of {expected} addresses")


def _get_json(client: httpx.Client, url: str) -> dict:
    for attempt in range(1, _RETRIES + 1):
        try:
            response = client.get(url)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, json.JSONDecodeError):
            if attempt == _RETRIES:
                raise
            log.warning("Wohnlagen page failed, retrying (%d/%d)", attempt, _RETRIES)
            time.sleep(5 * attempt)
    raise RuntimeError("unreachable")


def _int(value: object) -> int | None:
    try:
        return int(value) if value is not None else None  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _text(value: object) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None
