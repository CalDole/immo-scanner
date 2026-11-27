"""Bodenrichtwert rows from the Geoportal WFS and the Flat page facts, without the network."""

import json
from datetime import date

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from immo_scanner.explore.bodenrichtwerte import brw_facts, zone_tooltips
from immo_scanner.reference.bodenrichtwerte import nutzung_code, require_complete, zone_rows


def test_nutzung_code_is_the_part_before_the_dash():
    assert nutzung_code("W - Wohngebiet") == "W"
    assert nutzung_code("SF-KGA - Sonstige Flächen - Kleingartenfläche") == "SF-KGA"
    assert nutzung_code(None) is None


def test_zone_rows_map_wfs_columns_and_skip_unusable_zones():
    frame = gpd.GeoDataFrame(
        {
            "brwid": ["1002", "1005", "1006", "1002"],
            "brw": [400, 3500.0, None, 999],
            "nutzung": ["W - Wohngebiet", "M1 - Kerngebiet", "W - Wohngebiet", "W - Wohngebiet"],
            "gfz": [0.7, None, 1.2, 0.7],
            "stichtag": ["2025-01-01", "2025-01-01", "2025-01-01", "2025-01-01"],
            "bezirk": ["Spandau", "Mitte", "Mitte", "Mitte"],
            "beitragszustand": ["Beitragsfrei nach BauGB", None, None, None],
        },
        geometry=[
            box(13.20, 52.56, 13.21, 52.57),
            box(13.34, 52.51, 13.35, 52.52),
            box(13.40, 52.50, 13.41, 52.51),
            box(13.20, 52.56, 13.21, 52.57),
        ],
        crs="EPSG:4326",
    )
    rows = zone_rows(frame)
    # No value and a repeated id are dropped.
    assert [row["brwid"] for row in rows] == ["1002", "1005"]
    assert rows[0]["brw"] == 400.0
    assert rows[0]["nutzung_code"] == "W"
    assert rows[0]["gfz"] == 0.7
    assert rows[0]["stichtag"] == date(2025, 1, 1)
    assert rows[0]["beitragszustand"] == "Beitragsfrei nach BauGB"
    assert rows[1]["nutzung_code"] == "M1"
    assert rows[1]["gfz"] is None
    assert rows[1]["beitragszustand"] is None
    assert rows[0]["geom"] is not None


def test_zone_rows_need_the_value_column():
    frame = gpd.GeoDataFrame(
        {"brwid": ["1"], "nutzung": ["W - Wohngebiet"]},
        geometry=[box(13.2, 52.5, 13.3, 52.6)],
        crs="EPSG:4326",
    )
    with pytest.raises(ValueError, match="brw"):
        zone_rows(frame)


def test_truncated_download_is_refused(tmp_path):
    path = tmp_path / "brw.geojson"
    path.write_text(
        json.dumps({"type": "FeatureCollection", "numberMatched": 1619, "features": []}),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="1619"):
        require_complete(path)


def _zones() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "brw": 4000.0,
                "nutzung": "W - Wohngebiet",
                "gfz": 2.5,
                "stichtag": date(2025, 1, 1),
                "beitragszustand": "Beitragsfrei nach BauGB",
            },
            {
                "brw": 6000.0,
                "nutzung": "M1 - Kerngebiet",
                "gfz": None,
                "stichtag": date(2025, 1, 1),
                "beitragszustand": None,
            },
        ]
    )


def test_facts_describe_the_first_zone_and_compare_the_price():
    pairs = dict(brw_facts(_zones(), 8000.0))
    assert pairs["Bodenrichtwert"] == "4.000 € per m² of land"
    assert pairs["Nutzung"] == "W - Wohngebiet"
    assert pairs["GFZ"] == "2.5"
    assert pairs["Stichtag"] == "01.01.2025"
    assert pairs["Asking price per m² against it"] == "2.0 ×"
    assert "6.000 €/m² (M1 - Kerngebiet)" in pairs["Also inside"]


def test_facts_without_zone_or_price():
    assert brw_facts(pd.DataFrame()) == []
    labels = [label for label, _ in brw_facts(_zones(), None)]
    assert "Asking price per m² against it" not in labels


def test_tooltips_escape_the_nutzung():
    zones = pd.DataFrame(
        [{"area_id": "1", "name": "W <b>x</b>", "bezirk": "Mitte", "value": 1500.0, "gfz": 1.0}]
    )
    text = zone_tooltips(zones)["1"]
    assert "1.500 €/m²" in text
    assert "&lt;b&gt;" in text
    assert "GFZ 1" in text
