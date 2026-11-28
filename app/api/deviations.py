"""Deviation drill API: a session's games and repertoire, deviations faced, their reviews."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.schemas import Color, LineMoveOut, Uci
from app.api.training import TrainingOpeningOut
from app.db.session import get_session
from app.repositories import deviations as repo

router = APIRouter(prefix="/api", tags=["deviations"])
Db = Annotated[Session, Depends(get_session)]


class DeviationOut(BaseModel):
    id: int
    opening_id: int
    line_id: int | None
    fen: str
    moves: list[str]
    sans: list[str]
    book_uci: str
    book_san: str
    usual_uci: str | None
    usual_san: str | None
    best_uci: str
    best_san: str
    reply_uci: str
    reply_san: str
    reply_loss: float
    verdict: str
    streak: int
    next_review_on: date | None  # null: not scheduled (spotted/lucky, removed or added)
    due: bool
    reviews: int
    correct: int
    times_faced: int
    added_line_id: int | None
    last_faced_at: datetime


class GameLineOut(BaseModel):
    id: int
    streak: int
    moves: list[LineMoveOut]


class ExplorerMoveOut(BaseModel):
    uci: str
    san: str
    games: int
    share: float


class DrillSessionOut(BaseModel):
    opening: TrainingOpeningOut
    total_lines: int
    due: list[DeviationOut]
    games: list[GameLineOut]
    mine: dict[str, list[str]]  # EPD -> your moves there (whole repertoire, this colour)
    theirs: dict[str, list[str]]  # EPD -> their moves you've prepared for
    explorer: dict[str, list[ExplorerMoveOut]]  # EPD -> popular moves (explorer cache)


@router.get("/openings/{opening_id}/deviation-drill", response_model=DrillSessionOut)
def drill_session(opening_id: int, s: Db, tag_id: int | None = None, count: Annotated[int, Query(ge=1, le=50)] = 10):
    return repo.drill_session(s, opening_id, tag_id, count)


class DeviationIn(BaseModel):
    opening_id: int
    line_id: int | None = None
    moves: list[Uci] = Field(min_length=2, max_length=200)  # from the start, the deviation last
    book_uci: Uci
    usual_uci: Uci | None = None
    best_uci: Uci
    reply_uci: Uci
    reply_loss: float = Field(ge=0, le=100)


@router.post("/deviations", response_model=DeviationOut, status_code=201)
def record_deviation(body: DeviationIn, s: Db):
    return repo.record_deviation(
        s, body.opening_id, body.line_id, body.moves, body.book_uci, body.usual_uci, body.best_uci, body.reply_uci, body.reply_loss
    )


class ItemReviewIn(BaseModel):
    reply_uci: Uci
    reply_loss: float = Field(ge=0, le=100)
    best_uci: Uci | None = None


@router.post("/deviations/{item_id}/reviews", response_model=DeviationOut)
def review_item(item_id: int, body: ItemReviewIn, s: Db):
    return repo.review_item(s, item_id, body.reply_uci, body.reply_loss, body.best_uci)


class DeviationListOut(BaseModel):
    items: list[DeviationOut]
    due: int


@router.get("/openings/{opening_id}/deviations", response_model=DeviationListOut)
def list_items(opening_id: int, s: Db):
    return repo.list_items(s, opening_id)


@router.delete("/deviations/{item_id}", status_code=204)
def dismiss(item_id: int, s: Db):
    repo.dismiss(s, item_id)
    return Response(status_code=204)


class AddIn(BaseModel):
    uci: Uci


class AddedOut(DeviationOut):
    status: str  # created | extended | exists


@router.post("/deviations/{item_id}/add", response_model=AddedOut)
def add_to_repertoire(item_id: int, body: AddIn, s: Db):
    return repo.add_to_repertoire(s, item_id, body.uci)
