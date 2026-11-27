"""Mietspiegel 2026 figures per listing: where it sits in the span, the rent, and the yield.

The Orientierungshilfe moves the value from the Mittelwert by 20% of the half span per
Merkmalgruppe: up when that group has more wohnwerterhöhende than wohnwertmindernde
features, down in the opposite case. Groups cancel each other out. Listings only state a
few of the features, so this is a rough estimate, and an unknown group stays neutral.
"""

import math
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import pandas as pd

from immo_scanner.reference.mietspiegel import (
    GROUP_SHARE,
    GROUPS,
    OST,
    WEST,
    WOHNLAGEN,
    lookup,
)
from immo_scanner.reference.wohnlagen import INDICATORS, OST_INDICATOR, TOPIC

# Lower and upper limits of the (End-)Energieverbrauchskennwert in kWh/(m²a).
ENERGY_WORSE = (145.0, 195.0, 235.0)
ENERGY_BETTER = (120.0, 100.0, 80.0)
_FLOORING_GOOD = re.compile(r"parkett|stein|marmor|terrazzo|fliese", re.IGNORECASE)
_FLOOR_HEATING = re.compile(r"fu(ß|ss)boden", re.IGNORECASE)
_LEVEL_SHOWER = re.compile(r"bodengleich|ebenerdig|bodentief", re.IGNORECASE)
_DOUBLE_BASIN = re.compile(r"doppelwaschbecken|zwei waschbecken|doppel-waschbecken", re.IGNORECASE)
_NO_WINDOW = re.compile(r"ohne fenster|innenliegend|innen liegend|kein fenster", re.IGNORECASE)


@dataclass(frozen=True)
class Merkmal:
    group: int
    sign: int
    label: str


@dataclass(frozen=True)
class Orientation:
    value: float
    net: int
    group_signs: dict[int, int]
    merkmale: tuple[Merkmal, ...]


@dataclass(frozen=True)
class RentYield:
    monthly_rent: float
    annual_rent: float
    gross_yield_pct: float | None
    price_factor: float | None


