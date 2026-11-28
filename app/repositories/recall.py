"""Recall by stage (Stats tab): how often each stage's scheduled reviews come back right.

Only 'due' line reviews count (line_reviews.kind): early ones weren't tested after the full
wait, relearning ones straight after a mistake, practice ones aren't scheduled. A due review
at stage k came after stage k's wait (stage 0 = a line's first review). The gap is the actual
number of days since the line's previous real review, which is longer than the wait when
you're behind. `predicted` is FSRS's average predicted chance of a perfect run for the reviews
that had one (predicted_reviews, of which predicted_correct were right): compare it with how
those reviews went. `your_moves` is the average number of your moves in the lines reviewed: one
wrong move fails a line, so longer lines pass less often (the Stats tab sets its target from it).
"""

from datetime import date, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.scheduling import INTERVALS, TOP_STAGE

SQL = """
    WITH real AS (
        SELECT line_id, stage_before, correct, kind, reviewed_at, recall,
               reviewed_at::date - lag(reviewed_at::date) OVER (PARTITION BY line_id ORDER BY reviewed_at, id) AS gap
        FROM line_reviews
        WHERE NOT practice {line_filter}
    ),
    yours AS (  -- how many of your moves each line has
        SELECT m.line_id, count(*) AS moves
        FROM moves m JOIN lines l ON l.id = m.line_id JOIN openings o ON o.id = l.opening_id
        WHERE (m.ply % 2 = 1) = (o.color = 'white')
        GROUP BY m.line_id
    )
    SELECT kind, LEAST(stage_before, :top) AS stage, count(*) AS reviews, count(*) FILTER (WHERE correct) AS correct,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY gap) AS median_gap,
           avg(coalesce(yours.moves, 0)) AS your_moves,
           avg(recall) AS predicted, count(recall) AS predicted_reviews,
           count(*) FILTER (WHERE correct AND recall IS NOT NULL) AS predicted_correct
    FROM real LEFT JOIN yours USING (line_id)
    WHERE kind IN ('due', 'relearn', 'early') AND (CAST(:since AS date) IS NULL OR reviewed_at >= CAST(:since AS date))
    GROUP BY kind, LEAST(stage_before, :top)
"""


def recall_by_stage(
    s: Session, days: int | None = None, today: date | None = None, opening_id: int | None = None, tag_id: int | None = None
) -> dict:
    """opening_id / tag_id: only that opening's lines, or a branch's (tag_id < 0: the branch's
    other lines, in none of its sub-branches)."""
    since = (today or date.today()) - timedelta(days=days - 1) if days else None
    params = {"top": TOP_STAGE, "since": since}
    line_filter = ""
    if opening_id is not None:
        from app.db.models import Line
        from app.repositories.repertoire import get_opening
        from app.repositories.tags import lines_with_tag

        get_opening(s, opening_id)
        if tag_id is not None:
            ids = lines_with_tag(s, opening_id, abs(tag_id), rest=tag_id < 0)
        else:
            ids = set(s.scalars(select(Line.id).where(Line.opening_id == opening_id)))
        line_filter = "AND line_id = ANY(:ids)"
        params["ids"] = sorted(ids) or [-1]
    rows = s.execute(text(SQL.format(line_filter=line_filter)), params).all()
    stages = [
        {"stage": k, "wait_days": INTERVALS[k], "reviews": 0, "correct": 0, "median_gap_days": None, "your_moves": None,
         "predicted": None, "predicted_reviews": 0, "predicted_correct": 0}
        for k in range(TOP_STAGE + 1)
    ]
    other = {"relearn": {"reviews": 0, "correct": 0}, "early": {"reviews": 0, "correct": 0}}
    for kind, stage, reviews, correct, median_gap, your_moves, predicted, p_reviews, p_correct in rows:
        if kind == "due":
            stages[stage].update(
                reviews=reviews,
                correct=correct,
                median_gap_days=None if stage == 0 or median_gap is None else round(float(median_gap), 1),
                your_moves=round(float(your_moves), 1) if your_moves is not None else None,
                predicted=round(float(predicted), 3) if predicted is not None else None,
                predicted_reviews=p_reviews,
                predicted_correct=p_correct,
            )
        else:
            other[kind]["reviews"] += reviews
            other[kind]["correct"] += correct
    return {"days": days, "since": since, "stages": stages, **other}
