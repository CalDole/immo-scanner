import math

import pandas as pd
import pytest

from immo_scanner.explore.mietspiegel import (
    add_mietspiegel_columns,
    age_bucket,
    age_hint,
    age_priors,
    guess_reference,
    listing_reference,
    merkmale,
    orientation,
    plr_reference_rents,
    rent_yield,
    wohnlage_shares,
)
from immo_scanner.reference.mietspiegel import (
    ROWS,
    TABLE_ROWS,
    lookup,
    normalize_region,
    normalize_wohnlage,
)


def test_table_has_every_row_once():
    assert len(TABLE_ROWS) == 189
    assert [row.zeile for row in TABLE_ROWS] == list(range(1, 190))
    assert {row.wohnlage for row in TABLE_ROWS[:67]} == {"einfach"}
    assert {row.wohnlage for row in TABLE_ROWS[67:129]} == {"mittel"}
    assert {row.wohnlage for row in TABLE_ROWS[129:]} == {"gut"}
    assert all(row.low <= row.mid <= row.high for row in TABLE_ROWS)
    assert len(ROWS) == 189


def test_lookup_matches_the_brochure_example():
    row = lookup("mittel", 1935, 60)
    assert row is not None
    assert (row.zeile, row.low, row.mid, row.high) == (81, 5.90, 7.30, 9.55)


def test_lookup_area_bands_include_the_lower_bound():
    below = lookup("einfach", 1930, 39.9)
    at = lookup("einfach", 1930, 40)
    assert below is not None and at is not None
    assert below.mid == 8.58
    assert at.mid == 7.82


def test_lookup_without_a_value():
    assert lookup("mittel", 2025, 60) is None
    assert lookup("mittel", None, 60) is None
    assert lookup("mittel", 1935, None) is None
    assert lookup("unbekannt", 1935, 60) is None
    assert lookup("mittel", 1980, 60) is None


def test_lookup_uses_west_or_ost_for_1973_to_1990():
    west = lookup("einfach", 1980, 50, "West")
    ost = lookup("einfach", 1980, 50, "Ost")
    assert west is not None and ost is not None
    assert west.period == "1973 bis 1985 West"
    assert ost.period == "1973 bis 1990 Ost"
    assert ost.zeile == 44
    assert lookup("einfach", 1960, 50, "Ost") == lookup("einfach", 1960, 50)


def test_lookup_latest_row():
    row = lookup("gut", 2024, 85)
    assert row is not None and row.zeile == 189


def test_normalize():
    assert normalize_wohnlage(" Gut ") == "gut"
    assert normalize_wohnlage("mittlere") is None
    assert normalize_region("ost") == "Ost"
    assert normalize_region("W") == "West"
    assert normalize_region(None) is None


def test_orientation_moves_twenty_percent_of_the_half_span_per_group():
    plain = orientation({}, 5.90, 7.30, 9.55)
    assert plain.value == 7.30 and plain.net == 0
    up = orientation({"has_balcony": True}, 5.90, 7.30, 9.55)
    assert up.value == 7.75
    assert up.group_signs[3] == 1
    down = orientation({"has_cellar": False}, 5.90, 7.30, 9.55)
    assert down.value == pytest.approx(7.30 - 0.2 * 1.40)


def test_orientation_groups_cancel_out():
    listing = {"has_fitted_kitchen": True, "has_cellar": False}
    result = orientation(listing, 5.90, 7.30, 9.55)
    assert result.net == 0
    assert result.value == 7.30


def test_merkmale_majority_inside_a_group():
    listing = {"has_balcony": True, "flooring": "Parkett", "final_energy_kwh_m2a": 70}
    found = merkmale(listing)
    groups = [item.group for item in found]
    assert groups.count(3) == 2
    assert groups.count(4) == 3
    result = orientation(listing, 6.0, 8.0, 10.0)
    assert result.net == 2
    assert result.value == pytest.approx(8.8)


def test_merkmale_energy_and_monument():
    assert [item.sign for item in merkmale({"final_energy_kwh_m2a": 250})] == [-1, -1, -1]
    assert merkmale({"final_energy_kwh_m2a": 250, "has_monument_protection": True}) == []


def test_merkmale_bathroom_window_counts_except_ost_1973_to_1990():
    bath = {"bathroom_features": "Innenliegendes Bad"}
    assert any(item.sign == -1 for item in merkmale(bath))
    ost = {**bath, "wohnlage_region": "Ost", "year_built": 1980}
    assert not any(item.sign == -1 for item in merkmale(ost))


