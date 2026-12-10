"""Opening dashboard: stats, per-line review history, and resets.

Practice reviews (retries) are left out of the history and stats, as they don't
affect the schedule.
"""

from datetime import date

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import Line, LineReview
from app.repositories.repertoire import NotFound, _opening_lines_moves, get_opening, opening_summary
from app.repositories.training import current_streaks

RECENT = 5  # results shown per line


def dashboard(s: Session, opening_id: int, tag_id: int | None = None, rest: bool = False) -> dict:
    """Stats and lines for an opening, or for one branch of it when tag_id is given (with `rest`,
    just its lines in none of its sub-branches)."""
    from app.repositories.tags import lines_with_tag, tag_in_opening, tagged_line_ids

    summary = opening_summary(s, opening_id)
    tag_lines = tagged_line_ids(s, opening_id)
    q = select(Line).where(Line.opening_id == opening_id)
    if tag_id is not None:
        tag_in_opening(s, opening_id, tag_id)
        q = q.where(Line.id.in_((lines_with_tag(s, opening_id, tag_id, True) if rest else tag_lines[tag_id]) or {-1}))
    lines = s.scalars(q.order_by(Line.next_review_on, Line.id)).all()
    ids = [line.id for line in lines]
    line_tags: dict[int, list[int]] = {line_id: [] for line_id in ids}
    for t_id, members in tag_lines.items():
        for line_id in members & set(ids):
            line_tags[line_id].append(t_id)
    moves = _opening_lines_moves(s, opening_id)
    streaks = current_streaks(s, ids)

    history: dict[int, list[tuple[bool, object]]] = {line_id: [] for line_id in ids}
    if ids:
        rows = s.execute(
            select(LineReview.line_id, LineReview.correct, LineReview.reviewed_at)
            .where(LineReview.line_id.in_(ids), LineReview.practice.is_(False))
            .order_by(LineReview.line_id, LineReview.reviewed_at, LineReview.id)
        ).all()
        for line_id, correct, reviewed_at in rows:
            history[line_id].append((correct, reviewed_at))

    from app.repositories.insights import branch_breakdown, forecast, mastery, problem_positions, reviewed_line_ids

    from app.core import srs
    from app.repositories import srs_settings

    today = date.today()
    scheduler = srs.Scheduler(srs_settings.get(s))

    def recall_now(line):
        if not line.srs_stability or not line.srs_reviewed_on:
            return None
        return scheduler.retrievability(srs.Memory(line.srs_stability, line.srs_difficulty), (today - line.srs_reviewed_on).days)

    # Paused lines are listed (flagged) but left out of the stats, forecast and breakdowns.
    live = [line for line in lines if line.paused_at is None]
    live_ids = [line.id for line in live]
    reviewed = reviewed_line_ids(s, live_ids)
    total_reviews = sum(len(history[i]) for i in live_ids)
    total_correct = sum(1 for i in live_ids for correct, _ in history[i] if correct)
    return {
        "opening": summary,
        "tag_id": tag_id,
        "rest": rest,
        "stats": {
            "lines": len(live),
            "paused": len(lines) - len(live),
            "due": sum(1 for line in live if line.next_review_on <= today),
            "next_review_on": min((line.next_review_on for line in live), default=None),
            "reviews": total_reviews,
            "accuracy": round(total_correct / total_reviews, 3) if total_reviews else None,
            "mastery": mastery(live_ids, streaks, reviewed),
            "scheduler": scheduler.settings.scheduler,
        },
        "forecast": forecast([line.next_review_on for line in live], today),
        "branches": branch_breakdown(
            s, opening_id, live_ids, streaks, reviewed, {line.id for line in live if line.next_review_on <= today}
        ),
        "problems": problem_positions(s, live_ids, moves),
        "lines": [
            {
                "id": line.id,
                "moves": [m["san"] for m in moves.get(line.id, [])],
                "next_review_on": line.next_review_on,
                "streak": streaks[line.id],
                "stability": line.srs_stability,
                "recall": recall_now(line),
                "recent": [correct for correct, _ in history[line.id][-RECENT:]],  # oldest first
                "reviews": len(history[line.id]),
                "correct": sum(1 for correct, _ in history[line.id] if correct),
                "last_reviewed_at": history[line.id][-1][1] if history[line.id] else None,
                "tags": sorted(line_tags[line.id]),
                "bookmarked": line.bookmarked_at is not None,
                "bookmark_note": line.bookmark_note,
                "paused": line.paused_at is not None,
            }
            for line in lines
        ],
    }


def reset_line(s: Session, line_id: int) -> None:
    """Forget a line's review history and make it due today (as if newly added)."""
    line = s.get(Line, line_id)
    if line is None:
        raise NotFound(f"Line {line_id} not found")
    s.execute(delete(LineReview).where(LineReview.line_id == line_id))  # move attempts cascade
    line.next_review_on = date.today()
    line.srs_stability = line.srs_difficulty = line.srs_reviewed_on = None
    line.stage = 0
    s.flush()


def reset_opening(s: Session, opening_id: int) -> int:
    """Reset every line in an opening. Returns how many lines were reset."""
    get_opening(s, opening_id)
    line_ids = select(Line.id).where(Line.opening_id == opening_id)
    s.execute(delete(LineReview).where(LineReview.line_id.in_(line_ids)))
    result = s.execute(update(Line).where(Line.opening_id == opening_id).values(next_review_on=date.today(), stage=0, srs_stability=None, srs_difficulty=None, srs_reviewed_on=None))
    return result.rowcount


def delete_all_lines(s: Session, opening_id: int) -> int:
    get_opening(s, opening_id)
    result = s.execute(delete(Line).where(Line.opening_id == opening_id))  # moves + history cascade
    return result.rowcount
