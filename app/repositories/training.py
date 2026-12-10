"""Training: which lines to review, and recording a finished review.

The browser runs the session; the server decides what's due and owns the schedule.
A review is recorded once, when a line is finished, so abandoning a line half-way
leaves no trace (the legacy app logged a failure the moment a line started).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core import srs
from app.core.scheduling import LINE_LAPSE_DROP, next_review_on, next_stage, user_plays_ply
from app.core.srs import stage_of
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
    """Each line's stage (0 if never reviewed)."""
    if not line_ids:
        return {}
    rows = s.execute(select(Line.id, Line.stage).where(Line.id.in_(line_ids))).all()
    streaks = dict.fromkeys(line_ids, 0)
    streaks.update(dict(rows))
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
    if line_id is None:
        q = q.where(Line.paused_at.is_(None))  # paused lines only when asked for by id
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


GOOD_LOSS = 5.0  # a move giving away less than this many win% against the best is good
ALTERNATIVE_AFTER = 3  # the same good alternative this many times: suggest making it your move


def record_review(
    s: Session,
    line_id: int,
    attempts: list[dict],
    practice: bool = False,
    from_ply: int | None = None,
    to_ply: int | None = None,
    transposed: bool = False,
) -> dict:
    """Record a finished review of a line.

    attempts: every move the user tried, in order: [{"ply": 3, "uci": "g1f3", "loss": 2.1}, ...]
    (loss: win% given away against the engine's best, for wrong moves the browser checked).
    Correctness is decided here against the stored line. The line counts as correct
    only if no wrong move was played. FSRS (app/core/srs.py) updates the line's memory (Good, or
    Again after a mistake) whichever scheduler is on. The dates come from the scheduler setting:
    the ladder (app/core/scheduling.py: up a stage when clean, down LINE_LAPSE_DROP after a
    mistake) or FSRS (due when predicted recall falls to the target). After a mistake it's due
    again today either way. A review of a line that isn't due yet is
    early: if clean it leaves the memory and schedule alone; a mistake counts as usual. Every one of the user's moves must have been played
    correctly in the end (hints guarantee that), otherwise the review is incomplete and
    rejected.

    Part of a line (from_ply / to_ply: the user's moves between them, inclusive) is a
    'partial' review: reached by transposing into this line, or played in the deviation
    drill. Mistakes count as usual; a clean one changes nothing.

    transposed: the user left this line by playing a move that transposes into another of
    their lines (the last attempt). Neutral: kept as practice, no schedule change, and the
    line doesn't have to be complete.
    """
    line = s.get(Line, line_id)
    if line is None:
        raise NotFound(f"Line {line_id} not found")
    color = line.opening.color
    moves: dict[int, Move] = {m.ply: m for m in line.moves}
    partial = (from_ply is not None or to_ply is not None) and not transposed
    lo, hi = from_ply or 1, to_ply or max(moves, default=0)
    user_plies = {ply for ply in moves if user_plays_ply(ply, color) and (not partial or lo <= ply <= hi)}

    checked = []
    for a in attempts:
        ply, uci = a["ply"], a["uci"]
        if ply not in user_plies:
            raise InvalidReview(f"Ply {ply} is not one of your moves in this line")
        checked.append((moves[ply], uci, uci == moves[ply].uci, a.get("loss")))

    if transposed:
        if not checked or checked[-1][2]:
            raise InvalidReview("A transposition ends with the move that left the line")
        if any(not ok for _, _, ok, _ in checked[:-1]):
            raise InvalidReview("A transposition can't follow a mistake")  # the browser treats it as a miss then
        if any(ply > checked[-1][0].ply for ply in {m.ply for m, _, ok, _ in checked if ok}):
            raise InvalidReview("Moves after the transposition belong to the other line")
    else:
        solved = {move.ply for move, _, ok, _ in checked if ok}
        if user_plies - solved:
            raise InvalidReview("Review incomplete: not every move in the line was played")

    mistakes = 0 if transposed else sum(1 for _, _, ok, _ in checked if not ok)
    correct = mistakes == 0
    from app.repositories import srs_settings

    latest = _latest_real_reviews(s, [line_id])
    relearning = bool(latest) and not latest[0][2]
    previous = line.stage
    practice = practice or transposed
    # Early: the line isn't due yet. A clean early run counts towards accuracy but can't
    # move the line up a stage (otherwise training it repeatedly would skip the waits);
    # a mistake still counts, because it shows the line isn't known. (A line being
    # relearned is due the day of the mistake, so its reviews aren't early.)
    early = not practice and not partial and not relearning and line.next_review_on > date.today()
    if transposed:
        kind = "transposed"
    elif practice:
        kind = "practice"
    elif partial:
        kind = "partial"
    else:
        kind = "relearn" if relearning else "early" if early else "due"
    rating = recall = memory = None
    settings = srs_settings.get(s)
    scheduler = srs.Scheduler(settings)
    stability_before, gap = line.srs_stability, (date.today() - line.srs_reviewed_on).days if line.srs_reviewed_on else None
    if practice or ((early or partial) and correct):
        streak = previous  # no change to the memory or schedule
    else:
        today = date.today()
        before = srs.Memory(line.srs_stability, line.srs_difficulty) if line.srs_stability else None
        days = (today - line.srs_reviewed_on).days if line.srs_reviewed_on else 0
        rating = srs.rating_for(correct)
        recall = scheduler.retrievability(before, days)
        memory, interval = scheduler.review(before, rating, days)
        line.srs_stability, line.srs_difficulty, line.srs_reviewed_on = memory.stability, memory.difficulty, today
        if settings.scheduler == srs.FSRS:
            line.next_review_on = scheduler.due_on(interval, today)
            streak = stage_of(memory.stability)
        else:
            streak = next_stage(previous, correct, relearning, drop=LINE_LAPSE_DROP)
            line.next_review_on = next_review_on(streak, correct, today)
        line.stage = streak

    review = LineReview(
        line_id=line_id,
        correct=correct,
        practice=practice,
        mistakes=mistakes,
        streak=streak,
        stage_before=previous,
        kind=kind,
        rating=rating,
        recall=recall,
        stability=memory.stability if memory else None,
        difficulty=memory.difficulty if memory else None,
    )
    s.add(review)
    s.flush()
    s.add_all(
        MoveAttempt(line_review_id=review.id, move_id=move.id, played_uci=uci, correct=ok, loss=loss)
        for move, uci, ok, loss in checked
    )
    s.flush()
    after = srs.Memory(line.srs_stability, line.srs_difficulty) if line.srs_stability else None
    due_days = (line.next_review_on - line.srs_reviewed_on).days if after and line.srs_reviewed_on else None
    recall_at_due = scheduler.retrievability(after, due_days) if due_days is not None else None
    alerts = [] if practice else _new_alternatives(s, line, [(m, u) for m, u, ok, loss in checked if not ok and loss is not None and loss < GOOD_LOSS])
    return {
        "line_id": line_id,
        "correct": correct,
        "mistakes": mistakes,
        "practice": practice,
        "early": early,
        "kind": kind,
        "streak": streak,
        "next_review_on": line.next_review_on,
        "recall": recall,
        "stability": line.srs_stability,
        "stability_before": stability_before,
        "difficulty": line.srs_difficulty,
        "days_since": gap,  # days since the previous counted review (None if there wasn't one)
        "counted": memory is not None,  # the line's memory was updated by this review
        "recall_at_due": recall_at_due,  # predicted recall on next_review_on
        "alerts": alerts,
    }


