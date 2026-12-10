"""Paused lines and repertoire conflicts.

A paused line keeps its moves, stage, FSRS memory and history, but is left out of training,
due counts, drills and the "is this in my repertoire" checks until it's resumed. Resuming
makes it due today with its stage unchanged (a miss drops it as usual).

A conflict is a position where it's your move and your live lines (same repertoire and
colour, so across openings too: positions are keyed by EPD) give more than one move.
Several replies for the opponent are just branches and never conflict.

Functions take a Session and never commit (see app.repositories.repertoire).
"""

from datetime import date, datetime, timezone

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.scheduling import user_plays_ply
from app.db.models import Line, Move, Opening, Position
from app.repositories.repertoire import NotFound, get_opening, get_repertoire


def _lines(s: Session, line_ids: list[int]) -> list[Line]:
    lines = list(s.scalars(select(Line).where(Line.id.in_(line_ids or [-1]))))
    missing = set(line_ids) - {line.id for line in lines}
    if missing:
        raise NotFound(f"Line {min(missing)} not found")
    return lines


def pause_lines(s: Session, line_ids: list[int]) -> int:
    """Pause these lines (already paused ones are left as they are). Returns how many were paused.
    Lines paused together get the same time, which groups them as one branch."""
    now = datetime.now(timezone.utc)
    lines = [line for line in _lines(s, line_ids) if line.paused_at is None]
    for line in lines:
        line.paused_at = now
    s.flush()
    return len(lines)


def resume_lines(s: Session, line_ids: list[int], swap: bool = False, force: bool = False) -> dict:
    """Resume paused lines: due today, stage kept.

    If that would give a second move somewhere your live lines already have one (or the lines
    disagree among themselves), nothing changes unless `swap` (pause the live lines with the
    other move there, then resume; refused if the lines disagree among themselves) or `force`
    (resume anyway). Returns {resumed, paused_others,
    conflicts}: the conflicts found (without swap/force: what blocked it; afterwards: what's left)."""
    lines = [line for line in _lines(s, line_ids) if line.paused_at is not None]
    ids = [line.id for line in lines]
    if not ids:
        return {"resumed": 0, "paused_others": 0, "conflicts": []}
    found = conflicts_for_lines(s, ids, as_live=True)
    paused_others = 0
    if found and not (swap or force):
        return {"resumed": 0, "paused_others": 0, "conflicts": found}
    if found and swap and not force:
        mine = set(ids)
        others: set[int] = set()
        for c in found:
            my_moves = {m["uci"] for m in c["moves"] if mine & set(m["line_ids"])}
            if len(my_moves) > 1:  # the resumed lines disagree among themselves: can't pick for you
                return {"resumed": 0, "paused_others": 0, "conflicts": found}
            for m in c["moves"]:
                if m["uci"] not in my_moves:
                    others.update(set(m["line_ids"]) - mine)
        paused_others = pause_lines(s, sorted(others))
    today = date.today()
    for line in lines:
        line.paused_at = None
        line.next_review_on = min(line.next_review_on, today)
    s.flush()
    return {"resumed": len(lines), "paused_others": paused_others, "conflicts": conflicts_for_lines(s, ids)}


# ---- conflicts --------------------------------------------------------------------------


def _scope_of(s: Session, line_ids: list[int]) -> list[tuple[int, str]]:
    """(repertoire id, colour) of these lines' openings."""
    return list(
        s.execute(
            select(Opening.repertoire_id, Opening.color)
            .join(Line, Line.opening_id == Opening.id)
            .where(Line.id.in_(line_ids or [-1]))
            .distinct()
        ).all()
    )


def conflicts_for_lines(s: Session, line_ids: list[int], as_live: bool = False) -> list[dict]:
    """Conflicts that involve these lines. as_live: count them as live even if paused (to see
    what resuming them would do)."""
    out = []
    for repertoire_id, color in _scope_of(s, line_ids):
        out += find_conflicts(s, repertoire_id, color, involving=set(line_ids), extra_live=set(line_ids) if as_live else None)
    return out


