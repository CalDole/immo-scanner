"""Bodenrichtwerte (land values per m²) for listings and for the Demographics map.

Nothing here imports Streamlit. Every query returns an empty frame while the
`bodenrichtwerte` table is missing, so the pages can show a hint instead of failing.
"""

import html
import json
import logging
import math
from collections.abc import Mapping
from typing import Any

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from immo_scanner.db.session import get_engine

log = logging.getLogger(__name__)

# Residential zones: Wohngebiet. Mixed zones (M1, M2) come next for a listing.
RESIDENTIAL = ("W",)

_ZONE_COLUMNS = [
    "brwid",
    "brw",
    "nutzung",
    "nutzung_code",
    "gfz",
    "stichtag",
    "bezirk",
    "beitragszustand",
]
_LISTING_COLUMNS = [*_ZONE_COLUMNS, "primary_zone"]
_MAP_COLUMNS = ["area_id", "name", "bezirk", "value", "nutzung_code", "gfz", "geometry"]
_MEAN_COLUMNS = ["area_id", "value", "zones"]

_LISTING_SQL = """
SELECT b.brwid, b.brw, b.nutzung, b.nutzung_code, b.gfz, b.stichtag, b.bezirk,
       b.beitragszustand
FROM bodenrichtwerte b
JOIN listings l ON ST_Contains(b.geom, l.geom)
WHERE l.id = :id AND l.geom IS NOT NULL
ORDER BY
    CASE
        WHEN b.nutzung_code = 'W' THEN 0
        WHEN b.nutzung_code LIKE 'M%' THEN 1
        ELSE 2
    END,
    b.brw DESC,
    b.brwid
"""

_ZONES_SQL = """
SELECT brwid AS area_id, COALESCE(nutzung, '') AS name, COALESCE(bezirk, '') AS bezirk,
       brw AS value, nutzung_code, gfz,
       ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.00003), 5) AS geometry
FROM bodenrichtwerte
WHERE nutzung_code = ANY(:codes)
ORDER BY brwid
"""

_CODES_SQL = """
SELECT nutzung_code, MIN(nutzung) AS nutzung, COUNT(*) AS zones
FROM bodenrichtwerte
WHERE nutzung_code IS NOT NULL
GROUP BY nutzung_code
ORDER BY COUNT(*) DESC, nutzung_code
"""

# Area-weighted mean of the zones inside each Planungsraum.
_MEANS_SQL = """
WITH hit AS (
    SELECT
        p.plr_id,
        b.brw,
        ST_Area(
            ST_CollectionExtract(
                ST_Intersection(ST_MakeValid(p.geom), ST_MakeValid(b.geom)), 3
            )::geography
        ) AS area
    FROM lor_planungsraeume p
    JOIN bodenrichtwerte b ON ST_Intersects(p.geom, b.geom)
    WHERE b.nutzung_code = ANY(:codes)
)
SELECT plr_id AS area_id,
       ROUND((SUM(brw * area) / NULLIF(SUM(area), 0))::numeric, 0)::float8 AS value,
       COUNT(*) AS zones
FROM hit
WHERE area > 0
GROUP BY plr_id
"""


def load_for_listing(listing_id: int) -> pd.DataFrame:
    """All zones that contain the listing's point, the best match first.

    Residential zones (W) come first, then mixed zones (M), then the rest; within a
    group the higher value comes first. `primary_zone` marks the first row. The frame is
    empty without a point, without a hit or while the table is not loaded.
    """
    frame = _read(_LISTING_SQL, {"id": listing_id})
    if frame is None or frame.empty:
        return pd.DataFrame(columns=_LISTING_COLUMNS)
    frame["primary_zone"] = [index == 0 for index in range(len(frame))]
    return frame


def load_nutzungen() -> pd.DataFrame:
    """Zone count per Nutzung code, largest first, with the first full label seen."""
    frame = _read(_CODES_SQL)
    if frame is None:
        return pd.DataFrame(columns=["nutzung_code", "nutzung", "zones"])
    return frame


