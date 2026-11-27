"""Bodenrichtwertzonen of the Gutachterausschuss Berlin

One row per zone with its Bodenrichtwert in € per m². Filled by
`immo load-reference bodenrichtwerte`.

Revision ID: 0044
Revises: 0043
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bodenrichtwerte",
        sa.Column("brwid", sa.String(32), primary_key=True),
        sa.Column("brw", sa.Float, nullable=False),
        sa.Column("nutzung", sa.Text),
        sa.Column("nutzung_code", sa.String(16)),
        sa.Column("gfz", sa.Float),
        sa.Column("stichtag", sa.Date),
        sa.Column("bezirk", sa.Text),
        sa.Column("beitragszustand", sa.Text),
        sa.Column("geom", Geometry("MULTIPOLYGON", srid=4326, spatial_index=False), nullable=False),
    )
    op.create_index("ix_bodenrichtwerte_geom", "bodenrichtwerte", ["geom"], postgresql_using="gist")


def downgrade() -> None:
    op.drop_index("ix_bodenrichtwerte_geom", table_name="bodenrichtwerte")
    op.drop_table("bodenrichtwerte")
