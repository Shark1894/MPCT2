"""Puzzles: picking the next one near your rating, recording attempts, your rating and stats.

The next puzzle is a random one within RATING_WINDOW of your rating that you haven't tried
yet (widening if nothing is left), skipping puzzles players disliked. Random choice uses
the precomputed `rnd` key: start at a random point in its index and take the first match,
so it's quick even across 6 million puzzles.

Only the first go at a puzzle is rated, as on Lichess; retries are recorded but unrated.
"""

import random

import chess
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core import openings
from app.core.glicko import Rating, update
from app.core.puzzles import THEMES
from app.db.models import Line, Move, Opening, Position, Puzzle, PuzzleAttempt, PuzzleImport, PuzzleRating, Repertoire
from app.repositories.repertoire import NotFound, get_opening

RATING_WINDOW = 200
WIDER = (200, 400, 800, 5000)
MIN_POPULARITY = 0  # Lichess popularity is -100..100 from player votes
MIN_PLAYS = 20
HISTORY_DAYS = 365
RECENT = 20
PROVISIONAL_RD = 110  # above this the rating is still settling


class PuzzlesUnavailable(RuntimeError):
    pass


class InvalidPuzzle(ValueError):
    pass


def get_rating(s: Session) -> Rating:
    row = s.get(PuzzleRating, 1)
    return Rating(row.rating, row.rd, row.volatility) if row else Rating()


def _set_rating(s: Session, r: Rating) -> None:
    row = s.get(PuzzleRating, 1)
    if row is None:
        s.add(PuzzleRating(id=1, rating=r.rating, rd=r.rd, volatility=r.volatility))
    else:
        row.rating, row.rd, row.volatility = r.rating, r.rd, r.volatility


def _puzzle_dict(s: Session, p: Puzzle) -> dict:
    tries = s.scalar(select(func.count()).where(PuzzleAttempt.puzzle_id == p.id))
    return {
        "id": p.id,
        "fen": p.fen,
        "moves": p.moves.split(),
        "rating": p.rating,
        "rating_deviation": p.rating_deviation,
        "popularity": p.popularity,
        "nb_plays": p.nb_plays,
        "themes": p.themes,
        "theme_names": [THEMES.get(t, t) for t in p.themes if t in THEMES],
        "opening_tags": [openings.label(t) for t in p.opening_tags],
        "game_url": p.game_url,
        "tried": tries,
    }


_PICK = """
SELECT id FROM puzzles p
WHERE p.rnd {cmp} :r
  AND p.rating BETWEEN :lo AND :hi
  AND p.popularity >= :pop AND p.nb_plays >= :plays
  {theme}
  {opening}
  AND NOT EXISTS (SELECT 1 FROM puzzle_attempts a WHERE a.puzzle_id = p.id)
  AND NOT (p.id = ANY(:exclude))
ORDER BY p.rnd {order}
LIMIT 1
"""


def opening_tags(s: Session, opening_id: int) -> dict[str, str]:
    """The Lichess puzzle opening tags (-> readable name) of one of your openings.

    Lichess names a game by the deepest named position it reached, so a game tagged with a
    named position P on your line left it before the line's next named position Q (or the
    line has none). If only your own moves lie between P and Q, such a game left by a move you
    don't play (1.e4 in a Caro-Kann is "King's Pawn Game"), so P doesn't count."""
    opening = get_opening(s, opening_id)
    mine = 1 if opening.color == "white" else 0  # ply % 2 of your moves
    named = openings.named_positions()
    rows = s.execute(
        select(Move.line_id, Move.ply, Position.key)
        .join(Position, Position.id == Move.position_after_id)
        .join(Line, Line.id == Move.line_id)
        .where(Line.opening_id == opening_id, Line.paused_at.is_(None))
        .order_by(Move.line_id, Move.ply)
    ).all()
    keys: set[str] = set()
    by_line: dict[int, list[tuple[int, str]]] = {}
    for line_id, ply, key in rows:
        by_line.setdefault(line_id, []).append((ply, key))
    for moves in by_line.values():
        hits = [i for i, (_, key) in enumerate(moves) if key in named]
        for a, b in zip(hits, hits[1:] + [None]):
            if b is None or any(moves[m][0] % 2 != mine for m in range(a + 1, b + 1)):
                keys.add(moves[a][1])
    return openings.tags_for_positions(keys)


