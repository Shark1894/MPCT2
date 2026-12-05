"""Lines get a stored stage (lines.stage) so they can be scheduled on the fixed ladder again.
Each reviewed line starts at the stage label of its FSRS stability; next review dates are left
as they are (the ladder takes over from each line's next review).

Revision ID: a7c9e1f3b5d8
Revises: f6b8d0e2a4c7
Create Date: 2026-12-05 13:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'a7c9e1f3b5d8'
down_revision: Union[str, Sequence[str], None] = 'f6b8d0e2a4c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('lines', sa.Column('stage', sa.SmallInteger(), nullable=False, server_default='0'))
    # Same thresholds as app.core.srs.stage_of (0, 1, 3, 7, 14, 30, 60 days).
    op.execute(
        "UPDATE lines SET stage = CASE"
        " WHEN srs_stability >= 60 THEN 6 WHEN srs_stability >= 30 THEN 5 WHEN srs_stability >= 14 THEN 4"
        " WHEN srs_stability >= 7 THEN 3 WHEN srs_stability >= 3 THEN 2 WHEN srs_stability >= 1 THEN 1 ELSE 0 END"
        " WHERE srs_stability IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column('lines', 'stage')
