"""Berliner Mietspiegel 2026: the table of ortsübliche Vergleichsmieten and the Orientierungshilfe.

Values are Nettokaltmiete in € per m² and month (Stichtag 01.09.2025), copied from the
Mietspiegeltabelle 2026. Each row is one Zeile: Wohnlage, Bezugsfertigkeit and a living-area
band with the lower bound of the span, the mean and the upper bound.

`area_from` is inclusive and `area_to` exclusive ("bis unter"). `year_from` and `year_to`
are inclusive. The 1973 to 1990 rows exist twice: West for the former western Bezirke
without West-Staaken, Ost for the eastern Bezirke and West-Staaken including
Wendewohnungen. Every other row has no region.
"""

from dataclasses import dataclass

YEAR = 2026
STICHTAG = "01.09.2025"
LATEST_YEAR = 2024
TABLE_URL = "https://mietspiegel.berlin.de/wp-content/uploads/2026/05/mietspiegeltabelle2026.pdf"
# Flats finished up to 1949 without Sammelheizung or Bad. Outside the qualified part.
MINDERAUSSTATTUNG_EUR = 0.33
# Each of the five Merkmalgruppen moves the value by this share of the half span.
GROUP_SHARE = 0.2

WOHNLAGEN = ("einfach", "mittel", "gut")
WEST = "West"
OST = "Ost"

# (label, year_from, year_to, region)
PERIODS: dict[str, tuple[str, int | None, int | None, str | None]] = {
    "1918": ("bis 1918", None, 1918, None),
    "1949": ("1919 bis 1949", 1919, 1949, None),
    "1964": ("1950 bis 1964", 1950, 1964, None),
    "1972": ("1965 bis 1972", 1965, 1972, None),
    "1985W": ("1973 bis 1985 West", 1973, 1985, WEST),
    "1990W": ("1986 bis 1990 West", 1986, 1990, WEST),
    "1990O": ("1973 bis 1990 Ost", 1973, 1990, OST),
    "2001": ("1991 bis 2001", 1991, 2001, None),
    "2009": ("2002 bis 2009", 2002, 2009, None),
    "2015": ("2010 bis 2015", 2010, 2015, None),
    "2019": ("2016 bis 2019", 2016, 2019, None),
    "2024": ("2020 bis 2024", 2020, 2024, None),
}

