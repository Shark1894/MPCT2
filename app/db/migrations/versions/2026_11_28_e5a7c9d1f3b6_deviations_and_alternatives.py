"""deviations and alternatives: move_attempts.loss, partial/transposed reviews,
alternative_dismissals, deviation_items

Revision ID: e5a7c9d1f3b6
Revises: d4f6a8c0e2b4
Create Date: 2026-11-28 20:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e5a7c9d1f3b6'
down_revision: Union[str, Sequence[str], None] = 'd4f6a8c0e2b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_KINDS = "kind IN ('due', 'early', 'relearn', 'practice')"
NEW_KINDS = "kind IN ('due', 'early', 'relearn', 'practice', 'partial', 'transposed')"


def upgrade() -> None:
    op.add_column('move_attempts', sa.Column('loss', sa.Float(), nullable=True))
    op.alter_column('line_reviews', 'kind', type_=sa.String(length=10), existing_nullable=False)
    op.drop_constraint(op.f('ck_line_reviews_kind'), 'line_reviews', type_='check')
    op.create_check_constraint(op.f('ck_line_reviews_kind'), 'line_reviews', NEW_KINDS)
    op.create_table(
        'alternative_dismissals',
        sa.Column('repertoire_id', sa.Integer(), nullable=False),
        sa.Column('position_id', sa.Integer(), nullable=False),
        sa.Column('uci', sa.String(length=5), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['position_id'], ['positions.id'], name=op.f('fk_alternative_dismissals_position_id_positions'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['repertoire_id'], ['repertoires.id'], name=op.f('fk_alternative_dismissals_repertoire_id_repertoires'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('repertoire_id', 'position_id', 'uci', name=op.f('pk_alternative_dismissals')),
    )
    op.create_table(
        'deviation_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('opening_id', sa.Integer(), nullable=False),
        sa.Column('line_id', sa.Integer(), nullable=True),
        sa.Column('key', sa.Text(), nullable=False),
        sa.Column('fen', sa.Text(), nullable=False),
        sa.Column('moves', sa.Text(), nullable=False),
        sa.Column('sans', sa.Text(), nullable=False),
        sa.Column('book_uci', sa.String(length=5), nullable=False),
        sa.Column('book_san', sa.String(length=10), nullable=False),
        sa.Column('usual_uci', sa.String(length=5), nullable=True),
        sa.Column('usual_san', sa.String(length=10), nullable=True),
        sa.Column('best_uci', sa.String(length=5), nullable=False),
        sa.Column('best_san', sa.String(length=10), nullable=False),
        sa.Column('reply_uci', sa.String(length=5), nullable=False),
        sa.Column('reply_san', sa.String(length=10), nullable=False),
        sa.Column('reply_loss', sa.Float(), nullable=False),
        sa.Column('verdict', sa.String(length=10), nullable=False),
        sa.Column('streak', sa.Integer(), server_default='0', nullable=False),
        sa.Column('next_review_on', sa.Date(), nullable=True),
        sa.Column('relearning', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('reviews', sa.Integer(), server_default='0', nullable=False),
        sa.Column('correct', sa.Integer(), server_default='0', nullable=False),
        sa.Column('times_faced', sa.Integer(), server_default='1', nullable=False),
        sa.Column('dismissed', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('added_line_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_faced_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("verdict IN ('spotted', 'lucky', 'autopilot', 'wrong')", name=op.f('ck_deviation_items_verdict')),
        sa.ForeignKeyConstraint(['added_line_id'], ['lines.id'], name=op.f('fk_deviation_items_added_line_id_lines'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['line_id'], ['lines.id'], name=op.f('fk_deviation_items_line_id_lines'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['opening_id'], ['openings.id'], name=op.f('fk_deviation_items_opening_id_openings'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_deviation_items')),
        sa.UniqueConstraint('opening_id', 'key', name='uq_deviation_items_opening_key'),
    )
    op.create_index(op.f('ix_deviation_items_opening_id'), 'deviation_items', ['opening_id'], unique=False)
    op.create_index('ix_deviation_items_due', 'deviation_items', ['next_review_on'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_deviation_items_due', table_name='deviation_items')
    op.drop_index(op.f('ix_deviation_items_opening_id'), table_name='deviation_items')
    op.drop_table('deviation_items')
    op.drop_table('alternative_dismissals')
    op.execute("DELETE FROM line_reviews WHERE kind IN ('partial', 'transposed')")
    op.drop_constraint(op.f('ck_line_reviews_kind'), 'line_reviews', type_='check')
    op.create_check_constraint(op.f('ck_line_reviews_kind'), 'line_reviews', OLD_KINDS)
    op.alter_column('line_reviews', 'kind', type_=sa.String(length=8), existing_nullable=False)
    op.drop_column('move_attempts', 'loss')
