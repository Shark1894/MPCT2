"""Repertoire API: repertoires, openings, lines, move explorer and position comments.

Positions are passed as FEN (`fen` query parameter or body field); move counters are ignored.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api import schemas as sch
from app.db.session import get_session
from app.repositories import paused as paused_repo
from app.repositories import repertoire as repo

router = APIRouter(prefix="/api", tags=["repertoire"])
Db = Annotated[Session, Depends(get_session)]
Fen = Annotated[str, Query(min_length=1, description="FEN of the position")]


# ---- repertoires ----------------------------------------------------------


@router.get("/repertoires", response_model=list[sch.RepertoireOut])
def list_repertoires(s: Db):
    return repo.list_repertoires(s)


@router.post("/repertoires", response_model=sch.RepertoireOut, status_code=201)
def create_repertoire(body: sch.RepertoireIn, s: Db):
    rep = repo.create_repertoire(s, body.name)
    return {"id": rep.id, "name": rep.name, "openings": 0}


@router.patch("/repertoires/{repertoire_id}", response_model=sch.RepertoireOut)
def rename_repertoire(repertoire_id: int, body: sch.RepertoireIn, s: Db):
    rep = repo.rename_repertoire(s, repertoire_id, body.name)
    return {"id": rep.id, "name": rep.name, "openings": len(rep.openings)}


@router.delete("/repertoires/{repertoire_id}", status_code=204)
def delete_repertoire(repertoire_id: int, s: Db):
    repo.delete_repertoire(s, repertoire_id)
    return Response(status_code=204)


# ---- openings ---------------------------------------------------------------


@router.get("/repertoires/{repertoire_id}/openings", response_model=list[sch.OpeningOut])
def list_openings(repertoire_id: int, s: Db):
    return repo.list_openings(s, repertoire_id)


@router.post("/repertoires/{repertoire_id}/openings", response_model=sch.OpeningOut, status_code=201)
def create_opening(repertoire_id: int, body: sch.OpeningIn, s: Db):
    return repo.create_opening(s, repertoire_id, body.name, body.color)


@router.get("/openings/{opening_id}", response_model=sch.OpeningOut)
def get_opening(opening_id: int, s: Db):
    return repo.opening_summary(s, opening_id)


@router.patch("/openings/{opening_id}", response_model=sch.OpeningOut)
def update_opening(opening_id: int, body: sch.OpeningPatch, s: Db):
    return repo.update_opening(s, opening_id, body.name, body.color)


@router.delete("/openings/{opening_id}", status_code=204)
def delete_opening(opening_id: int, s: Db):
    repo.delete_opening(s, opening_id)
    return Response(status_code=204)


@router.post("/openings/{opening_id}/copy", response_model=sch.OpeningCopyOut, status_code=201)
def copy_opening(opening_id: int, body: sch.OpeningCopyIn, s: Db):
    """Copy an opening (lines, schedule, history, tags, comments) into a repertoire as a new opening."""
    return repo.copy_opening(s, opening_id, body.repertoire_id, body.name)


# ---- lines ------------------------------------------------------------------


@router.get("/openings/{opening_id}/lines", response_model=list[sch.LineOut])
def list_lines(opening_id: int, s: Db):
    return repo.list_lines(s, opening_id)


@router.post("/openings/{opening_id}/lines", response_model=sch.AddLineOut)
def add_line(opening_id: int, body: sch.LineIn, s: Db, response: Response):
    result = repo.add_line(s, opening_id, body.moves)
    response.status_code = 201 if result.status == "created" else 200
    return result.__dict__


@router.get("/openings/{opening_id}/lines/through", response_model=sch.LinesThroughOut)
def count_lines_through(opening_id: int, fen: Fen, s: Db):
    """How many lines pass through this position (for the delete / pause prompts): all, live, paused."""
    paused = len(repo.lines_through(s, opening_id, fen, paused=True))
    total = len(repo.lines_through(s, opening_id, fen))
    return {"lines": total, "live": total - paused, "paused": paused}


@router.post("/openings/{opening_id}/lines/through/pause", response_model=sch.PauseOut)
def pause_lines_through(opening_id: int, fen: Fen, s: Db):
    """Pause every live line of the opening through this position (one branch)."""
    return {"paused": paused_repo.pause_lines(s, repo.lines_through(s, opening_id, fen, paused=False))}


@router.post("/openings/{opening_id}/lines/through/resume", response_model=sch.ResumeOut)
def resume_lines_through(opening_id: int, fen: Fen, body: sch.ResumeIn, s: Db):
    """Resume the paused lines through this position. Clashes with live lines stop it unless
    swap (pause the clashing lines instead) or force; see the response's conflicts."""
    ids = repo.lines_through(s, opening_id, fen, paused=True)
    return paused_repo.resume_lines(s, ids, swap=body.swap, force=body.force)


@router.post("/lines/pause", response_model=sch.PauseOut)
def pause_lines(body: sch.LineIdsIn, s: Db):
    return {"paused": paused_repo.pause_lines(s, body.line_ids)}


@router.post("/lines/resume", response_model=sch.ResumeOut)
def resume_lines(body: sch.ResumeLinesIn, s: Db):
    return paused_repo.resume_lines(s, body.line_ids, swap=body.swap, force=body.force)


@router.get("/openings/{opening_id}/paused", response_model=list[sch.PausedBranchOut])
def paused_branches(opening_id: int, s: Db):
    return paused_repo.paused_branches(s, opening_id)


@router.get("/repertoires/{repertoire_id}/conflicts", response_model=list[sch.ConflictOut])
def repertoire_conflicts(repertoire_id: int, s: Db):
    """Positions where it's your move and your live lines give more than one move."""
    return paused_repo.repertoire_conflicts(s, repertoire_id)


@router.post("/repertoires/{repertoire_id}/conflicts/keep", response_model=sch.PauseOut)
def keep_move(repertoire_id: int, body: sch.KeepMoveIn, s: Db):
    """Keep this move in the position: pause the live lines that play another."""
    return {"paused": paused_repo.keep_move(s, repertoire_id, body.color, body.position_id, body.uci)}


@router.delete("/openings/{opening_id}/lines/through", response_model=sch.LineCountOut)
def delete_lines_through(opening_id: int, fen: Fen, s: Db):
    return {"lines": repo.delete_lines_through(s, opening_id, fen)}


@router.delete("/lines/{line_id}", status_code=204)
def delete_line(line_id: int, s: Db):
    repo.delete_line(s, line_id)
    return Response(status_code=204)


# ---- explorer + comments ----------------------------------------------------


@router.get("/openings/{opening_id}/explorer", response_model=list[sch.ExplorerMoveOut])
def explorer(opening_id: int, fen: Fen, s: Db):
    return repo.explorer(s, opening_id, fen)


@router.get("/repertoires/{repertoire_id}/comment", response_model=sch.CommentOut)
def get_comment(repertoire_id: int, fen: Fen, s: Db):
    return {"fen": fen, "comment": repo.get_comment(s, repertoire_id, fen)}


@router.put("/repertoires/{repertoire_id}/comment", response_model=sch.CommentOut)
def set_comment(repertoire_id: int, body: sch.CommentIn, s: Db):
    return {"fen": body.fen, "comment": repo.set_comment(s, repertoire_id, body.fen, body.comment)}
