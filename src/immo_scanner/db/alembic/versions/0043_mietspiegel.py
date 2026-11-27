"""Berliner Mietspiegel 2026: table rows, Wohnlagen per address, listing Wohnlage

mietspiegel_rows is seeded from reference/mietspiegel.py. mietspiegel_wohnlagen and
listings.wohnlage are filled by `immo load-reference mietspiegel`. listing_features gains
the Wohnlage, the matching Zeile with its span, and the Wohnlage score.

Revision ID: 0043
Revises: 0042
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _milieuschutz():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).with_name("0038_milieuschutz.py")
    spec = importlib.util.spec_from_file_location("milieuschutz_streets", path)
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    return previous


def _create_view(sql: str) -> None:
    _milieuschutz()._school_type()._engelvoelkers()._create_view(sql)


def _listing_features_sql() -> str:
    from immo_scanner.explore.scoring import with_wohnlage_neighborhood_score

    return with_wohnlage_neighborhood_score(_milieuschutz()._listing_features_sql())


def _create_tables() -> None:
    from immo_scanner.reference.mietspiegel import COLUMNS, ROWS

    rows = op.create_table(
        "mietspiegel_rows",
        sa.Column("zeile", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("wohnlage", sa.String(8), nullable=False),
        sa.Column("period", sa.Text, nullable=False),
        sa.Column("year_from", sa.Integer),
        sa.Column("year_to", sa.Integer),
        sa.Column("region", sa.String(4)),
        sa.Column("area_from", sa.Float),
        sa.Column("area_to", sa.Float),
        sa.Column("low", sa.Float, nullable=False),
        sa.Column("mid", sa.Float, nullable=False),
        sa.Column("high", sa.Float, nullable=False),
    )
    op.bulk_insert(rows, [dict(zip(COLUMNS, row, strict=True)) for row in ROWS])
    op.create_table(
        "mietspiegel_wohnlagen",
        sa.Column("schluessel", sa.String(16), primary_key=True),
        sa.Column("plz", sa.String(5)),
        sa.Column("strasse", sa.Text, nullable=False),
        sa.Column("street_key", sa.String(200), nullable=False),
        sa.Column("hnr", sa.String(16)),
        sa.Column("house_number", sa.Integer),
        sa.Column("wol", sa.String(8), nullable=False),
        sa.Column("region", sa.String(4)),
        sa.Column("bezirk", sa.Text),
        sa.Column("plr_name", sa.Text),
        sa.Column("geom", Geometry("POINT", srid=4326, spatial_index=False), nullable=False),
    )
    op.create_index("ix_mietspiegel_wohnlagen_street_key", "mietspiegel_wohnlagen", ["street_key"])
    op.create_index(
        "ix_mietspiegel_wohnlagen_geom",
        "mietspiegel_wohnlagen",
        ["geom"],
        postgresql_using="gist",
    )


def upgrade() -> None:
    _create_tables()
    op.add_column("listings", sa.Column("wohnlage", sa.String(8)))
    op.add_column("listings", sa.Column("wohnlage_region", sa.String(4)))
    op.add_column("listings", sa.Column("wohnlage_precision", sa.String(8)))
    _create_view(_listing_features_sql())


def downgrade() -> None:
    _create_view(_milieuschutz()._listing_features_sql())
    op.drop_column("listings", "wohnlage_precision")
    op.drop_column("listings", "wohnlage_region")
    op.drop_column("listings", "wohnlage")
    op.drop_index("ix_mietspiegel_wohnlagen_geom", table_name="mietspiegel_wohnlagen")
    op.drop_index("ix_mietspiegel_wohnlagen_street_key", table_name="mietspiegel_wohnlagen")
    op.drop_table("mietspiegel_wohnlagen")
    op.drop_table("mietspiegel_rows")