def find_conflicts(
    s: Session,
    repertoire_id: int,
    color: str,
    involving: set[int] | None = None,
    extra_live: set[int] | None = None,
) -> list[dict]:
    """Positions where it's your move and the live lines of the repertoire for this colour give
    more than one move. Each: {position_id, fen, path (SAN from the start), moves: [{uci, san,
    lines, line_ids, openings: [{id, name}]}]} (most lines first). involving: only conflicts
    with one of these lines in them. Ordered by how early the position comes."""
    live = Line.paused_at.is_(None)
    if extra_live:
        live = live | Line.id.in_(extra_live)
    rows = s.execute(
        select(Move.position_before_id, Move.ply, Move.uci, Move.san, Move.line_id, Opening.id, Opening.name)
        .join(Line, Line.id == Move.line_id)
        .join(Opening, Opening.id == Line.opening_id)
        .where(Opening.repertoire_id == repertoire_id, Opening.color == color, live)
    ).all()
    by_pos: dict[int, dict] = {}  # position -> {ply, moves: {uci: {...}}}
    for pos, ply, uci, san, line_id, oid, oname in rows:
        if not user_plays_ply(ply, color):
            continue
        e = by_pos.setdefault(pos, {"ply": ply, "line": (ply, line_id), "moves": {}})
        if ply < e["ply"]:
            e["ply"] = ply
        e["line"] = min(e["line"], (ply, line_id))
        m = e["moves"].setdefault(uci, {"uci": uci, "san": san, "line_ids": set(), "openings": {}})
        m["line_ids"].add(line_id)
        m["openings"][oid] = oname
    found = {
        pos: e
        for pos, e in by_pos.items()
        if len(e["moves"]) > 1
        and (involving is None or any(involving & m["line_ids"] for m in e["moves"].values()))
    }
    if not found:
        return []
    keys = dict(s.execute(select(Position.id, Position.key).where(Position.id.in_(list(found)))).all())
    path_lines = {e["line"][1] for e in found.values()}
    paths: dict[int, list[tuple[int, str]]] = {}
    for line_id, ply, san in s.execute(
        select(Move.line_id, Move.ply, Move.san).where(Move.line_id.in_(path_lines)).order_by(Move.line_id, Move.ply)
    ).all():
        paths.setdefault(line_id, []).append((ply, san))
    out = []
    for pos, e in found.items():
        ply, line_id = e["line"]
        moves = sorted(e["moves"].values(), key=lambda m: (-len(m["line_ids"]), m["san"]))
        out.append(
            {
                "position_id": pos,
                "fen": f"{keys[pos]} 0 {(ply - 1) // 2 + 1}",
                "ply": ply,
                "path": [san for p, san in paths.get(line_id, []) if p < ply],
                "moves": [
                    {
                        "uci": m["uci"],
                        "san": m["san"],
                        "lines": len(m["line_ids"]),
                        "line_ids": sorted(m["line_ids"]),
                        "openings": [{"id": oid, "name": name} for oid, name in sorted(m["openings"].items(), key=lambda x: x[1])],
                    }
                    for m in moves
                ],
            }
        )
    out.sort(key=lambda c: (c["ply"], c["path"]))
    return out


def repertoire_conflicts(s: Session, repertoire_id: int) -> list[dict]:
    """Every conflict in the repertoire, White's first; each with its colour."""
    get_repertoire(s, repertoire_id)
    out = []
    for color in ("white", "black"):
        out += [{**c, "color": color} for c in find_conflicts(s, repertoire_id, color)]
    return out


def keep_move(s: Session, repertoire_id: int, color: str, position_id: int, uci: str) -> int:
    """Settle a conflict: pause the live lines (repertoire, colour) that play another move than
    `uci` in this position. Returns how many lines were paused."""
    get_repertoire(s, repertoire_id)
    rows = s.execute(
        select(Move.line_id, Move.ply, Move.uci)
        .join(Line, Line.id == Move.line_id)
        .join(Opening, Opening.id == Line.opening_id)
        .where(
            Opening.repertoire_id == repertoire_id,
            Opening.color == color,
            Line.paused_at.is_(None),
            Move.position_before_id == position_id,
        )
    ).all()
    mine = [r for r in rows if user_plays_ply(r.ply, color)]
    if not any(r.uci == uci for r in mine):
        raise NotFound(f"{uci} isn't a live repertoire move in that position")
    return pause_lines(s, sorted({r.line_id for r in mine if r.uci != uci}))


# ---- paused branches ------------------------------------------------------------------------


def paused_branches(s: Session, opening_id: int) -> list[dict]:
    """The opening's paused lines, grouped by when they were paused (lines paused together = one
    branch): {paused_at, line_ids, lines, path (the moves the lines share, SAN), fen (there)}.
    Newest first."""
    get_opening(s, opening_id)
    lines = list(
        s.execute(select(Line.id, Line.paused_at).where(Line.opening_id == opening_id, Line.paused_at.is_not(None))).all()
    )
    if not lines:
        return []
    moves: dict[int, list[tuple[str, str]]] = {}
    for line_id, uci, san in s.execute(
        select(Move.line_id, Move.uci, Move.san).where(Move.line_id.in_([i for i, _ in lines])).order_by(Move.line_id, Move.ply)
    ).all():
        moves.setdefault(line_id, []).append((uci, san))
    groups: dict[datetime, list[int]] = {}
    for line_id, at in lines:
        groups.setdefault(at, []).append(line_id)
    out = []
    for at, ids in groups.items():
        seqs = [moves.get(i, []) for i in ids]
        shared = []
        for step in zip(*seqs):
            if any(m != step[0] for m in step):
                break
            shared.append(step[0])
        board = chess.Board()
        for uci, _ in shared:
            board.push_uci(uci)
        out.append(
            {
                "paused_at": at,
                "line_ids": sorted(ids),
                "lines": len(ids),
                "path": [san for _, san in shared],
                "fen": board.fen(),
            }
        )
    out.sort(key=lambda b: b["paused_at"], reverse=True)
    return out