def _num(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _flag(value: object) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    try:
        if pd.isna(value):  # type: ignore[arg-type]
            return None
    except (TypeError, ValueError):
        pass
    return bool(value)


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def merkmale(listing: Mapping[str, Any]) -> list[Merkmal]:
    """Features of the Orientierungshilfe that the listing states, each with its sign."""
    found: list[Merkmal] = []

    def add(group: int, sign: int, label: str) -> None:
        found.append(Merkmal(group, sign, label))

    year = _num(listing.get("year_built"))
    bath = _text(listing.get("bathroom_features"))
    bathrooms = _num(listing.get("bathrooms"))
    if (bathrooms is not None and bathrooms >= 2) or _flag(listing.get("has_guest_toilet")):
        add(1, 1, "Second WC or separate bathroom and WC")
    if "dusche" in bath.casefold() and "wanne" in bath.casefold():
        add(1, 1, "Shower separate from the bathtub")
    if _LEVEL_SHOWER.search(bath):
        add(1, 1, "Level-access shower")
    if _FLOOR_HEATING.search(bath):
        add(1, 1, "Underfloor heating in the bathroom")
    if _DOUBLE_BASIN.search(bath):
        add(1, 1, "Double washbasin")
    east_period = (
        listing.get("wohnlage_region") == OST and year is not None and 1973 <= year <= 1990
    )
    if _NO_WINDOW.search(bath) and not east_period:
        add(1, -1, "Bathroom without a window")

    if _flag(listing.get("has_fitted_kitchen")) is True:
        add(2, 1, "Fitted kitchen")

    balconies = _num(listing.get("balcony_count"))
    balcony = _flag(listing.get("has_balcony"))
    terrace = _flag(listing.get("has_terrace"))
    if balcony or terrace or (balconies is not None and balconies > 0):
        add(3, 1, "Balcony, terrace or loggia")
    elif balcony is False and not terrace:
        add(3, -1, "No balcony or terrace")
    if _FLOORING_GOOD.search(_text(listing.get("flooring"))):
        add(3, 1, "Parquet, stone or tiled floors")
    if _FLOOR_HEATING.search(_text(listing.get("heating_type"))):
        add(3, 1, "Underfloor heating")

    energy = _num(listing.get("final_energy_kwh_m2a"))
    if energy is not None:
        if not _flag(listing.get("has_monument_protection")):
            for limit in ENERGY_WORSE:
                if energy > limit:
                    add(4, -1, f"Energy use above {limit:.0f} kWh/(m²a)")
        for limit in ENERGY_BETTER:
            if energy < limit:
                add(4, 1, f"Energy use below {limit:.0f} kWh/(m²a)")
    if _flag(listing.get("has_cellar")) is False:
        add(4, -1, "No cellar or storage room")
    elevator = _flag(listing.get("has_elevator"))
    floors = _num(listing.get("total_floors"))
    floor = _num(listing.get("floor"))
    if elevator and floors is not None and floors <= 5 and (year is None or year < 2010):
        add(4, 1, "Lift with fewer than five upper floors")
    if elevator is False and floor is not None and floor >= 5 and (year is None or year >= 1950):
        add(4, -1, "Fifth floor or higher without a lift")

    if _flag(listing.get("has_parking")) is True:
        add(5, 1, "Parking space")
    return found


def orientation(listing: Mapping[str, Any], low: float, mid: float, high: float) -> Orientation:
    """Estimated ortsübliche Vergleichsmiete inside [low, high] from the stated features."""
    found = merkmale(listing)
    signs: dict[int, int] = {}
    for group in GROUPS:
        balance = sum(item.sign for item in found if item.group == group)
        signs[group] = (balance > 0) - (balance < 0)
    net = sum(signs.values())
    if net > 0:
        value = mid + net * GROUP_SHARE * (high - mid)
    else:
        value = mid + net * GROUP_SHARE * (mid - low)
    return Orientation(round(value, 2), net, signs, tuple(found))


def rent_yield(price: object, living_area: object, per_m2: object) -> RentYield | None:
    """Monthly and yearly Nettokaltmiete, gross yield in % and the Kaufpreisfaktor."""
    area = _num(living_area)
    rate = _num(per_m2)
    if area is None or rate is None or area <= 0 or rate <= 0:
        return None
    monthly = rate * area
    annual = monthly * 12
    value = _num(price)
    if value is None or value <= 0:
        return RentYield(monthly, annual, None, None)
    return RentYield(monthly, annual, annual / value * 100, value / annual)


def listing_reference(listing: Mapping[str, Any]) -> tuple[float, float, float] | None:
    """(low, mid, high) from the view's columns, or from the table when they are missing."""
    values = [_num(listing.get(f"mietspiegel_{key}")) for key in ("low", "mid", "high")]
    if all(value is not None for value in values):
        return values[0], values[1], values[2]  # type: ignore[return-value]
    row = lookup(
        listing.get("wohnlage"),
        listing.get("year_built"),
        listing.get("living_area"),
        listing.get("wohnlage_region"),
    )
    return (row.low, row.mid, row.high) if row else None


DERIVED_COLUMNS = (
    "mietspiegel_range",
    "mietspiegel_estimate",
    "mietspiegel_rent",
    "mietspiegel_yield",
    "kaufpreisfaktor",
)
# For flats without a year built: the same figures from a guessed mix of periods.
GUESS_COLUMNS = (
    "mietspiegel_guess_mid",
    "mietspiegel_guess_range",
    "mietspiegel_guess_basis",
    "mietspiegel_guess_rent",
    "mietspiegel_guess_yield",
    "kaufpreisfaktor_guess",
)
_TEXT_COLUMNS = {"mietspiegel_range", "mietspiegel_guess_range", "mietspiegel_guess_basis"}

# The year groups of the table, each with a year that stands for it.
AGE_BUCKETS = (
    (None, 1918, 1900),
    (1919, 1949, 1935),
    (1950, 1964, 1957),
    (1965, 1972, 1968),
    (1973, 1985, 1979),
    (1986, 1990, 1988),
    (1991, 2001, 1996),
    (2002, 2009, 2005),
    (2010, 2015, 2012),
    (2016, 2019, 2018),
    (2020, 2024, 2022),
)
ALL_REPS = tuple(rep for _, _, rep in AGE_BUCKETS)
# A share of the flats of a place must have a known year before it stands for the others.
MIN_PRIOR = 5
MIN_PRIOR_WITH_HINT = 3
# Periods below this share of the mix do not widen the shown range.
RANGE_MIN_SHARE = 0.05

_BUILT = r"baujahr|\bbj\.?|erbaut|errichtet|gebaut|fertiggestellt|bezugsfertig"
_YEAR = r"((?:18|19|20)\d{2})"
_YEAR_IN_TEXT = re.compile(
    rf"(?:{_BUILT})\D{{0,20}}?{_YEAR}(?!\d)|(?<!\d){_YEAR}\D{{0,15}}?(?:{_BUILT})",
    re.IGNORECASE,
)
_GRUENDERZEIT = re.compile(r"gründerzeit|gruenderzeit|jahrhundertwende|stuck", re.IGNORECASE)
_ALTBAU = re.compile(r"altbau|dielen|kastenfenster", re.IGNORECASE)
_NEUBAU = re.compile(r"neubau|erstbezug", re.IGNORECASE)


@dataclass(frozen=True)
class AgeHint:
    """What the listing says about its age: a year, or the periods that fit."""

    label: str
    reps: tuple[int, ...]
    year: int | None = None


def age_bucket(year: object) -> int | None:
    """The representative year of the table's year group, or None outside 1918 to 2024."""
    number = _num(year)
    if number is None or number > AGE_BUCKETS[-1][1]:
        return None
    for start, end, rep in AGE_BUCKETS:
        if (start is None or number >= start) and number <= end:
            return rep
    return None


def age_hint(text: object, is_new_build: object = None) -> AgeHint | None:
    """Year or period from the listing text and the new-build flag, if they agree."""
    prose = text if isinstance(text, str) else ""
    found = _YEAR_IN_TEXT.search(prose)
    if found:
        year = int(found.group(1) or found.group(2))
        return AgeHint(f"Year built {year} from the text", (age_bucket(year) or 0,), year)
    old_strong = bool(_GRUENDERZEIT.search(prose))
    old = old_strong or bool(_ALTBAU.search(prose))
    new = bool(_NEUBAU.search(prose)) or _flag(is_new_build) is True
    if old and new:
        return None
    if old_strong:
        return AgeHint("Text points to the Gründerzeit", (1900,))
    if old:
        return AgeHint("Text points to an Altbau", (1900, 1935))
    if new:
        return AgeHint("Listed as new build", (2018, 2022))
    return None


Priors = dict[str, dict[str, Counter]]


def age_priors(frame: pd.DataFrame) -> Priors:
    """How many known flats fall in each year group, per Planungsraum, Bezirk and Berlin."""
    priors: Priors = {"plr": {}, "bezirk": {}, "berlin": {"": Counter()}}
    wanted = ["year_built", "plr_id", "bezirk"]
    if any(column not in frame.columns for column in wanted):
        return priors
    for record in frame[wanted].to_dict("records"):
        rep = age_bucket(record["year_built"])
        if rep is None:
            continue
        for scope, key in (("plr", record["plr_id"]), ("bezirk", record["bezirk"])):
            if isinstance(key, str) and key:
                priors[scope].setdefault(key, Counter())[rep] += 1
        priors["berlin"][""][rep] += 1
    return priors


@lru_cache(maxsize=50000)
def _lookup_cached(wohnlage: str, year: int, area: float, region: str | None):
    return lookup(wohnlage, year, area, region)


@dataclass(frozen=True)
class Guess:
    low: float
    mid: float
    high: float
    mid_min: float
    mid_max: float
    basis: str


LMH = ("low", "mid", "high")
_SCOPES = (
    ("plr", "plr_id", "Planungsraum"),
    ("bezirk", "bezirk", "Bezirk"),
    ("berlin", "", "Berlin"),
)


def guess_reference(
    record: Mapping[str, Any], priors: Priors, hint: AgeHint | None = None
) -> Guess | None:
    """Mietspiegel figures for a flat without a year built.

    Mixes the table rows of the possible periods, each weighted by how many flats of the
    same Planungsraum (or Bezirk, or Berlin) with a known year fall in it. A hint from the
    listing narrows the periods first. Without any usable prior the hint alone is used.
    """
    wohnlage = record.get("wohnlage")
    area = _num(record.get("living_area"))
    if not isinstance(wohnlage, str) or area is None or area <= 0:
        return None
    region = record.get("wohnlage_region")
    region = region if isinstance(region, str) else None
    if hint is not None and hint.year is not None:
        weights, basis = {hint.reps[0]: 1}, hint.label
        years = {hint.reps[0]: hint.year}
    else:
        reps = hint.reps if hint else ALL_REPS
        needed = MIN_PRIOR_WITH_HINT if hint else MIN_PRIOR
        weights, basis, years = {}, "", {}
        for scope, column, name in _SCOPES:
            key = str(record.get(column) or "") if column else ""
            if column and not key:
                continue
            counter = priors.get(scope, {}).get(key)
            chosen = {rep: counter[rep] for rep in reps if counter and counter.get(rep)}
            total = sum(chosen.values())
            if total >= (1 if scope == "berlin" else needed):
                weights = chosen
                basis = f"{name}, {total} flats with a known year"
                break
        if hint:
            basis = f"{hint.label}" + (f"; {basis}" if basis else "")
            if not weights:
                weights = dict.fromkeys(reps, 1)
        if not weights:
            return None
    total = sum(weights.values())
    rows = []
    for rep, count in weights.items():
        row = _lookup_cached(wohnlage, years.get(rep, rep), round(area, 1), region)
        if row is not None:
            rows.append((count, row))
    weight = sum(count for count, _ in rows)
    if not weight or not total:
        return None
    mean = [sum(count * getattr(row, key) for count, row in rows) / weight for key in LMH]
    shown = [row.mid for count, row in rows if count / weight >= RANGE_MIN_SHARE] or [mean[1]]
    return Guess(
        round(mean[0], 2),
        round(mean[1], 2),
        round(mean[2], 2),
        min(shown),
        max(shown),
        basis,
    )


def add_mietspiegel_columns(
    frame: pd.DataFrame, texts: Mapping[int, str] | None = None
) -> pd.DataFrame:
    """Span text, estimated €/m², monthly rent, gross yield and Kaufpreisfaktor per listing.

    Rent, yield and factor use the estimate from the Orientierungshilfe. A flat without a
    year built gets the `mietspiegel_guess_*` columns instead, from `guess_reference`.
    `texts` maps listing ids to their text, which can name the year or the period.
    """
    if frame.empty or "mietspiegel_mid" not in frame.columns:
        return frame
    out = frame.copy()
    priors = age_priors(out)
    texts = texts or {}
    columns = DERIVED_COLUMNS + GUESS_COLUMNS
    values: dict[str, list[object]] = {column: [] for column in columns}
    for record in out.to_dict("records"):
        row: dict[str, object] = dict.fromkeys(columns)
        reference = listing_reference(record)
        if reference is not None:
            low, mid, high = reference
            estimate = orientation(record, low, mid, high).value
            result = rent_yield(record.get("price"), record.get("living_area"), estimate)
            row["mietspiegel_range"] = f"{low:.2f} – {high:.2f} €"
            row["mietspiegel_estimate"] = estimate
            row["mietspiegel_rent"] = result.monthly_rent if result else None
            row["mietspiegel_yield"] = result.gross_yield_pct if result else None
            row["kaufpreisfaktor"] = result.price_factor if result else None
        elif _num(record.get("year_built")) is None:
            hint = age_hint(texts.get(_as_id(record.get("id"))), record.get("is_new_build"))
            guess = guess_reference(record, priors, hint)
            if guess is not None:
                estimate = orientation(record, guess.low, guess.mid, guess.high).value
                result = rent_yield(record.get("price"), record.get("living_area"), estimate)
                row["mietspiegel_guess_mid"] = guess.mid
                row["mietspiegel_guess_range"] = (
                    f"{guess.mid_min:.2f} – {guess.mid_max:.2f} €"
                    if guess.mid_max > guess.mid_min
                    else f"{guess.mid:.2f} €"
                )
                row["mietspiegel_guess_basis"] = guess.basis
                row["mietspiegel_guess_rent"] = result.monthly_rent if result else None
                row["mietspiegel_guess_yield"] = result.gross_yield_pct if result else None
                row["kaufpreisfaktor_guess"] = result.price_factor if result else None
        for column in columns:
            values[column].append(row[column])
    for column, column_values in values.items():
        out[column] = pd.Series(column_values, index=out.index, dtype=object)
        if column not in _TEXT_COLUMNS:
            out[column] = pd.to_numeric(out[column], errors="coerce")
    return out


def _as_id(value: object) -> int | None:
    number = _num(value)
    return int(number) if number is not None else None


SHARE_COLUMNS = {indicator: wol for wol, (indicator, _label) in INDICATORS.items()}


def wohnlage_shares(indicators: pd.DataFrame) -> pd.DataFrame:
    """One row per Planungsraum: area_id, einfach, mittel, gut and ost shares in percent."""
    columns = ["area_id", *WOHNLAGEN, "ost"]
    if indicators.empty or "topic" not in indicators.columns:
        return pd.DataFrame(columns=columns)
    rows = indicators[(indicators["topic"] == TOPIC) & (indicators["level"] == "plr")]
    if rows.empty:
        return pd.DataFrame(columns=columns)
    wide = rows.pivot_table(index="area_id", columns="indicator", values="value", aggfunc="first")
    wide = wide.rename(columns={**SHARE_COLUMNS, OST_INDICATOR[0]: "ost"})
    for column in columns[1:]:
        if column not in wide.columns:
            wide[column] = float("nan")
    return wide.reset_index()[columns]


def plr_reference_rents(shares: pd.DataFrame, year_built: int, living_area: float) -> pd.DataFrame:
    """Mittelwert in €/m² per Planungsraum for one year and size, by Wohnlage share.

    A Planungsraum counts as Ost for the 1973 to 1990 rows when most of its addresses are.
    A Wohnlage without a value for this flat is left out of the weighting.
    """
    columns = ["area_id", "value", "region"]
    if shares.empty:
        return pd.DataFrame(columns=columns)
    rows = []
    for record in shares.to_dict("records"):
        ost = _num(record.get("ost"))
        region = OST if ost is not None and ost >= 50 else WEST
        total = 0.0
        weight = 0.0
        for wol in WOHNLAGEN:
            share = _num(record.get(wol)) or 0.0
            row = lookup(wol, year_built, living_area, region)
            if share > 0 and row is not None:
                total += share * row.mid
                weight += share
        rows.append(
            {
                "area_id": record["area_id"],
                "value": round(total / weight, 2) if weight else None,
                "region": region,
            }
        )
    frame = pd.DataFrame(rows, columns=columns)
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    return frame
