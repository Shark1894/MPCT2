"""Deviation drill: what a session needs, the deviations faced, and their schedule.

The browser runs the games and the engine; the server supplies your lines and what's in your
repertoire (to tell book moves from deviations), the explorer's popular moves where it has
them cached, and keeps each deviation faced (deviation_items). Misses (autopilot, wrong) are
scheduled like lines; facing one again, in a game or as a review, counts as a review.
"""

import random
from datetime import date, datetime, timedelta, timezone

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.positions import position_key, walk_line
from app.core.scheduling import next_review_on, next_stage, user_plays_ply
from app.db.models import DeviationItem, Line, Move, Opening, Position
from app.repositories import gaps
from app.repositories.repertoire import NotFound, _opening_lines_moves, add_line, get_opening
from app.repositories.training import GOOD_LOSS, current_streaks

VERDICTS = ("spotted", "lucky", "autopilot", "wrong")
MISSES = ("autopilot", "wrong")
MIN_EXPLORER_SHARE = 0.03  # popular deviations: at least this share of the explorer's games


class InvalidDeviation(ValueError):
    pass


def _repertoire_moves(s: Session, opening: Opening) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Every position in your repertoire (same repertoire and colour) -> moves played there:
    (yours, theirs), keyed by EPD."""
    rows = s.execute(
        select(Position.key, Move.ply, Move.uci)
        .join(Move, Move.position_before_id == Position.id)
        .join(Line, Line.id == Move.line_id)
        .join(Opening, Opening.id == Line.opening_id)
        .where(Opening.repertoire_id == opening.repertoire_id, Opening.color == opening.color, Line.paused_at.is_(None))
    ).all()
    mine: dict[str, set[str]] = {}
    theirs: dict[str, set[str]] = {}
    for key, ply, uci in rows:
        (mine if user_plays_ply(ply, opening.color) else theirs).setdefault(key, set()).add(uci)
    return ({k: sorted(v) for k, v in mine.items()}, {k: sorted(v) for k, v in theirs.items()})


def _explorer_moves(s: Session, keys: list[str]) -> dict[str, list[dict]]:
    """Popular moves (explorer cache) in these positions: [{uci, san, games, share}], most played first."""
    out = {}
    for key, data in gaps.cached(s, keys).items():
        moves = data.get("moves") or []
        total = sum(m.get("white", 0) + m.get("draws", 0) + m.get("black", 0) for m in moves)
        if not total:
            continue
        rows = []
        for m in moves:
            n = m.get("white", 0) + m.get("draws", 0) + m.get("black", 0)
            if n / total >= MIN_EXPLORER_SHARE and m.get("uci"):
                rows.append({"uci": m["uci"], "san": m.get("san", ""), "games": n, "share": round(n / total, 3)})
        if rows:
            out[key] = sorted(rows, key=lambda r: -r["games"])
    return out


def drill_session(s: Session, opening_id: int, tag_id: int | None = None, count: int = 10, seed: int | None = None) -> dict:
    """Due deviation reviews (this opening) and `count` random lines to play, with your
    repertoire's moves and the explorer's popular moves for the positions in them."""
    from app.repositories.tags import lines_with_tag

    opening = get_opening(s, opening_id)
    moves = _opening_lines_moves(s, opening_id)
    paused = set(s.scalars(select(Line.id).where(Line.opening_id == opening_id, Line.paused_at.is_not(None))))
    ids = sorted(set(moves) - paused)
    if tag_id is not None:
        ids = sorted(set(ids) & lines_with_tag(s, opening_id, tag_id))
    ids = [i for i in ids if len(moves[i]) >= 3]
    rng = random.Random(seed)
    picked = ids if len(ids) <= count else rng.sample(ids, count)
    rng.shuffle(picked)
    streaks = current_streaks(s, picked)
    games = [{"id": i, "streak": streaks[i], "moves": moves[i]} for i in picked]
    mine, theirs = _repertoire_moves(s, opening)
    keys = set()
    for g in games:
        board = chess.Board()
        for m in g["moves"]:
            if not user_plays_ply(m["ply"], opening.color):
                keys.add(position_key(board))
            board.push_uci(m["uci"])
    return {
        "opening": {"id": opening.id, "name": opening.name, "color": opening.color},
        "total_lines": len(ids),
        "due": [_item_dict(d) for d in due_items(s, opening_id)],
        "games": games,
        "mine": mine,
        "theirs": theirs,
        "explorer": _explorer_moves(s, sorted(keys)),
    }


def due_items(s: Session, opening_id: int) -> list[DeviationItem]:
    return list(
        s.scalars(
            select(DeviationItem)
            .outerjoin(Line, Line.id == DeviationItem.line_id)
            .where(
                DeviationItem.opening_id == opening_id,
                DeviationItem.dismissed.is_(False),
                DeviationItem.next_review_on <= date.today(),
                Line.paused_at.is_(None),  # none for items without a line (outer join)
            )
            .order_by(DeviationItem.next_review_on, DeviationItem.id)
        ).all()
    )


def _item_dict(d: DeviationItem) -> dict:
    return {
        "id": d.id,
        "opening_id": d.opening_id,
        "line_id": d.line_id,
        "fen": d.fen,
        "moves": d.moves.split(),
        "sans": d.sans.split(),
        "book_uci": d.book_uci,
        "book_san": d.book_san,
        "usual_uci": d.usual_uci,
        "usual_san": d.usual_san,
        "best_uci": d.best_uci,
        "best_san": d.best_san,
        "reply_uci": d.reply_uci,
        "reply_san": d.reply_san,
        "reply_loss": d.reply_loss,
        "verdict": d.verdict,
        "streak": d.streak,
        "next_review_on": d.next_review_on,
        "due": d.next_review_on is not None and d.next_review_on <= date.today(),
        "reviews": d.reviews,
        "correct": d.correct,
        "times_faced": d.times_faced,
        "added_line_id": d.added_line_id,
        "last_faced_at": d.last_faced_at,
    }


def _san(board: chess.Board, uci: str | None) -> str | None:
    if not uci:
        return None
    if not _legal(board, uci):
        raise InvalidDeviation(f"{uci} isn't legal here")
    return board.san(chess.Move.from_uci(uci))


def verdict_for(reply_uci: str, usual_uci: str | None, loss: float) -> str:
    good = loss < GOOD_LOSS
    usual = usual_uci is not None and reply_uci == usual_uci
    if good:
        return "lucky" if usual else "spotted"
    return "autopilot" if usual else "wrong"


def _schedule(d: DeviationItem, correct: bool, first: bool) -> None:
    """A miss starts its own schedule (due tomorrow); after that, facing it again is a review."""
    if d.next_review_on is None:
        if not correct:
            d.streak, d.relearning = 0, False
            d.next_review_on = date.today() + timedelta(days=1)
        return
    if first:
        return
    d.reviews += 1
    d.correct += int(correct)
    d.streak = next_stage(d.streak, correct, d.relearning)
    d.next_review_on = next_review_on(d.streak, correct)
    d.relearning = not correct


def record_deviation(
    s: Session,
    opening_id: int,
    line_id: int | None,
    moves: list[str],
    book_uci: str,
    usual_uci: str | None,
    best_uci: str,
    reply_uci: str,
    reply_loss: float,
) -> dict:
    """A deviation faced in a game: `moves` from the start, the deviation last. Updates the
    item if you've faced this position before (in this opening)."""
    opening = get_opening(s, opening_id)
    walked = walk_line(moves)
    if len(walked) < 2 or user_plays_ply(len(walked), opening.color):
        raise InvalidDeviation("The last move has to be the opponent's")
    board = chess.Board()
    for m in walked[:-1]:
        board.push_uci(m.uci)
    book_san = _san(board, book_uci)
    if book_uci == walked[-1].uci:
        raise InvalidDeviation("That's the book move, not a deviation")
    board_book = board.copy()
    board_book.push_uci(book_uci)
    usual_san = None
    if usual_uci:
        if _legal(board_book, usual_uci):
            usual_san = board_book.san(chess.Move.from_uci(usual_uci))
        else:
            usual_uci = None
    board.push_uci(walked[-1].uci)
    best_san = _san(board, best_uci)
    reply_san = _san(board, reply_uci)
    key = position_key(board)
    verdict = verdict_for(reply_uci, usual_uci if usual_uci and _legal(board, usual_uci) else None, reply_loss)
    if line_id is not None and s.get(Line, line_id) is None:
        line_id = None
    d = s.scalar(select(DeviationItem).where(DeviationItem.opening_id == opening_id, DeviationItem.key == key))
    first = d is None
    if first:
        d = DeviationItem(opening_id=opening_id, key=key, fen=board.fen(), times_faced=1)
        s.add(d)
    else:
        d.times_faced += 1
        d.dismissed = False  # met it again: back in the list
    d.line_id = line_id
    d.moves = " ".join(m.uci for m in walked)
    d.sans = " ".join(m.san for m in walked)
    d.book_uci, d.book_san, d.usual_uci, d.usual_san = book_uci, book_san, usual_uci, usual_san
    d.best_uci, d.best_san = best_uci, best_san
    d.reply_uci, d.reply_san, d.reply_loss, d.verdict = reply_uci, reply_san, round(reply_loss, 1), verdict
    d.last_faced_at = datetime.now(timezone.utc)
    _schedule(d, verdict not in MISSES, first)
    s.flush()
    return _item_dict(d)