def test_rent_yield():
    result = rent_yield(300000, 80, 10.0)
    assert result is not None
    assert result.monthly_rent == 800
    assert result.annual_rent == 9600
    assert result.gross_yield_pct == pytest.approx(3.2)
    assert result.price_factor == pytest.approx(31.25)
    no_price = rent_yield(None, 80, 10.0)
    assert no_price is not None and no_price.gross_yield_pct is None
    assert rent_yield(300000, None, 10.0) is None
    assert rent_yield(300000, 80, float("nan")) is None


def test_listing_reference_prefers_view_columns():
    view = {"mietspiegel_low": 1.0, "mietspiegel_mid": 2.0, "mietspiegel_high": 3.0}
    assert listing_reference(view) == (1.0, 2.0, 3.0)
    fallback = {"wohnlage": "mittel", "year_built": 1935, "living_area": 60}
    assert listing_reference(fallback) == (5.90, 7.30, 9.55)
    assert listing_reference({}) is None


def test_add_mietspiegel_columns():
    frame = pd.DataFrame(
        [
            {
                "price": 300000,
                "living_area": 60,
                "has_balcony": True,
                "mietspiegel_low": 5.90,
                "mietspiegel_mid": 7.30,
                "mietspiegel_high": 9.55,
            },
            {
                "price": 300000,
                "living_area": 60,
                "has_balcony": None,
                "mietspiegel_low": None,
                "mietspiegel_mid": None,
                "mietspiegel_high": None,
            },
        ]
    )
    out = add_mietspiegel_columns(frame)
    first = out.iloc[0]
    assert first["mietspiegel_range"] == "5.90 – 9.55 €"
    assert first["mietspiegel_estimate"] == 7.75
    assert first["mietspiegel_rent"] == pytest.approx(465.0)
    assert first["mietspiegel_yield"] == pytest.approx(465 * 12 / 300000 * 100)
    assert first["kaufpreisfaktor"] == pytest.approx(300000 / (465 * 12))
    second = out.iloc[1]
    assert pd.isna(second["mietspiegel_range"])
    assert math.isnan(second["mietspiegel_estimate"])
    assert add_mietspiegel_columns(pd.DataFrame({"price": [1]})).columns.tolist() == ["price"]


def test_age_bucket():
    assert age_bucket(1850) == 1900
    assert age_bucket(1935) == 1935
    assert age_bucket(1985) == 1979
    assert age_bucket(1986) == 1988
    assert age_bucket(2024) == 2022
    assert age_bucket(2025) is None
    assert age_bucket(None) is None


def test_age_hint():
    year = age_hint("Das Haus wurde 1935 erbaut.")
    assert year is not None and year.year == 1935 and year.reps == (1935,)
    assert age_hint("Baujahr: 2031").year == 2031
    assert age_hint("Schöner Altbau mit Stuck").reps == (1900,)
    assert age_hint("Altbau mit Dielen").reps == (1900, 1935)
    assert age_hint("Erstbezug nach Sanierung").reps == (2018, 2022)
    assert age_hint("Ruhige Wohnung", True).reps == (2018, 2022)
    assert age_hint("Altbau, im Neubau gegenüber") is None
    assert age_hint("Ruhige Wohnung") is None
    assert age_hint(None) is None


def _known(rows):
    return pd.DataFrame(
        [{"year_built": year, "plr_id": plr, "bezirk": "Mitte"} for year, plr in rows]
    )


def test_guess_reference_mixes_the_known_years_of_the_place():
    known = _known([(1930, "P")] * 3 + [(1960, "P")] * 3)
    priors = age_priors(known)
    flat = {"wohnlage": "mittel", "living_area": 60, "plr_id": "P", "bezirk": "Mitte"}
    guess = guess_reference(flat, priors)
    first, second = lookup("mittel", 1935, 60), lookup("mittel", 1957, 60)
    assert guess is not None
    assert guess.mid == pytest.approx(round((first.mid + second.mid) / 2, 2))
    assert guess.mid_min == min(first.mid, second.mid)
    assert guess.mid_max == max(first.mid, second.mid)
    assert guess.basis == "Planungsraum, 6 flats with a known year"


def test_guess_reference_falls_back_to_bezirk_and_berlin():
    priors = age_priors(_known([(1930, "P")] * 6))
    elsewhere = {"wohnlage": "mittel", "living_area": 60, "plr_id": "Q", "bezirk": "Mitte"}
    assert guess_reference(elsewhere, priors).basis.startswith("Bezirk")
    abroad = {"wohnlage": "mittel", "living_area": 60, "plr_id": "Q", "bezirk": "Spandau"}
    assert guess_reference(abroad, priors).basis.startswith("Berlin")
    assert guess_reference({"wohnlage": "mittel"}, priors) is None
    assert guess_reference({"living_area": 60}, priors) is None