def line_memory(s: Session, line_id: int, history_limit: int = 50) -> dict:
    """A line's FSRS memory and why it's scheduled when it is: stability, difficulty, predicted
    recall now and at the due date, and its reviews newest first (with the memory after each)."""
    from app.repositories import srs_settings

    line = s.get(Line, line_id)
    if line is None:
        raise NotFound(f"Line {line_id} not found")
    settings = srs_settings.get(s)
    scheduler = srs.Scheduler(settings)
    today = date.today()
    memory = srs.Memory(line.srs_stability, line.srs_difficulty) if line.srs_stability else None
    days = (today - line.srs_reviewed_on).days if line.srs_reviewed_on else None
    due_days = (line.next_review_on - line.srs_reviewed_on).days if line.srs_reviewed_on else None
    reviews = s.scalars(
        select(LineReview).where(LineReview.line_id == line_id).order_by(LineReview.reviewed_at.desc(), LineReview.id.desc()).limit(history_limit)
    ).all()
    return {
        "line_id": line.id,
        "stage": line.stage,
        "scheduler": settings.scheduler,
        "stability": line.srs_stability,
        "difficulty": line.srs_difficulty,
        "reviewed_on": line.srs_reviewed_on,
        "next_review_on": line.next_review_on,
        "days_since": days,
        "recall_now": scheduler.retrievability(memory, days) if memory else None,
        "recall_at_due": scheduler.retrievability(memory, due_days) if memory and due_days is not None else None,
        "retention": settings.retention,
        "max_interval": settings.max_interval,
        "fitted": tuple(settings.parameters) != srs.DEFAULT_PARAMETERS,
        "reviews": [
            {
                "reviewed_at": r.reviewed_at,
                "kind": r.kind,
                "correct": r.correct,
                "mistakes": r.mistakes,
                "rating": r.rating,
                "recall": r.recall,
                "stability": r.stability,
                "difficulty": r.difficulty,
            }
            for r in reviews
        ],
    }


