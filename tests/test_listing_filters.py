import pandas as pd
from listing_filters import (
    bathroom_toilet_counts,
    energy_class_options,
    exclude_outdated,
    filter_energy_class,
    filter_rohling,
    has_commute_time,
    listing_filter_key,
    median_label,
    normalized_energy_class,
)

from immo_scanner.explore.data import titles_are_rohling


def test_has_commute_time_keeps_a_listing_with_any_destination():
    frame = pd.DataFrame(
        {
            "commute_minutes": [None, 20.0, None, None],
            "commute_workplace2_minutes": [None, None, 35.0, None],
            "commute_citycenter_minutes": [None, None, None, 12.0],
        }
    )
    assert has_commute_time(frame).tolist() == [False, True, True, True]


def test_has_commute_time_ignores_missing_columns():
    frame = pd.DataFrame({"title": ["a", "b"]})
    assert has_commute_time(frame).tolist() == [True, True]


def test_normalized_energy_class_accepts_certificate_labels():
    assert normalized_energy_class("A+") == "A+"
    assert normalized_energy_class("a_plus") == "A+"
    assert normalized_energy_class("A++") == "A++"
    assert normalized_energy_class(" d ") == "D"
    assert normalized_energy_class("NO_INFORMATION") is None
    assert normalized_energy_class(None) is None
    assert normalized_energy_class(float("nan")) is None


def test_energy_class_options_follow_certificate_order():
    frame = pd.DataFrame({"energy_efficiency_class": ["H", "A+", "D", None, "nope", "A++"]})
    assert energy_class_options(frame) == ["A++", "A+", "D", "H"]


def test_filter_energy_class_keeps_selected_labels_only():
    frame = pd.DataFrame(
        {
            "title": ["plus", "mid", "blank", "junk"],
            "energy_efficiency_class": ["A_PLUS", "D", None, "Fernwärme"],
        }
    )
    kept = filter_energy_class(frame, ["A+"])
    assert kept["title"].tolist() == ["plus"]
    assert filter_energy_class(frame, []).equals(frame)


def test_titles_are_rohling_matches_the_whole_word():
    titles = pd.Series(
        [
            "Altbau Rohling in Kreuzberg",
            "schöner rohling",
            "ROHLING, bezugsfrei",
            "Rohlinge im Paket",
            "Wohnungsrohling",
            None,
        ]
    )
    assert titles_are_rohling(titles).tolist() == [True, True, True, False, False, False]


def test_filter_rohling_keeps_the_selected_kind():
    frame = pd.DataFrame(
        {
            "title": ["Rohling", "fertig", "noch ein Rohling"],
            "is_rohling": [True, False, True],
        }
    )
    assert filter_rohling(frame, ["Rohling"])["title"].tolist() == ["Rohling", "noch ein Rohling"]
    assert filter_rohling(frame, ["not Rohling"])["title"].tolist() == ["fertig"]
    assert filter_rohling(frame, []).equals(frame)
    assert filter_rohling(frame, ["Rohling", "not Rohling"]).equals(frame)


def test_bathroom_toilet_counts_add_a_stated_guest_toilet():
    frame = pd.DataFrame(
        {
            "bathrooms": [1, 2, 1.5, None, None],
            "has_guest_toilet": [True, False, None, True, None],
        }
    )
    counts = bathroom_toilet_counts(frame)
    assert counts.iloc[:3].tolist() == [2.0, 2.0, 1.5]
    assert counts.iloc[3:].isna().all()
    # A span of exactly two keeps the guest toilet and the two-bath flat.
    kept = frame[counts.between(2, 2)]
    assert kept.index.tolist() == [0, 1]


def test_bathroom_toilet_counts_ignore_a_missing_guest_column():
    frame = pd.DataFrame({"bathrooms": [1, None]})
    counts = bathroom_toilet_counts(frame)
    assert counts.iloc[0] == 1
    assert pd.isna(counts.iloc[1])


def test_bathroom_toilet_counts_are_missing_without_bathrooms():
    frame = pd.DataFrame({"title": ["a", "b"]})
    assert bathroom_toilet_counts(frame).isna().all()


def test_exclude_outdated_drops_removed_and_deactivated_listings():
    frame = pd.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "status": ["active", "removed", "rented", None, "active"],
            "thinkimmo_active": [True, True, None, None, False],
        }
    )
    assert exclude_outdated(frame)["id"].tolist() == [1, 3, 4]
    assert exclude_outdated(frame.drop(columns=["status", "thinkimmo_active"])).equals(
        frame.drop(columns=["status", "thinkimmo_active"])
    )
    assert exclude_outdated(frame.iloc[0:0]).empty