def load_zones(codes: tuple[str, ...] | list[str] = RESIDENTIAL) -> pd.DataFrame:
    """Simplified zone polygons: area_id (the zone id), name, bezirk, value, geometry."""
    frame = _read(_ZONES_SQL, {"codes": list(codes)})
    if frame is None:
        return pd.DataFrame(columns=_MAP_COLUMNS)
    frame["geometry"] = frame["geometry"].map(
        lambda raw: json.loads(raw) if isinstance(raw, str) else None
    )
    frame = frame[frame["geometry"].map(lambda geom: isinstance(geom, dict))]
    frame["area_id"] = frame["area_id"].astype(str)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame.reset_index(drop=True)


def plr_means(codes: tuple[str, ...] | list[str] = RESIDENTIAL) -> pd.DataFrame:
    """area_id, value, zones: the area-weighted mean Bodenrichtwert per Planungsraum.

    Only the zones with a Nutzung in `codes` count. A Planungsraum without such a
    zone is left out.
    """
    frame = _read(_MEANS_SQL, {"codes": list(codes)})
    if frame is None:
        return pd.DataFrame(columns=_MEAN_COLUMNS)
    frame["area_id"] = frame["area_id"].astype(str)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame


def zone_tooltips(zones: pd.DataFrame) -> dict[str, str]:
    """Tooltip HTML per zone id: value, Nutzung and GFZ."""
    tooltips = {}
    for record in zones.itertuples(index=False):
        value = _number(record.value)
        lines = [f"Bodenrichtwert: {_eur(value)}/m²" if value is not None else "no data"]
        if record.name:
            lines.append(html.escape(str(record.name)))
        gfz = _number(getattr(record, "gfz", None))
        if gfz is not None:
            lines.append(f"GFZ {gfz:g}")
        tooltips[record.area_id] = "<br/>".join(lines)
    return tooltips


def brw_facts(zones: pd.DataFrame, price_per_m2: object = None) -> list[tuple[str, str]]:
    """Label and value pairs for the Flat page from `load_for_listing`.

    The first row is the zone the flat lies in. The asking price per m² of living space is
    set against the Bodenrichtwert, a land price, only to give a sense of scale.
    """
    if zones.empty:
        return []
    main = zones.iloc[0]
    value = _number(main.get("brw"))
    pairs: list[tuple[str, str]] = []
    if value is not None:
        pairs.append(("Bodenrichtwert", f"{_eur(value)} per m² of land"))
    if main.get("nutzung"):
        pairs.append(("Nutzung", str(main["nutzung"])))
    gfz = _number(main.get("gfz"))
    if gfz is not None:
        pairs.append(("GFZ", f"{gfz:g}"))
    stichtag = main.get("stichtag")
    if stichtag is not None and not pd.isna(stichtag):
        day = stichtag.strftime("%d.%m.%Y") if hasattr(stichtag, "strftime") else str(stichtag)
        pairs.append(("Stichtag", day))
    if main.get("beitragszustand"):
        pairs.append(("Beitragszustand", str(main["beitragszustand"])))
    price = _number(price_per_m2)
    if value and price is not None and value > 0:
        pairs.append(("Asking price per m² against it", f"{price / value:.1f} ×"))
    others = [
        f"{_eur(_number(row['brw']))}/m² ({row['nutzung']})"
        for _, row in zones.iloc[1:].iterrows()
        if _number(row.get("brw")) is not None and row.get("nutzung")
    ]
    if others:
        pairs.append(("Also inside", ", ".join(others)))
    return pairs


def _eur(value: float | None) -> str:
    return "–" if value is None else f"{value:,.0f} €".replace(",", ".")


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _read(query: str, params: Mapping[str, Any] | None = None) -> pd.DataFrame | None:
    try:
        with get_engine().connect() as conn:
            return pd.read_sql(text(query), conn, params=dict(params or {}))
    except ProgrammingError as exc:
        if not _missing_table(exc):
            raise
        log.info("Bodenrichtwerte are not loaded")
        return None


def _missing_table(exc: ProgrammingError) -> bool:
    """True when Postgres reports that `bodenrichtwerte` itself is absent."""
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate != "42P01":
        return False
    diag = getattr(orig, "diag", None)
    primary = getattr(diag, "message_primary", None) or str(orig or "")
    return 'relation "bodenrichtwerte"' in primary