def opening_choices(s: Session) -> dict:
    """What the puzzles can be filtered by: your openings (with the Lichess openings they
    match) and every Lichess opening family and variation."""
    mine = []
    for o, rep in s.execute(
        select(Opening, Repertoire.name).join(Repertoire, Repertoire.id == Opening.repertoire_id).order_by(Opening.color.desc(), Repertoire.name, Opening.name)
    ).all():
        tags = opening_tags(s, o.id)
        mine.append({
            "id": o.id,
            "name": o.name,
            "repertoire": rep,
            "color": o.color,
            "lichess": sorted(tags.values(), key=str.lower),
        })
    return {"mine": mine, "lichess": openings.choices()}


def next_puzzle(
    s: Session,
    theme: str | None = None,
    exclude: list[str] | None = None,
    rng=random,
    opening_id: int | None = None,
    opening_tag: str | None = None,
) -> dict:
    if not s.scalar(select(PuzzleImport.id).limit(1)):
        raise PuzzlesUnavailable("No puzzles yet: download the Lichess puzzle database first")
    if theme is not None and theme not in THEMES:
        raise InvalidPuzzle(f"Unknown theme '{theme}'")
    if opening_id is not None and opening_tag is not None:
        raise InvalidPuzzle("Choose one of your openings or a Lichess opening, not both")
    tags, about = None, ""
    if opening_id is not None:
        tags = list(opening_tags(s, opening_id))
        name = s.get(Opening, opening_id).name
        if not tags:
            raise InvalidPuzzle(f"None of {name}'s lines reach a named opening yet")
        about = f" in your {name}"
    elif opening_tag is not None:
        if opening_tag not in {c["tag"] for c in openings.choices()}:
            raise InvalidPuzzle(f"Unknown opening '{opening_tag}'")
        tags = [opening_tag]
        about = f" from the {openings.label(opening_tag)}"
    me = round(get_rating(s).rating)
    theme_sql = "AND p.themes @> ARRAY[CAST(:theme AS text)]" if theme else ""
    opening_sql = "AND p.opening_tags && CAST(:tags AS text[])" if tags else ""
    params = {"pop": MIN_POPULARITY, "plays": MIN_PLAYS, "exclude": exclude or [], "theme": theme, "tags": tags}
    for window in WIDER:
        r = rng.randrange(2**31)
        for cmp, order in ((">=", "ASC"), ("<", "DESC")):  # wrap around the random start
            pid = s.scalar(
                text(_PICK.format(cmp=cmp, order=order, theme=theme_sql, opening=opening_sql)),
                params | {"r": r, "lo": me - window, "hi": me + window},
            )
            if pid:
                return _puzzle_dict(s, s.get(Puzzle, pid)) | {"window": window}
    raise NotFound("No untried puzzles left" + (f" with the theme {THEMES[theme]}" if theme else "") + about)


def get_puzzle(s: Session, puzzle_id: str) -> dict:
    p = s.get(Puzzle, puzzle_id)
    if p is None:
        raise NotFound(f"Puzzle {puzzle_id} not found")
    return _puzzle_dict(s, p)


def record_attempt(s: Session, puzzle_id: str, solved: bool, seconds: int | None = None) -> dict:
    p = s.get(Puzzle, puzzle_id)
    if p is None:
        raise NotFound(f"Puzzle {puzzle_id} not found")
    rated = not s.scalar(select(PuzzleAttempt.id).where(PuzzleAttempt.puzzle_id == puzzle_id).limit(1))
    before = get_rating(s)
    after = update(before, p.rating, p.rating_deviation, 1.0 if solved else 0.0) if rated else before
    if rated:
        _set_rating(s, after)
    s.add(
        PuzzleAttempt(
            puzzle_id=puzzle_id, solved=solved, rated=rated, puzzle_rating=p.rating,
            rating_before=before.rating, rating_after=after.rating, rd_after=after.rd,
            seconds=seconds, themes=p.themes,
        )
    )
    s.flush()
    return {
        "puzzle_id": puzzle_id,
        "solved": solved,
        "rated": rated,
        "rating_before": round(before.rating),
        "rating_after": round(after.rating),
        "change": round(after.rating) - round(before.rating),
        "rd": round(after.rd),
        "provisional": after.rd > PROVISIONAL_RD,
    }