def test_guess_reference_hint_narrows_the_periods():
    priors = age_priors(_known([(1930, "P")] * 6 + [(2020, "P")] * 6))
    flat = {"wohnlage": "mittel", "living_area": 60, "plr_id": "P", "bezirk": "Mitte"}
    new = guess_reference(flat, priors, age_hint("Erstbezug"))
    assert new.mid == lookup("mittel", 2022, 60).mid
    assert new.basis.startswith("Listed as new build; Planungsraum")
    no_prior = guess_reference(flat, age_priors(pd.DataFrame()), age_hint("Altbau mit Stuck"))
    assert no_prior.mid == lookup("mittel", 1900, 60).mid
    exact = guess_reference(flat, priors, age_hint("Baujahr 1957"))
    assert exact.mid == lookup("mittel", 1957, 60).mid


def test_add_mietspiegel_columns_guesses_without_a_year():
    known = [
        {
            "id": index,
            "price": 300000,
            "living_area": 60,
            "year_built": 1930,
            "plr_id": "P",
            "bezirk": "Mitte",
            "wohnlage": "mittel",
            "mietspiegel_low": 5.90,
            "mietspiegel_mid": 7.30,
            "mietspiegel_high": 9.55,
        }
        for index in range(6)
    ]
    unknown = {
        "id": 99,
        "price": 300000,
        "living_area": 60,
        "year_built": None,
        "plr_id": "P",
        "bezirk": "Mitte",
        "wohnlage": "mittel",
        "mietspiegel_low": None,
        "mietspiegel_mid": None,
        "mietspiegel_high": None,
    }
    out = add_mietspiegel_columns(pd.DataFrame([*known, unknown]))
    flat = out.iloc[-1]
    assert flat["mietspiegel_guess_mid"] == 7.30
    assert flat["mietspiegel_guess_range"] == "7.30 €"
    assert flat["mietspiegel_guess_yield"] == pytest.approx(7.30 * 60 * 12 / 300000 * 100)
    assert pd.isna(flat["mietspiegel_mid"])
    assert out.iloc[0]["mietspiegel_guess_mid"] != out.iloc[0]["mietspiegel_guess_mid"]
    texted = add_mietspiegel_columns(pd.DataFrame([*known, unknown]), {99: "Erstbezug"})
    both = (lookup("mittel", 2018, 60).mid + lookup("mittel", 2022, 60).mid) / 2
    assert texted.iloc[-1]["mietspiegel_guess_mid"] == pytest.approx(both, abs=0.01)


def _indicators():
    rows = []
    for area_id, values in {
        "A": {"einfach": 0.0, "mittel": 50.0, "gut": 50.0, "ost": 0.0},
        "B": {"einfach": 100.0, "mittel": 0.0, "gut": 0.0, "ost": 80.0},
    }.items():
        for key, value in values.items():
            rows.append(
                {
                    "area_id": area_id,
                    "level": "plr",
                    "topic": "mietspiegel",
                    "indicator": f"wohnlage_{key}_pct",
                    "value": value,
                }
            )
    rows.append(
        {"area_id": "X", "level": "plr", "topic": "other", "indicator": "x", "value": 1.0}
    )
    return pd.DataFrame(rows)


def test_wohnlage_shares_pivot():
    shares = wohnlage_shares(_indicators())
    assert shares.columns.tolist() == ["area_id", "einfach", "mittel", "gut", "ost"]
    assert shares["area_id"].tolist() == ["A", "B"]
    assert wohnlage_shares(pd.DataFrame()).empty


def test_plr_reference_rents_weights_by_share_and_picks_ost():
    shares = wohnlage_shares(_indicators())
    rents = plr_reference_rents(shares, 1935, 60).set_index("area_id")
    mittel, gut = lookup("mittel", 1935, 60), lookup("gut", 1935, 60)
    assert rents.loc["A", "value"] == pytest.approx(round((mittel.mid + gut.mid) / 2, 2))
    assert rents.loc["B", "value"] == lookup("einfach", 1935, 60).mid
    late = plr_reference_rents(shares, 1980, 50).set_index("area_id")
    assert late.loc["B", "region"] == "Ost"
    assert late.loc["B", "value"] == lookup("einfach", 1980, 50, "Ost").mid
    assert late.loc["A", "region"] == "West"
    after = plr_reference_rents(shares, 2025, 60)
    assert after["value"].isna().all()
