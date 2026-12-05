"""Training API: lines to review and recording finished reviews."""

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.schemas import Color, LineMoveOut, Uci
from app.db.session import get_session
from app.repositories import training as repo

router = APIRouter(prefix="/api", tags=["training"])
Db = Annotated[Session, Depends(get_session)]


class TrainingOpeningOut(BaseModel):
    id: int
    name: str
    color: Color


class TrainingLineOut(BaseModel):
    id: int
    next_review_on: date
    streak: int
    bookmarked: bool
    bookmark_note: str | None
    moves: list[LineMoveOut]


class TrainingOut(BaseModel):
    opening: TrainingOpeningOut
    lines: list[TrainingLineOut]


class AttemptIn(BaseModel):
    ply: int = Field(ge=1)
    uci: Uci
    loss: float | None = Field(default=None, ge=0, le=100)  # win% given away (wrong moves the browser checked)


class ReviewIn(BaseModel):
    practice: bool = False
    attempts: list[AttemptIn] = Field(max_length=1000)
    from_ply: int | None = Field(default=None, ge=1)  # part of the line (transposed into, deviation drill)
    to_ply: int | None = Field(default=None, ge=1)
    transposed: bool = False  # left the line by transposing into another (the last attempt)


class AlertOut(BaseModel):
    position_id: int
    uci: str
    san: str
    book_san: str
    count: int


class ReviewOut(BaseModel):
    line_id: int
    correct: bool
    mistakes: int
    practice: bool
    early: bool  # the line wasn't due: a clean run leaves the schedule unchanged
    kind: str
    streak: int  # stage label (from stability)
    next_review_on: date
    recall: float | None  # predicted chance of a perfect run before this review (counted reviews)
    stability: float | None  # days until the predicted chance falls to 90%
    stability_before: float | None = None  # going into this review
    difficulty: float | None = None  # 1-10
    days_since: int | None = None  # days since the previous counted review
    counted: bool = False  # the line's memory was updated
    recall_at_due: float | None = None  # predicted recall on next_review_on
    alerts: list[AlertOut]  # moves you keep playing instead that just reached the threshold


@router.get("/openings/{opening_id}/training", response_model=TrainingOut)
def training_lines(
    opening_id: int,
    s: Db,
    mode: Annotated[Literal["due", "all"], Query()] = "due",
    line_id: int | None = None,
    tag_id: int | None = None,
    line_ids: Annotated[str | None, Query(pattern=r"^\d+(,\d+)*$", description="Comma-separated line ids")] = None,
    rest: bool = False,  # with tag_id: only the branch's lines in none of its sub-branches
):
    ids = [int(x) for x in line_ids.split(",")] if line_ids else None
    return repo.training_lines(s, opening_id, mode, line_id, tag_id, ids, rest)


@router.post("/lines/{line_id}/reviews", response_model=ReviewOut, status_code=201)
def record_review(line_id: int, body: ReviewIn, s: Db):
    return repo.record_review(
        s, line_id, [a.model_dump() for a in body.attempts], body.practice, body.from_ply, body.to_ply, body.transposed
    )


class MemoryReviewOut(BaseModel):
    reviewed_at: datetime
    kind: str  # due / early / relearn / practice / partial / transposed
    correct: bool
    mistakes: int
    rating: int | None  # FSRS rating (1 Again, 3 Good); None when the review didn't count
    recall: float | None  # predicted chance of a perfect run going in
    stability: float | None  # after the review
    difficulty: float | None


class LineMemoryOut(BaseModel):
    line_id: int
    stage: int
    stability: float | None  # days until the predicted chance of a perfect run falls to 90%
    difficulty: float | None  # 1-10
    reviewed_on: date | None  # last counted review
    next_review_on: date
    days_since: int | None
    recall_now: float | None  # predicted chance of a perfect run today
    recall_at_due: float | None  # ... on the due date (the target, unless capped or overdue)
    scheduler: str  # 'ladder' or 'fsrs': what set next_review_on
    retention: float  # target recall
    max_interval: int
    fitted: bool  # FSRS parameters fitted to your history (not the defaults)
    reviews: list[MemoryReviewOut]  # newest first


@router.get("/lines/{line_id}/memory", response_model=LineMemoryOut)
def line_memory(line_id: int, s: Db):
    return repo.line_memory(s, line_id)


class TranspositionOut(BaseModel):
    opening: TrainingOpeningOut
    line: TrainingLineOut
    from_ply: int  # the line's next move (the opponent's) is this ply


@router.get("/openings/{opening_id}/transposition", response_model=TranspositionOut | None)
def transposition(opening_id: int, s: Db, fen: Annotated[str, Query(max_length=100)], exclude_line_id: int | None = None):
    """Another of your lines through this position (opponent to move), or null."""
    return repo.find_transposition(s, opening_id, fen, exclude_line_id)


class MoveRef(BaseModel):
    uci: str
    san: str


class AlternativeOut(BaseModel):
    position_id: int
    uci: str
    san: str
    count: int
    worst_loss: float
    book: list[MoveRef]
    path: list[MoveRef]  # moves from the start to the position


@router.get("/openings/{opening_id}/alternatives", response_model=list[AlternativeOut])
def alternatives(opening_id: int, s: Db):
    """Moves you keep playing instead of your repertoire move (each time within 5% of the best)."""
    return repo.list_alternatives(s, opening_id)


class DismissIn(BaseModel):
    position_id: int
    uci: Uci


@router.post("/openings/{opening_id}/alternatives/dismiss", status_code=204)
def dismiss_alternative(opening_id: int, body: DismissIn, s: Db):
    """Keep mine: hide it until you've played it 3 more times."""
    repo.dismiss_alternative(s, opening_id, body.position_id, body.uci)
    return Response(status_code=204)