# ---- moves you keep playing instead ------------------------------------------------


def _alternative_counts(s: Session, repertoire_id: int, position_ids: list[int] | None = None):
    """(position_id, played_uci) -> (good tries, worst loss) for wrong moves in real reviews."""
    from sqlalchemy import func

    from app.db.models import Opening

    q = (
        select(Move.position_before_id, MoveAttempt.played_uci, func.count(), func.max(MoveAttempt.loss))
        .join(Move, Move.id == MoveAttempt.move_id)
        .join(LineReview, LineReview.id == MoveAttempt.line_review_id)
        .join(Line, Line.id == Move.line_id)
        .join(Opening, Opening.id == Line.opening_id)
        .where(
            Opening.repertoire_id == repertoire_id,
            MoveAttempt.correct.is_(False),
            MoveAttempt.loss.is_not(None),
            LineReview.practice.is_(False),
        )
        .group_by(Move.position_before_id, MoveAttempt.played_uci)
    )
    if position_ids is not None:
        q = q.where(Move.position_before_id.in_(position_ids or [-1]))
    return {(pos, uci): (n, worst) for pos, uci, n, worst in s.execute(q).all()}


def _dismissed(s: Session, repertoire_id: int) -> dict[tuple[int, str], int]:
    from app.db.models import AlternativeDismissal

    rows = s.execute(
        select(AlternativeDismissal.position_id, AlternativeDismissal.uci, AlternativeDismissal.count).where(
            AlternativeDismissal.repertoire_id == repertoire_id
        )
    ).all()
    return {(p, u): c for p, u, c in rows}


def _qualifies(n: int, worst: float, dismissed_at: int | None) -> bool:
    if worst is None or worst >= GOOD_LOSS or n < ALTERNATIVE_AFTER:
        return False
    return dismissed_at is None or n >= dismissed_at + ALTERNATIVE_AFTER


def _new_alternatives(s: Session, line: Line, good_wrong: list[tuple[Move, str]]) -> list[dict]:
    """Alternatives that have just qualified with this review (to say so at the end of training)."""
    if not good_wrong:
        return []
    rep = line.opening.repertoire_id
    counts = _alternative_counts(s, rep, [m.position_before_id for m, _ in good_wrong])
    dismissed = _dismissed(s, rep)
    out, seen = [], set()
    for move, uci in good_wrong:
        k = (move.position_before_id, uci)
        if k in seen or k not in counts:
            continue
        seen.add(k)
        n, worst = counts[k]
        before = n - sum(1 for m, u in good_wrong if (m.position_before_id, u) == k)
        if _qualifies(n, worst, dismissed.get(k)) and not _qualifies(before, worst, dismissed.get(k)):
            out.append({"position_id": move.position_before_id, "uci": uci, "san": _san(move, uci), "book_san": move.san, "count": n})
    return out


def _san(move: Move, uci: str) -> str:
    return _san_at(s_key(move), uci)


def s_key(move: Move) -> str:
    from sqlalchemy.orm import object_session

    from app.db.models import Position

    return object_session(move).get(Position, move.position_before_id).key


def _san_at(key: str, uci: str) -> str:
    import chess

    board = chess.Board(None)
    board.set_epd(key)
    try:
        return board.san(chess.Move.from_uci(uci))
    except (ValueError, AssertionError):
        return uci


