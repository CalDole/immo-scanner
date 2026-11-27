import pytest

from immo_scanner.enrich.wohnlage import AddressIndex, house_number, majority, street_keys
from immo_scanner.reference.milieuschutz import street_key
from immo_scanner.reference.wohnlagen import feature_row, page_url, plr_share_rows, require_complete


def _feature(**props):
    base = {
        "schluessel": "0100001",
        "plz": "10115",
        "strasse": "Invalidenstraße",
        "hnr": "012A",
        "wol": "mittel",
        "stadtteil": "Ost",
        "bezname": "Mitte",
        "plr_name": "Oranienburger Straße",
    }
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [13.38, 52.53]},
        "properties": {**base, **props},
    }


def test_feature_row():
    row = feature_row(_feature())
    assert row is not None
    assert row["hnr"] == "12A"
    assert row["house_number"] == 12
    assert row["wol"] == "mittel"
    assert row["region"] == "Ost"
    assert row["bezirk"] == "Mitte"
    assert row["street_key"] == street_key("Invalidenstraße")
    assert row["geom"] == "SRID=4326;POINT(13.38 52.53)"


def test_feature_row_skips_incomplete_features():
    assert feature_row(_feature(wol="")) is None
    assert feature_row(_feature(strasse=None)) is None
    no_point = _feature()
    no_point["geometry"] = None
    assert feature_row(no_point) is None


def test_house_number():
    assert house_number("001") == 1
    assert house_number("27-29") == 27
    assert house_number(None) is None
    assert house_number("") is None


def test_majority_breaks_ties_towards_mittel():
    assert majority([("gut", "West", 2), ("einfach", "West", 1)]) == ("gut", "West")
    assert majority([("gut", "Ost", 1), ("mittel", "Ost", 1)]) == ("mittel", "Ost")
    assert majority([("mittel", "West", 1), ("mittel", "Ost", 3)]) == ("mittel", "Ost")
    assert majority([("gut", None, 1), ("einfach", None, 1)]) == ("einfach", None)
    assert majority([("other", "West", 3)]) is None
    assert majority([]) is None


def _index():
    rows = [
        {"street_key": street_key("Invalidenstraße"), "house_number": 12, "plz": "10115",
         "wol": "gut", "region": "Ost"},
        {"street_key": street_key("Hauptstraße"), "house_number": 5, "plz": "10827",
         "wol": "mittel", "region": "West"},
        {"street_key": street_key("Hauptstraße"), "house_number": 5, "plz": "13055",
         "wol": "einfach", "region": "Ost"},
        {"street_key": street_key("Hauptstraße"), "house_number": 7, "plz": "10827",
         "wol": "gut", "region": "West"},
    ]
    return AddressIndex(rows)


def test_address_index_matches_street_and_number():
    index = _index()
    assert index.match("Invalidenstr. 12, 10115 Berlin") == ("gut", "Ost")
    assert index.match("Invalidenstraße 99") is None
    assert index.match(None) is None
    assert index.match("Invalidenstraße") is None


def test_address_index_uses_the_postcode_among_duplicates():
    index = _index()
    assert index.match("Hauptstraße 5", "13055") == ("einfach", "Ost")
    assert index.match("Hauptstraße 5", "10827") == ("mittel", "West")


def test_street_keys_only_for_addresses_with_numbers():
    keys = street_keys(["Hauptstraße 5", "Invalidenstraße", None])
    assert keys == [street_key("Hauptstraße")]


def test_page_url():
    assert page_url("https://x?a=1", 100, 50).endswith("&SORTBY=schluessel&COUNT=50&STARTINDEX=100")


def test_plr_share_rows():
    rows = plr_share_rows(
        [
            {"plr_id": "01", "wol": "gut", "region": "West", "n": 3},
            {"plr_id": "01", "wol": "einfach", "region": "Ost", "n": 1},
        ]
    )
    values = {row["indicator"]: row["value"] for row in rows}
    assert values == {
        "wohnlage_einfach_pct": 25.0,
        "wohnlage_mittel_pct": 0.0,
        "wohnlage_gut_pct": 75.0,
        "wohnlage_ost_pct": 25.0,
    }
    assert {row["topic"] for row in rows} == {"mietspiegel"}
    assert {row["level"] for row in rows} == {"plr"}


def test_require_complete():
    require_complete(995, 1000)
    require_complete(10, None)
    with pytest.raises(RuntimeError):
        require_complete(900, 1000)
