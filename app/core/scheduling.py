"""Spaced-repetition rules. Pure logic, no database.

A line (or a puzzle from your games) sits at a stage: 0 for new, one higher after each
correct review that was due, up to TOP_STAGE. Each stage has a wait until the next review
(INTERVALS); the top one is the cap. (The database column is still called `streak`.)

Opening lines use this ladder when the scheduler setting is 'ladder' (the default; see
app/repositories/srs_settings.py), dropping LINE_LAPSE_DROP stages on a mistake.

A mistake doesn't wipe the line out: it drops LAPSE_DROP stages (not below 0) and the line
is due again the same day, to relearn it. While relearning (the last real review was a
mistake):
  - getting it right keeps the dropped stage (at least stage 1) and schedules its wait;
  - another mistake doesn't drop it further and it stays due today.
So a line at stage 6 (60 days) that's missed and then put right comes back in 14 days
(stage 4); at the bottom it works as before: missed, retried, due tomorrow.

Legacy note: the PyQt app looked the interval up with INTERVALS[count] inside a bare
try/except that fell back to 0 days, so after 7 correct reviews in a row a line became
due again *today*. Here the last interval is the cap. It also reset to 0 on any mistake.
"""

from datetime import date, timedelta

# stage -> days until the next review
INTERVALS = (0, 1, 3, 7, 14, 30, 60)
TOP_STAGE = len(INTERVALS) - 1
LAPSE_DROP = 2  # stages lost on a mistake (game puzzles, deviations)
LINE_LAPSE_DROP = 1  # opening lines on the ladder scheduler


def interval_days(stage: int) -> int:
    return INTERVALS[min(max(stage, 0), TOP_STAGE)]


def next_stage(previous: int, correct: bool, relearning: bool = False, drop: int = LAPSE_DROP) -> int:
    """The stage after a real (scheduled) review.

    relearning: the previous real review was a mistake (the drop has already happened).
    """
    previous = min(max(previous, 0), TOP_STAGE)
    if relearning:
        return max(previous, 1) if correct else previous
    return min(previous + 1, TOP_STAGE) if correct else max(previous - drop, 0)


def next_review_on(stage: int, correct: bool = True, today: date | None = None) -> date:
    """After a mistake the item is due again the same day, whatever its stage."""
    return (today or date.today()) + timedelta(days=interval_days(stage) if correct else 0)


def user_plays_ply(ply: int, color: str) -> bool:
    """Ply 1 is White's first move."""
    return (ply % 2 == 1) == (color == "white")
