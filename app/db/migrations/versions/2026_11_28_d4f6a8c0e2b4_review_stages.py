"""review stages: stage_before + kind on line_reviews, relearning on game_puzzles

A mistake now drops a line two stages instead of resetting it (app/core/scheduling.py).
Stages above the top one (old uncapped streaks) are capped at it. For the Stats tab's
recall by stage, each line review gets the stage it went in at and its kind, worked out
from the history:
  practice -> 'practice'; the previous real review was a mistake -> 'relearn';
  before the date the line was due -> 'early'; otherwise 'due'.
The due date after a real review is its date plus the stage's wait (the same day after a
mistake), except a clean review that left the stage unchanged (an early one under the
current rules), which leaves the due date alone.

Revision ID: d4f6a8c0e2b4
Revises: 5c1e7a9b2d40
Create Date: 2026-11-28 19:00:00

"""
from datetime import timedelta
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd4f6a8c0e2b4'
down_revision: Union[str, Sequence[str], None] = '5c1e7a9b2d40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INTERVALS = (0, 1, 3, 7, 14, 30, 60)  # as they were when this was written
TOP = len(INTERVALS) - 1


def upgrade() -> None:
    op.add_column('line_reviews', sa.Column('stage_before', sa.Integer(), server_default='0', nullable=False))
    op.add_column('line_reviews', sa.Column('kind', sa.String(length=8), server_default='due', nullable=False))
    op.create_check_constraint(
        op.f('ck_line_reviews_kind'), 'line_reviews', "kind IN ('due', 'early', 'relearn', 'practice')"
    )
    op.add_column('game_puzzles', sa.Column('relearning', sa.Boolean(), server_default='false', nullable=False))

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT r.id, r.line_id, (r.reviewed_at AT TIME ZONE 'UTC')::date AS day, r.correct, r.practice,"
            " LEAST(r.streak, :top) AS stage FROM line_reviews r ORDER BY r.line_id, r.reviewed_at, r.id"
        ),
        {"top": TOP},
    ).all()
    updates = []
    line = None
    for r in rows:
        if r.line_id != line:
            line, stage, due, last_correct = r.line_id, 0, None, True
        if r.practice:
            updates.append({"id": r.id, "before": stage, "kind": "practice"})
            continue
        if not last_correct:
            kind = "relearn"
        elif due is not None and r.day < due:
            kind = "early"
        else:
            kind = "due"
        updates.append({"id": r.id, "before": stage, "kind": kind})
        if not (r.correct and r.stage == stage and kind != "relearn"):
            due = r.day + timedelta(days=INTERVALS[r.stage] if r.correct else 0)
        stage, last_correct = r.stage, r.correct
    if updates:
        conn.execute(
            sa.text("UPDATE line_reviews SET stage_before = :before, kind = :kind WHERE id = :id"), updates
        )
    conn.execute(sa.text("UPDATE line_reviews SET streak = :top WHERE streak > :top"), {"top": TOP})
    conn.execute(sa.text("UPDATE game_puzzles SET streak = :top WHERE streak > :top"), {"top": TOP})
    # under the old rules only a miss left a reviewed puzzle at 0: it's relearning
    conn.execute(sa.text("UPDATE game_puzzles SET relearning = true WHERE reviews > 0 AND streak = 0"))


def downgrade() -> None:
    op.drop_column('game_puzzles', 'relearning')
    op.drop_constraint(op.f('ck_line_reviews_kind'), 'line_reviews', type_='check')
    op.drop_column('line_reviews', 'kind')
    op.drop_column('line_reviews', 'stage_before')