def _solver_fen(p: Puzzle | None) -> str | None:
    """The position you solve from (after the opponent's set-up move), for thumbnails; None if
    the puzzle is no longer in the database."""
    if p is None:
        return None
    try:
        board = chess.Board(p.fen)
        board.push_uci(p.moves.split()[0] if isinstance(p.moves, str) else p.moves[0])
        return board.fen()
    except (ValueError, IndexError):
        return None


def summary(s: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    r = get_rating(s)
    totals = s.execute(
        select(
            func.count(),
            func.count().filter(PuzzleAttempt.solved),
            func.count().filter(PuzzleAttempt.rated),
            func.count().filter(PuzzleAttempt.rated, PuzzleAttempt.solved),
        )
    ).one()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = s.execute(
        select(func.count(), func.count().filter(PuzzleAttempt.solved)).where(
            PuzzleAttempt.attempted_at >= day_start, PuzzleAttempt.rated
        )
    ).one()
    # Rating history: the last rating of each day (rated attempts), for the last year
    day = func.date(func.timezone("UTC", PuzzleAttempt.attempted_at))
    last_per_day = (
        select(day.label("day"), func.max(PuzzleAttempt.id).label("id"))
        .where(PuzzleAttempt.rated, PuzzleAttempt.attempted_at >= now - timedelta(days=HISTORY_DAYS))
        .group_by(day)
        .subquery()
    )
    history = [
        {"date": d, "rating": round(rating)}
        for d, rating in s.execute(
            select(last_per_day.c.day, PuzzleAttempt.rating_after)
            .join(PuzzleAttempt, PuzzleAttempt.id == last_per_day.c.id)
            .order_by(last_per_day.c.day)
        ).all()
    ]
    attempts = list(s.scalars(select(PuzzleAttempt).order_by(PuzzleAttempt.id.desc()).limit(RECENT)))
    shown = {p.id: p for p in s.scalars(select(Puzzle).where(Puzzle.id.in_({a.puzzle_id for a in attempts})))} if attempts else {}
    recent = [
        {
            "puzzle_id": a.puzzle_id,
            "fen": _solver_fen(shown.get(a.puzzle_id)),
            "attempted_at": a.attempted_at,
            "solved": a.solved,
            "rated": a.rated,
            "puzzle_rating": a.puzzle_rating,
            "change": round(a.rating_after) - round(a.rating_before),
            "themes": [THEMES[t] for t in a.themes if t in THEMES][:3],
        }
        for a in attempts
    ]
    # Theme results (rated attempts): where you're strongest and weakest
    themes = []
    for theme, n, ok in s.execute(
        text(
            "SELECT t, count(*), count(*) FILTER (WHERE solved) FROM puzzle_attempts, unnest(themes) t "
            "WHERE rated GROUP BY t HAVING count(*) >= 5"
        )
    ).all():
        if theme in THEMES and theme not in ("short", "long", "veryLong", "oneMove", "middlegame", "endgame", "opening", "crushing", "advantage", "equality"):
            themes.append({"theme": theme, "name": THEMES[theme], "attempts": n, "solved": ok})
    themes.sort(key=lambda t: t["solved"] / t["attempts"])
    return {
        "rating": round(r.rating),
        "rd": round(r.rd),
        "provisional": r.rd > PROVISIONAL_RD,
        "attempts": totals[0],
        "solved": totals[1],
        "rated": totals[2],
        "rated_solved": totals[3],
        "today": {"attempts": today[0], "solved": today[1]},
        "history": history,
        "recent": recent,
        "themes": themes,
    }


def status(s: Session) -> dict:
    last = s.scalar(select(PuzzleImport).order_by(PuzzleImport.id.desc()).limit(1))
    return {
        "puzzles": last.puzzles if last else 0,
        "imported_at": last.finished_at if last else None,
        "source": last.source if last else None,
    }
