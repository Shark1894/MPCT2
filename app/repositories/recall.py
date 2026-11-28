"""Recall by stage (Stats tab): how often each stage's scheduled reviews come back right.

Only 'due' line reviews count (line_reviews.kind): early ones weren't tested after the full
wait, relearning ones straight after a mistake, practice ones aren't scheduled. A due review
at stage k came after stage k's wait (stage 0 = a line's first review). The gap is the actual
number of days since the line's previous real review, which is longer than the wait when
you're behind.
"""

from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.scheduling import INTERVALS, TOP_STAGE

SQL = text(
    """
    WITH real AS (
        SELECT stage_before, correct, kind, reviewed_at,
               reviewed_at::date - lag(reviewed_at::date) OVER (PARTITION BY line_id ORDER BY reviewed_at, id) AS gap
        FROM line_reviews
        WHERE NOT practice
    )
    SELECT kind, LEAST(stage_before, :top) AS stage, count(*) AS reviews, count(*) FILTER (WHERE correct) AS correct,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY gap) AS median_gap
    FROM real
    WHERE kind IN ('due', 'relearn', 'early') AND (CAST(:since AS date) IS NULL OR reviewed_at >= CAST(:since AS date))
    GROUP BY kind, LEAST(stage_before, :top)
    """
)


def recall_by_stage(s: Session, days: int | None = None, today: date | None = None) -> dict:
    since = (today or date.today()) - timedelta(days=days - 1) if days else None
    rows = s.execute(SQL, {"top": TOP_STAGE, "since": since}).all()
    stages = [
        {"stage": k, "wait_days": INTERVALS[k], "reviews": 0, "correct": 0, "median_gap_days": None}
        for k in range(TOP_STAGE + 1)
    ]
    other = {"relearn": {"reviews": 0, "correct": 0}, "early": {"reviews": 0, "correct": 0}}
    for kind, stage, reviews, correct, median_gap in rows:
        if kind == "due":
            stages[stage].update(
                reviews=reviews,
                correct=correct,
                median_gap_days=None if stage == 0 or median_gap is None else round(float(median_gap), 1),
            )
        else:
            other[kind]["reviews"] += reviews
            other[kind]["correct"] += correct
    return {"days": days, "since": since, "stages": stages, **other}
