"""Training: which lines to review, and recording a finished review.

The browser runs the session; the server decides what's due and owns the schedule.
A review is recorded once, when a line is finished, so abandoning a line half-way
leaves no trace (the legacy app logged a failure the moment a line started).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.scheduling import next_review_on, next_stage, user_plays_ply
from app.db.models import Line, LineReview, Move, MoveAttempt
from app.repositories.repertoire import NotFound, _opening_lines_moves, get_opening


class InvalidReview(ValueError):
    pass


def _latest_real_reviews(s: Session, line_ids: list[int]):
    return s.execute(
        select(LineReview.line_id, LineReview.streak, LineReview.correct)
        .where(LineReview.line_id.in_(line_ids), LineReview.practice.is_(False))
        .order_by(LineReview.line_id, LineReview.reviewed_at.desc(), LineReview.id.desc())
        .ext(distinct_on(LineReview.line_id))
    ).all()


def current_streaks(s: Session, line_ids: list[int]) -> dict[int, int]:
    """Stage after each line's latest non-practice review (0 if never reviewed)."""
    if not line_ids:
        return {}
    streaks = dict.fromkeys(line_ids, 0)
    streaks.update({line_id: streak for line_id, streak, _ in _latest_real_reviews(s, line_ids)})
    return streaks


def training_lines(
    s: Session,
    opening_id: int,
    mode: str = "due",
    line_id: int | None = None,
    tag_id: int | None = None,
    line_ids: list[int] | None = None,
    rest: bool = False,
) -> dict:
    """Lines to train, most overdue first. mode: 'due' (next review today or earlier) or 'all'.
    tag_id restricts to the lines in that branch (with `rest`, those in none of its sub-branches).
    line_ids picks exact lines (e.g. the weakest, or those through a problem position), trained in
    the order given."""
    from app.repositories.tags import lines_with_tag

    opening = get_opening(s, opening_id)
    q = select(Line).where(Line.opening_id == opening_id)
    if tag_id is not None:
        q = q.where(Line.id.in_(lines_with_tag(s, opening_id, tag_id, rest) or {-1}))
    if line_id is not None:
        q = q.where(Line.id == line_id)
    elif line_ids is not None:
        q = q.where(Line.id.in_(line_ids or [-1]))
    elif mode == "due":
        q = q.where(Line.next_review_on <= date.today())
    lines = s.scalars(q.order_by(Line.next_review_on, Line.id)).all()
    if line_ids:
        order = {line_id: i for i, line_id in enumerate(line_ids)}
        lines = sorted(lines, key=lambda line: order[line.id])
    if line_id is not None and not lines:
        raise NotFound(f"Line {line_id} not found in this opening")

    moves = _opening_lines_moves(s, opening_id)
    streaks = current_streaks(s, [line.id for line in lines])
    return {
        "opening": {"id": opening.id, "name": opening.name, "color": opening.color},
        "lines": [
            {
                "id": line.id,
                "next_review_on": line.next_review_on,
                "streak": streaks[line.id],
                "bookmarked": line.bookmarked_at is not None,
                "bookmark_note": line.bookmark_note,
                "moves": moves[line.id],
            }
            for line in lines
            if moves.get(line.id)
        ],
    }


def record_review(s: Session, line_id: int, attempts: list[dict], practice: bool = False) -> dict:
    """Record a finished review of a line.

    attempts: every move the user tried, in order: [{"ply": 3, "uci": "g1f3"}, ...].
    Correctness is decided here against the stored line. The line counts as correct
    only if no wrong move was played. Stages follow app/core/scheduling.py: a mistake drops
    the line two stages and makes it due today; the next real review relearns it. A review
    of a line that isn't due yet is early: if clean it leaves the stage and schedule alone;
    a mistake counts as usual. Every one of the user's moves must have been played
    correctly in the end (hints guarantee that), otherwise the review is incomplete and
    rejected.
    """
    line = s.get(Line, line_id)
    if line is None:
        raise NotFound(f"Line {line_id} not found")
    color = line.opening.color
    moves: dict[int, Move] = {m.ply: m for m in line.moves}
    user_plies = {ply for ply in moves if user_plays_ply(ply, color)}

    checked = []
    for a in attempts:
        ply, uci = a["ply"], a["uci"]
        if ply not in user_plies:
            raise InvalidReview(f"Ply {ply} is not one of your moves in this line")
        checked.append((moves[ply], uci, uci == moves[ply].uci))

    solved = {move.ply for move, _, ok in checked if ok}
    if user_plies - solved:
        raise InvalidReview("Review incomplete: not every move in the line was played")

    mistakes = sum(1 for _, _, ok in checked if not ok)
    correct = mistakes == 0
    latest = _latest_real_reviews(s, [line_id])
    previous, relearning = (latest[0][1], not latest[0][2]) if latest else (0, False)
    # Early: the line isn't due yet. A clean early run counts towards accuracy but can't
    # move the line up a stage (otherwise training it repeatedly would skip the waits);
    # a mistake still counts, because it shows the line isn't known. (A line being
    # relearned is due the day of the mistake, so its reviews aren't early.)
    early = not practice and not relearning and line.next_review_on > date.today()
    kind = "practice" if practice else "relearn" if relearning else "early" if early else "due"
    if practice or (early and correct):
        streak = previous  # no change to the stage or schedule
    else:
        streak = next_stage(previous, correct, relearning)
        line.next_review_on = next_review_on(streak, correct)

    review = LineReview(
        line_id=line_id,
        correct=correct,
        practice=practice,
        mistakes=mistakes,
        streak=streak,
        stage_before=previous,
        kind=kind,
    )
    s.add(review)
    s.flush()
    s.add_all(
        MoveAttempt(line_review_id=review.id, move_id=move.id, played_uci=uci, correct=ok) for move, uci, ok in checked
    )
    s.flush()
    return {
        "line_id": line_id,
        "correct": correct,
        "mistakes": mistakes,
        "practice": practice,
        "early": early,
        "streak": streak,
        "next_review_on": line.next_review_on,
    }