_ = None
# Wohnlage -> period -> [(area_from, area_to, low, mid, high)], in Zeile order.
_TABLE: dict[str, dict[str, list[tuple]]] = {
    "einfach": {
        "1918": [
            (_, 35, 6.53, 9.58, 13.43),
            (35, 40, 7.06, 10.04, 14.21),
            (40, 45, 7.01, 9.27, 12.25),
            (45, 50, 6.80, 8.01, 10.75),
            (50, 55, 6.13, 8.01, 11.33),
            (55, 60, 6.45, 8.42, 11.93),
            (60, 65, 5.91, 8.27, 11.85),
            (65, 70, 5.91, 8.14, 12.21),
            (70, 75, 6.24, 8.46, 11.65),
            (75, 85, 5.91, 7.56, 10.76),
            (85, 120, 5.52, 7.19, 10.99),
            (120, _, 5.38, 6.48, 11.24),
        ],
        "1949": [
            (_, 40, 7.25, 8.58, 10.43),
            (40, 50, 6.57, 7.82, 10.01),
            (50, 60, 6.29, 7.60, 9.63),
            (60, _, 5.78, 6.99, 9.12),
        ],
        "1964": [
            (_, 35, 6.64, 8.07, 10.23),
            (35, 40, 6.61, 7.72, 9.97),
            (40, 55, 6.23, 7.32, 9.53),
            (55, 60, 6.01, 6.99, 8.89),
            (60, _, 5.77, 6.63, 8.00),
        ],
        "1972": [
            (_, 35, 6.64, 8.07, 10.23),
            (35, 40, 6.61, 7.72, 9.97),
            (40, 55, 6.23, 7.32, 9.53),
            (55, 60, 6.01, 6.99, 8.89),
            (60, 85, 5.54, 6.35, 7.55),
            (85, _, 5.45, 6.05, 6.97),
        ],
        "1985W": [
            (_, 35, 6.64, 8.07, 10.23),
            (35, 40, 6.61, 7.72, 9.97),
            (40, 55, 6.23, 7.32, 9.53),
            (55, 60, 6.01, 6.99, 8.89),
            (60, 70, 6.19, 7.03, 9.30),
            (70, 90, 6.18, 7.26, 8.43),
            (90, _, 5.72, 6.86, 8.76),
        ],
        "1990W": [
            (_, 55, 7.05, 9.07, 10.93),
            (55, 60, 7.37, 9.36, 11.36),
            (60, 65, 6.69, 9.16, 11.94),
            (65, 70, 5.62, 8.90, 10.93),
            (70, 75, 6.59, 8.92, 10.19),
            (75, 85, 7.10, 8.63, 10.04),
            (85, 95, 5.72, 8.47, 9.86),
            (95, _, 6.60, 8.75, 10.81),
        ],
        "1990O": [
            (_, 40, 6.82, 7.78, 9.01),
            (40, 60, 6.07, 6.67, 7.60),
            (60, 100, 5.20, 5.77, 6.36),
            (100, _, 5.11, 5.60, 6.00),
        ],
        "2001": [
            (_, 55, 7.05, 9.07, 10.93),
            (55, 60, 7.37, 9.36, 11.36),
            (60, 65, 6.69, 9.16, 11.94),
            (65, 70, 5.62, 8.90, 10.93),
            (70, 75, 6.59, 8.92, 10.19),
            (75, 85, 7.10, 8.63, 10.04),
            (85, 95, 5.72, 8.47, 9.86),
            (95, _, 6.60, 8.75, 10.81),
        ],
        "2009": [
            (_, 55, 7.05, 9.07, 10.93),
            (55, 60, 7.37, 9.36, 11.36),
            (60, 65, 6.69, 9.16, 11.94),
            (65, 70, 5.62, 8.90, 10.93),
            (70, 75, 6.59, 8.92, 10.19),
            (75, 85, 7.10, 8.63, 10.04),
            (85, 95, 5.72, 8.47, 9.86),
            (95, _, 6.60, 8.75, 10.81),
        ],
        "2015": [(_, _, 7.50, 10.38, 15.91)],
        "2019": [(_, _, 9.79, 12.77, 18.19)],
        "2024": [
            (_, 60, 9.99, 15.25, 22.70),
            (60, 80, 9.37, 15.17, 18.39),
            (80, _, 9.11, 14.11, 19.28),
        ],
    },
    "mittel": {
        "1918": [
            (_, 35, 8.07, 11.05, 14.35),
            (35, 40, 8.44, 11.06, 15.13),
            (40, 65, 6.46, 8.49, 12.59),
            (65, 70, 6.45, 9.00, 11.70),
            (70, 80, 6.09, 7.90, 11.70),
            (80, 90, 6.66, 8.27, 11.73),
            (90, 100, 5.95, 7.65, 11.52),
            (100, 105, 5.95, 7.87, 12.63),
            (105, 120, 5.48, 7.29, 11.43),
            (120, _, 5.75, 7.56, 11.21),
        ],
        "1949": [
            (_, 40, 7.74, 8.83, 10.51),
            (40, 45, 7.03, 8.28, 10.38),
            (45, 60, 6.32, 7.73, 9.80),
            (60, _, 5.90, 7.30, 9.55),
        ],
        "1964": [
            (_, 35, 6.55, 8.54, 10.62),
            (35, 40, 6.60, 7.78, 10.49),
            (40, 45, 6.70, 7.72, 10.01),
            (45, _, 5.90, 7.08, 9.25),
        ],
        "1972": [
            (_, 35, 6.80, 8.10, 13.01),
            (35, 40, 6.60, 7.78, 10.49),
            (40, 45, 6.70, 7.72, 10.01),
            (45, _, 5.77, 6.65, 8.74),
        ],
        "1985W": [
            (_, 35, 6.80, 8.10, 13.01),
            (35, 40, 6.60, 7.78, 10.49),
            (40, 45, 6.70, 7.72, 10.01),
            (45, 70, 7.18, 8.21, 9.76),
            (70, 85, 6.65, 8.09, 10.30),
            (85, _, 6.79, 8.35, 10.70),
        ],
        "1990W": [
            (_, 50, 8.04, 10.03, 12.25),
            (50, 55, 7.98, 9.61, 10.76),
            (55, 60, 8.87, 9.97, 11.49),
            (60, 65, 7.93, 9.56, 12.17),
            (65, 70, 7.79, 9.80, 11.36),
            (70, 105, 7.18, 9.22, 11.31),
            (105, _, 7.87, 9.80, 11.58),
        ],
        "1990O": [
            (_, 40, 6.63, 7.64, 9.84),
            (40, 60, 5.92, 6.51, 7.71),
            (60, _, 5.30, 5.89, 6.63),
        ],
        "2001": [
            (_, 50, 8.04, 10.03, 12.25),
            (50, 55, 7.98, 9.61, 10.76),
            (55, 60, 8.87, 9.97, 11.49),
            (60, 65, 7.93, 9.56, 12.17),
            (65, 70, 7.79, 9.80, 11.36),
            (70, 75, 8.05, 9.54, 10.70),
            (75, 105, 7.91, 9.38, 10.92),
            (105, _, 7.87, 9.80, 11.58),
        ],
        "2009": [
            (_, 50, 8.04, 10.03, 12.25),
            (50, 55, 7.98, 9.61, 10.76),
            (55, 60, 8.87, 9.97, 11.49),
            (60, 65, 7.93, 9.56, 12.17),
            (65, 70, 7.79, 9.80, 11.36),
            (70, _, 6.89, 10.61, 15.04),
        ],
        "2015": [
            (_, 70, 9.19, 12.60, 17.60),
            (70, 95, 8.78, 11.39, 15.64),
            (95, _, 9.88, 12.54, 18.79),
        ],
        "2019": [
            (_, 70, 10.08, 13.48, 18.64),
            (70, 95, 10.24, 14.42, 17.68),
            (95, _, 9.24, 13.18, 20.88),
        ],
        "2024": [
            (_, 50, 12.52, 19.04, 26.81),
            (50, 65, 10.78, 19.92, 24.04),
            (65, 95, 12.48, 17.33, 22.40),
            (95, _, 11.79, 15.15, 21.02),
        ],
    },
    "gut": {
        "1918": [
            (_, 35, 7.62, 11.75, 16.43),
            (35, 40, 8.57, 11.67, 14.92),
            (40, 45, 7.20, 9.54, 14.40),
            (45, 50, 6.70, 9.64, 13.32),
            (50, 60, 6.89, 9.03, 13.16),
            (60, 70, 7.09, 9.46, 13.54),
            (70, 80, 6.25, 8.97, 13.66),
            (80, 90, 6.75, 8.80, 12.17),
            (90, 110, 6.60, 8.45, 12.99),
            (110, _, 6.30, 8.84, 13.24),
        ],
        "1949": [
            (_, 35, 7.19, 9.47, 14.79),
            (35, 40, 7.40, 9.07, 11.42),
            (40, 45, 6.80, 8.54, 11.10),
            (45, 65, 6.84, 8.82, 11.74),
            (65, _, 6.37, 8.11, 11.93),
        ],
        "1964": [
            (_, 35, 7.19, 9.47, 14.79),
            (35, 40, 7.40, 9.07, 11.42),
            (40, 45, 6.80, 8.54, 11.10),
            (45, 90, 6.07, 7.56, 10.92),
            (90, _, 7.49, 10.00, 12.78),
        ],
        "1972": [
            (_, 35, 7.19, 9.47, 14.79),
            (35, 40, 7.40, 9.07, 11.42),
            (40, 45, 6.80, 8.54, 11.10),
            (45, 90, 6.07, 7.56, 10.92),
            (90, _, 7.49, 10.00, 12.78),
        ],
        "1985W": [
            (_, 50, 6.96, 9.06, 11.98),
            (50, 85, 7.12, 9.42, 12.41),
            (85, _, 7.98, 10.39, 13.80),
        ],
        "1990W": [
            (_, 50, 8.33, 11.13, 14.96),
            (50, 60, 8.26, 10.34, 14.45),
            (60, 65, 8.74, 10.57, 12.75),
            (65, 75, 7.52, 11.06, 13.21),
            (75, 105, 8.40, 10.63, 13.96),
            (105, 125, 8.82, 12.15, 16.10),
            (125, _, 8.07, 12.90, 16.77),
        ],
        "1990O": [
            (_, 40, 7.03, 7.79, 9.20),
            (40, 60, 6.30, 7.07, 9.28),
            (60, 85, 5.51, 6.18, 7.23),
            (85, _, 5.26, 6.31, 9.65),
        ],
        "2001": [
            (_, 50, 8.33, 11.13, 14.96),
            (50, 60, 8.26, 10.34, 14.45),
            (60, 65, 8.74, 10.57, 12.75),
            (65, 75, 7.52, 11.06, 13.21),
            (75, 105, 8.40, 10.63, 13.96),
            (105, 125, 8.82, 12.15, 16.10),
            (125, _, 8.07, 12.90, 16.77),
        ],
        "2009": [
            (_, 75, 8.62, 10.91, 13.92),
            (75, 105, 7.88, 11.85, 16.83),
            (105, 125, 8.82, 12.15, 16.10),
            (125, _, 8.07, 12.90, 16.77),
        ],
        "2015": [
            (_, 60, 8.99, 15.34, 19.32),
            (60, 85, 9.99, 15.37, 17.65),
            (85, 110, 8.89, 13.69, 19.16),
            (110, _, 11.26, 15.15, 17.82),
        ],
        "2019": [
            (_, 60, 12.06, 17.23, 26.05),
            (60, 85, 12.45, 18.94, 23.43),
            (85, _, 10.91, 17.47, 21.00),
        ],
        "2024": [
            (_, 60, 11.31, 22.59, 27.84),
            (60, 85, 11.25, 19.54, 26.69),
            (85, _, 10.28, 18.42, 23.49),
        ],
    },
}

