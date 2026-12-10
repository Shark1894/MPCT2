"""Lines can be paused (lines.paused_at): kept with their moves, stage and history, but left
out of training, due counts and the repertoire checks until resumed.

Revision ID: b3d5f7a9c1e2
Revises: a7c9e1f3b5d8
Create Date: 2026-12-10 16:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'b3d5f7a9c1e2'
down_revision: Union[str, Sequence[str], None] = 'a7c9e1f3b5d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('lines', sa.Column('paused_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('lines', 'paused_at')
