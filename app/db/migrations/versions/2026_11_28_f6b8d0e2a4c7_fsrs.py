"""FSRS: lines' memory (srs_stability, srs_difficulty, srs_reviewed_on) and each counted
review's rating, predicted recall and memory after. Worked out from the review history with
FSRS's default parameters, which also sets every reviewed line's next review date.

Revision ID: f6b8d0e2a4c7
Revises: e5a7c9d1f3b6
Create Date: 2026-11-28 23:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f6b8d0e2a4c7'
down_revision: Union[str, Sequence[str], None] = 'e5a7c9d1f3b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('lines', sa.Column('srs_stability', sa.Float(), nullable=True))
    op.add_column('lines', sa.Column('srs_difficulty', sa.Float(), nullable=True))
    op.add_column('lines', sa.Column('srs_reviewed_on', sa.Date(), nullable=True))
    op.add_column('line_reviews', sa.Column('rating', sa.SmallInteger(), nullable=True))
    op.add_column('line_reviews', sa.Column('recall', sa.Float(), nullable=True))
    op.add_column('line_reviews', sa.Column('stability', sa.Float(), nullable=True))
    op.add_column('line_reviews', sa.Column('difficulty', sa.Float(), nullable=True))

    from app.core import srs

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT id, line_id, reviewed_at::date AS day, correct"
            " FROM line_reviews WHERE NOT practice AND (kind IN ('due', 'relearn') OR NOT correct)"
            " ORDER BY line_id, reviewed_at, id"
        )
    ).all()
    scheduler = srs.Scheduler()
    by_line: dict[int, list] = {}
    for r in rows:
        by_line.setdefault(r.line_id, []).append(r)
    review_updates, line_updates = [], []
    for line_id, revs in by_line.items():
        history = [(r.day, srs.rating_for(r.correct)) for r in revs]
        results = srs.replay(history, scheduler)
        for r, (recall, memory, _) in zip(revs, results):
            review_updates.append(
                {"id": r.id, "rating": srs.rating_for(r.correct), "recall": recall, "s": memory.stability, "d": memory.difficulty}
            )
        _, memory, interval = results[-1]
        last = history[-1][0]
        line_updates.append(
            {"id": line_id, "s": memory.stability, "d": memory.difficulty, "on": last, "due": scheduler.due_on(interval, last)}
        )
    if review_updates:
        conn.execute(
            sa.text("UPDATE line_reviews SET rating = :rating, recall = :recall, stability = :s, difficulty = :d WHERE id = :id"),
            review_updates,
        )
    if line_updates:
        conn.execute(
            sa.text(
                "UPDATE lines SET srs_stability = :s, srs_difficulty = :d, srs_reviewed_on = :on, next_review_on = :due WHERE id = :id"
            ),
            line_updates,
        )


def downgrade() -> None:
    for col in ('difficulty', 'stability', 'recall', 'rating'):
        op.drop_column('line_reviews', col)
    for col in ('srs_reviewed_on', 'srs_difficulty', 'srs_stability'):
        op.drop_column('lines', col)