COLUMNS = (
    "zeile",
    "wohnlage",
    "period",
    "year_from",
    "year_to",
    "region",
    "area_from",
    "area_to",
    "low",
    "mid",
    "high",
)


@dataclass(frozen=True)
class MietspiegelRow:
    zeile: int
    wohnlage: str
    period: str
    year_from: int | None
    year_to: int | None
    region: str | None
    area_from: float | None
    area_to: float | None
    low: float
    mid: float
    high: float

    def covers(self, year_built: int, living_area: float, region: str | None) -> bool:
        if self.year_from is not None and year_built < self.year_from:
            return False
        if self.year_to is not None and year_built > self.year_to:
            return False
        if self.region is not None and self.region != region:
            return False
        if self.area_from is not None and living_area < self.area_from:
            return False
        return self.area_to is None or living_area < self.area_to

    @property
    def area_label(self) -> str:
        if self.area_from is None and self.area_to is None:
            return "alle Wohnflächen"
        if self.area_from is None:
            return f"bis unter {self.area_to:g} m²"
        if self.area_to is None:
            return f"ab {self.area_from:g} m²"
        return f"{self.area_from:g} bis unter {self.area_to:g} m²"


def _build_rows() -> tuple[MietspiegelRow, ...]:
    rows = []
    zeile = 0
    for wohnlage in WOHNLAGEN:
        for period, cells in _TABLE[wohnlage].items():
            label, year_from, year_to, region = PERIODS[period]
            for area_from, area_to, low, mid, high in cells:
                zeile += 1
                rows.append(
                    MietspiegelRow(
                        zeile,
                        wohnlage,
                        label,
                        year_from,
                        year_to,
                        region,
                        area_from,
                        area_to,
                        low,
                        mid,
                        high,
                    )
                )
    return tuple(rows)


