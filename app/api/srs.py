"""Spaced-repetition settings: scheduler (ladder or FSRS), target recall, maximum wait, fitting FSRS."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.repositories import srs_settings as repo

router = APIRouter(prefix="/api/srs", tags=["srs"])
Db = Annotated[Session, Depends(get_session)]


class SrsOut(BaseModel):
    scheduler: Literal["ladder", "fsrs"]  # what sets lines' next reviews
    retention: float  # target chance of playing a line perfectly when it comes up
    max_interval: int  # longest wait, in days
    fitted: bool  # FSRS's parameters fitted to your history (else its defaults)
    fitted_at: str | None
    fitted_reviews: int | None
    reviews: int  # reviews that count for the schedule


class SrsIn(BaseModel):
    scheduler: Literal["ladder", "fsrs"] | None = None
    retention: float | None = Field(default=None, ge=0.7, le=0.99)
    max_interval: int | None = Field(default=None, ge=7, le=3650)


@router.get("", response_model=SrsOut)
def get_settings(s: Db):
    return repo.info(s)


@router.patch("", response_model=SrsOut)
def update_settings(body: SrsIn, s: Db):
    """Change the scheduler, target or maximum wait. With FSRS every line's next review is worked
    out again; switching to the ladder keeps the dates."""
    repo.update(s, body.retention, body.max_interval, body.scheduler)
    repo.rebuild(s)
    return repo.info(s)


@router.post("/refit", response_model=SrsOut)
def refit(s: Db):
    """Fit FSRS to your review history and recompute every line's next review."""
    return repo.refit(s)


@router.post("/reset", response_model=SrsOut)
def reset(s: Db):
    """Back to FSRS's default parameters."""
    return repo.reset(s)