def test_median_label_uses_thousands_separator_for_price():
    values = pd.Series([100_000, 425_000, 900_000])
    label = median_label("Price (EUR)", values, 10_000)
    assert label == "Price (EUR) · Median 425,000"
    assert "price" not in label


def test_median_label_keeps_decimals_for_a_fractional_step():
    values = pd.Series([2.0, 2.5, 4.0])
    assert median_label("Rooms", values, 0.5) == "Rooms · Median 2.5"


def test_median_label_drops_decimals_for_a_whole_step():
    values = pd.Series([10, 40, 90])
    assert median_label("Building age (years)", values, 1, whole=True) == (
        "Building age (years) · Median 40"
    )


def test_listing_filter_key_stays_the_column():
    assert listing_filter_key("price") == "listing_filter_price"
    assert "Median" not in listing_filter_key("price")


def _shrinking_commute_app() -> None:
    """Max commute slider whose data maximum can shrink between runs."""
    import pandas as pd
    import streamlit as st
    from filter_memory import FilterMemory
    from listing_filters import max_filter

    high = 45.0 if st.session_state.get("shrink") else 60.0
    frame = pd.DataFrame({"commute_minutes": [15.0, high]})
    memory = FilterMemory.load() if st.session_state.get("use_memory") else None
    max_filter(frame, "commute_minutes", "Max commute (minutes)", 5.0, memory)


def _listing_sidebar_app() -> None:
    """Flats sidebar on a few listings, one of which has the long commute."""
    import pandas as pd
    from filter_memory import FilterMemory
    from listing_filters import apply_listing_filters

    memory = FilterMemory.load()
    frame = pd.DataFrame(
        {
            "title": ["short", "mid", "far"],
            "address": ["a", "b", "c"],
            "source": ["scout", "scout", "scout"],
            "status": ["active", "active", "active"],
            "bezirk": ["A", "A", "B"],
            "price": [100_000, 200_000, 900_000],
            "commute_minutes": [15.0, 20.0, 60.0],
            "nearest_rail_m": [200.0, 400.0, 1_500.0],
        }
    )
    apply_listing_filters(frame, memory)
    memory.write()


def _slider(at, prefix: str):
    found = [slider for slider in at.sidebar.slider if str(slider.label).startswith(prefix)]
    assert len(found) == 1, [slider.label for slider in at.sidebar.slider]
    return found[0]


def _assert_clean(at) -> None:
    assert not list(at.exception), list(at.exception)


def test_max_slider_keeps_its_value_when_the_data_maximum_shrinks():
    """A new slider maximum must not send the thumb back to zero."""
    from streamlit.testing.v1 import AppTest

    for use_memory, key in (
        (True, "flat_filter_commute_minutes"),
        (False, "listing_filter_commute_minutes"),
    ):
        at = AppTest.from_function(_shrinking_commute_app, default_timeout=15)
        at.session_state["use_memory"] = use_memory
        at.session_state["_flat_filters_saved"] = {}
        at.run()
        _assert_clean(at)
        commute = _slider(at, "Max commute")
        assert commute.key == key
        assert commute.max == 60
        commute.set_value(30.0)
        at.run()
        _assert_clean(at)
        assert _slider(at, "Max commute").value == 30

        at.session_state["shrink"] = True
        at.run()
        _assert_clean(at)
        commute = _slider(at, "Max commute")
        assert commute.max == 45
        assert commute.value == 30


def test_other_filters_do_not_reset_commute_or_rail_distance():
    """Bezirk and price must not move the commute or S/U-Bahn slider."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(_listing_sidebar_app, default_timeout=15)
    at.session_state["_flat_filters_saved"] = {}
    at.run()
    _assert_clean(at)

    _slider(at, "Price").set_range(150_000, 800_000)
    _slider(at, "Max commute").set_value(30.0)
    _slider(at, "Max distance to S/U-Bahn").set_value(800.0)
    at.run()
    _assert_clean(at)

    bezirk = next(box for box in at.sidebar.multiselect if box.label == "Bezirk")
    bezirk.set_value(["A"])
    at.run()
    _assert_clean(at)

    price = _slider(at, "Price")
    commute = _slider(at, "Max commute")
    rail = _slider(at, "Max distance to S/U-Bahn")
    assert tuple(price.value) == (150_000, 800_000)
    assert price.max == 900_000
    assert commute.value == 30
    assert commute.max == 60
    assert rail.value == 800
    assert rail.max == 1_500

    saved = at.session_state["_flat_filters_saved"]
    assert saved["commute_minutes"] == 30
    assert saved["nearest_rail_m"] == 800
    assert saved["price"] == [150_000, 800_000]