TABLE_ROWS: tuple[MietspiegelRow, ...] = _build_rows()
ROWS: list[tuple] = [tuple(getattr(row, column) for column in COLUMNS) for row in TABLE_ROWS]


def normalize_wohnlage(value: object) -> str | None:
    """`einfach`, `mittel` or `gut` from the WFS or a listing column; anything else is None."""
    if value is None:
        return None
    text = str(value).strip().casefold()
    for wohnlage in WOHNLAGEN:
        if text.startswith(wohnlage):
            return wohnlage
    return None


def normalize_region(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip().casefold()
    if text.startswith("o"):
        return OST
    if text.startswith("w"):
        return WEST
    return None


def lookup(
    wohnlage: object,
    year_built: object,
    living_area: object,
    region: object = None,
) -> MietspiegelRow | None:
    """The Zeile for this flat, or None when the table has no value for it.

    No value: unknown Wohnlage, year or size, built after 2024, or 1973 to 1990 without
    a West/Ost region.
    """
    wol = normalize_wohnlage(wohnlage)
    try:
        year = int(float(year_built))  # type: ignore[arg-type]
        area = float(living_area)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if wol is None or area <= 0 or year > LATEST_YEAR:
        return None
    side = normalize_region(region)
    for row in TABLE_ROWS:
        if row.wohnlage == wol and row.covers(year, area, side):
            return row
    return None


# The five Merkmalgruppen of the Orientierungshilfe für die Spanneneinordnung.
GROUPS = {
    1: "Bad/WC",
    2: "Küche",
    3: "Wohnung",
    4: "Gebäude",
    5: "Wohnumfeld",
}