def list_alternatives(s: Session, opening_id: int) -> list[dict]:
    """Moves you keep playing instead of your repertoire move, in positions of this opening:
    the same move ALTERNATIVE_AFTER+ times, each within GOOD_LOSS of the best. Most played first."""
    from app.db.models import Position

    opening = get_opening(s, opening_id)
    rows = s.execute(
        select(Move.position_before_id, Move.line_id, Move.ply, Move.uci, Move.san)
        .join(Line, Line.id == Move.line_id)
        .where(Line.opening_id == opening_id, Line.paused_at.is_(None))
        .order_by(Move.line_id, Move.ply)
    ).all()
    color = opening.color
    mine: dict[int, dict] = {}  # position -> {line_id, ply, book: {uci: san}}
    for pos, line_id, ply, uci, san in rows:
        if not user_plays_ply(ply, color):
            continue
        e = mine.setdefault(pos, {"line_id": line_id, "ply": ply, "book": {}})
        e["book"].setdefault(uci, san)
    if not mine:
        return []
    counts = _alternative_counts(s, opening.repertoire_id, list(mine))
    dismissed = _dismissed(s, opening.repertoire_id)
    keys = dict(s.execute(select(Position.id, Position.key).where(Position.id.in_({p for p, _ in counts} or {-1}))).all())
    path_moves = _opening_lines_moves(s, opening_id)
    out = []
    for (pos, uci), (n, worst) in counts.items():
        if pos not in mine or uci in mine[pos]["book"] or not _qualifies(n, worst, dismissed.get((pos, uci))):
            continue
        e = mine[pos]
        path = [m for m in path_moves.get(e["line_id"], []) if m["ply"] < e["ply"]]
        out.append(
            {
                "position_id": pos,
                "uci": uci,
                "san": _san_at(keys[pos], uci),
                "count": n,
                "worst_loss": round(worst, 1),
                "book": [{"uci": u, "san": sn} for u, sn in e["book"].items()],
                "path": [{"uci": m["uci"], "san": m["san"]} for m in path],
            }
        )
    out.sort(key=lambda x: (-x["count"], len(x["path"])))
    return out


def dismiss_alternative(s: Session, opening_id: int, position_id: int, uci: str) -> None:
    from sqlalchemy.dialects.postgresql import insert

    from app.db.models import AlternativeDismissal

    opening = get_opening(s, opening_id)
    n, _ = _alternative_counts(s, opening.repertoire_id, [position_id]).get((position_id, uci), (0, None))
    stmt = insert(AlternativeDismissal).values(repertoire_id=opening.repertoire_id, position_id=position_id, uci=uci, count=n)
    s.execute(stmt.on_conflict_do_update(index_elements=["repertoire_id", "position_id", "uci"], set_={"count": n}))


# ---- transpositions -------------------------------------------------------------------


def find_transposition(s: Session, opening_id: int, fen: str, exclude_line_id: int | None = None) -> dict | None:
    """Another of your lines (same repertoire and colour) that goes through this position with
    the opponent to move: training carries on in it. Same opening first, then the most overdue.
    Returns {opening, line (as in training_lines), from_ply} or None."""
    import chess

    from app.core.positions import position_key
    from app.db.models import Opening, Position

    opening = get_opening(s, opening_id)
    try:
        key = position_key(chess.Board(fen))
    except ValueError:
        return None
    pos = s.scalar(select(Position.id).where(Position.key == key))
    if pos is None:
        return None
    rows = s.execute(
        select(Move.line_id, Move.ply, Line.opening_id, Line.next_review_on)
        .join(Line, Line.id == Move.line_id)
        .join(Opening, Opening.id == Line.opening_id)
        .where(
            Move.position_before_id == pos,
            Opening.repertoire_id == opening.repertoire_id,
            Opening.color == opening.color,
            Line.id != (exclude_line_id or -1),
            Line.paused_at.is_(None),
        )
    ).all()
    rows = [r for r in rows if not user_plays_ply(r.ply, opening.color)]  # the opponent moves next
    if not rows:
        return None
    best = min(rows, key=lambda r: (r.opening_id != opening_id, r.next_review_on, r.line_id))
    data = training_lines(s, best.opening_id, line_id=best.line_id)
    return {"opening": data["opening"], "line": data["lines"][0], "from_ply": best.ply}