def _legal(board: chess.Board, uci: str) -> bool:
    try:
        return chess.Move.from_uci(uci) in board.legal_moves
    except ValueError:
        return False


def review_item(s: Session, item_id: int, reply_uci: str, reply_loss: float, best_uci: str | None = None) -> dict:
    """A scheduled deviation answered again (in the drill's review part)."""
    d = _get(s, item_id)
    board = chess.Board(d.fen)
    d.reply_san = _san(board, reply_uci)
    d.reply_uci, d.reply_loss = reply_uci, round(reply_loss, 1)
    if best_uci:
        d.best_san, d.best_uci = _san(board, best_uci), best_uci
    usual = d.usual_uci if d.usual_uci and _legal(board, d.usual_uci) else None
    d.verdict = verdict_for(reply_uci, usual, reply_loss)
    d.last_faced_at = datetime.now(timezone.utc)
    if d.next_review_on is None:  # not scheduled (e.g. dismissed then reviewed): start if missed
        _schedule(d, d.verdict not in MISSES, True)
    else:
        _schedule(d, d.verdict not in MISSES, False)
    s.flush()
    return _item_dict(d)


def _get(s: Session, item_id: int) -> DeviationItem:
    d = s.get(DeviationItem, item_id)
    if d is None:
        raise NotFound(f"Deviation {item_id} not found")
    return d


def list_items(s: Session, opening_id: int) -> dict:
    get_opening(s, opening_id)
    items = s.scalars(
        select(DeviationItem)
        .where(DeviationItem.opening_id == opening_id, DeviationItem.dismissed.is_(False))
        .order_by(DeviationItem.last_faced_at.desc(), DeviationItem.id.desc())
    ).all()
    out = [_item_dict(d) for d in items]
    return {"items": out, "due": sum(1 for d in out if d["due"])}


def dismiss(s: Session, item_id: int) -> None:
    """Remove from the list (and its schedule). Facing it again in a game brings it back."""
    d = _get(s, item_id)
    d.dismissed = True
    d.next_review_on = None


def add_to_repertoire(s: Session, item_id: int, uci: str) -> dict:
    """Add the deviation and your answer `uci` to the opening as a line."""
    d = _get(s, item_id)
    board = chess.Board(d.fen)
    if not _legal(board, uci):
        raise InvalidDeviation(f"{uci} isn't legal here")
    result = add_line(s, d.opening_id, d.moves.split() + [uci])
    d.added_line_id = result.line_id
    d.next_review_on = None  # it's a line now: trained with the others
    s.flush()
    return {**_item_dict(d), "status": result.status}
