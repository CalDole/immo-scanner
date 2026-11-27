"""Berlin Bodenrichtwertzonen from the Geoportal WFS (Gutachterausschuss, Stichtag 1.1.2025).

A Bodenrichtwert is the average price in € per m² of land for a zone, not for a flat.
The service returns every zone in one GeoJSON page. A page with fewer features than the
service promised is refused.
"""

import json
import logging
from datetime import date, datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from immo_scanner.config import get_settings
from immo_scanner.db.models import Bodenrichtwert
from immo_scanner.db.session import session_scope
from immo_scanner.reference.common import read_geo, to_multipolygon
from immo_scanner.reference.download import download

log = logging.getLogger(__name__)

_BLANK = {"", "none", "null", "nan"}
_REQUIRED = ("brwid", "brw", "nutzung")


def nutzung_code(nutzung: str | None) -> str | None:
    """The code before the dash: `W - Wohngebiet` is `W`, `SF-KGA - Sonstige ...` is `SF-KGA`."""
    if not nutzung:
        return None
    return nutzung.split(" - ", 1)[0].strip() or None


def zone_rows(gdf: gpd.GeoDataFrame) -> list[dict]:
    """Map the WFS layer `brw_2025_vector` to table rows. Zones without a value are skipped."""
    missing = [name for name in _REQUIRED if name not in gdf.columns]
    if missing:
        raise ValueError(
            f"Bodenrichtwerte file is missing {missing}; columns are {list(gdf.columns)}"
        )
    rows: list[dict] = []
    seen: set[str] = set()
    for _, row in gdf.iterrows():
        key = _text(row.get("brwid"))
        value = _number(row.get("brw"))
        geom = row.geometry
        if not key or key in seen or value is None or geom is None or geom.is_empty:
            continue
        seen.add(key)
        nutzung = _text(row.get("nutzung"))
        rows.append(
            {
                "brwid": key,
                "brw": value,
                "nutzung": nutzung,
                "nutzung_code": nutzung_code(nutzung),
                "gfz": _number(row.get("gfz")),
                "stichtag": _date(row.get("stichtag")),
                "bezirk": _text(row.get("bezirk")),
                "beitragszustand": _text(row.get("beitragszustand")),
                "geom": to_multipolygon(geom),
            }
        )
    return rows


def require_complete(path: Path) -> None:
    """Refuse a GeoJSON page that returned fewer features than the WFS promised."""
    found, expected = _feature_counts(path)
    if found is not None and expected is not None and found < expected:
        raise RuntimeError(
            f"Bodenrichtwerte download has {found} of {expected} zones. The WFS page was truncated."
        )


def load_bodenrichtwerte(file: Path | None = None) -> int:
    """Download the zones and replace the table."""
    settings = get_settings()
    path = file or download(
        settings.bodenrichtwerte_wfs_url,
        settings.reference_dir / "bodenrichtwerte.geojson",
    )
    try:
        require_complete(path)
    except RuntimeError:
        # A truncated page must not stay cached, or the next run would refuse it again.
        if file is None:
            path.unlink(missing_ok=True)
        raise
    rows = zone_rows(read_geo(path))
    if not rows:
        raise RuntimeError(f"No Bodenrichtwerte parsed from {path}")
    with session_scope() as session:
        session.execute(delete(Bodenrichtwert))
        session.execute(insert(Bodenrichtwert), rows)
    log.info("Loaded %d Bodenrichtwertzonen", len(rows))
    return len(rows)


def _feature_counts(path: Path) -> tuple[int | None, int | None]:
    """Features in a GeoJSON file, and `numberMatched` when the WFS sent one."""
    if path.suffix.lower() not in {".json", ".geojson"}:
        return None, None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None, None
    if not isinstance(payload, dict):
        return None, None
    features = payload.get("features")
    found = len(features) if isinstance(features, list) else None
    matched = payload.get("numberMatched")
    try:
        expected = int(matched) if matched is not None else None
    except (TypeError, ValueError):
        expected = None
    return found, expected


def _blank(value: object) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _text(value: object) -> str | None:
    if _blank(value):
        return None
    text = str(value).strip()
    return None if text.casefold() in _BLANK else text


def _number(value: object) -> float | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _date(value: object) -> date | None:
    text = _text(value)
    if text is None:
        return None
    for fmt, raw in (("%Y-%m-%d", text[:10]), ("%d.%m.%Y", text)):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None
