from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Color = Literal["white", "black"]
Uci = Annotated[str, StringConstraints(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")]


class RepertoireIn(BaseModel):
    name: Name


class RepertoireOut(BaseModel):
    id: int
    name: str
    openings: int = 0


class OpeningIn(BaseModel):
    name: Name
    color: Color


class OpeningPatch(BaseModel):
    name: Name | None = None
    color: Color | None = None


class OpeningOut(BaseModel):
    id: int
    repertoire_id: int
    name: str
    color: Color
    created_on: date
    lines: int
    due: int
    next_review_on: date | None
    deviations_due: int = 0  # missed deviations due for review (deviation drill)
    paused: int = 0  # paused lines (not in `lines` or `due`)


class OpeningCopyIn(BaseModel):
    repertoire_id: int
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None  # blank = keep


class OpeningCopyOut(OpeningOut):
    tags: int  # branch tags copied
    comments: int  # position comments copied into the target repertoire


class LineIn(BaseModel):
    moves: list[Uci] = Field(min_length=1, max_length=300, description="UCI moves from the initial position")


class ConflictMoveOut(BaseModel):
    uci: str
    san: str
    lines: int
    line_ids: list[int]
    openings: list["OpeningRef"]


class ConflictOut(BaseModel):
    """A position where it's your move and your live lines give more than one move."""

    position_id: int
    fen: str
    ply: int
    path: list[str]  # SAN from the start
    moves: list[ConflictMoveOut]
    color: str | None = None


class AddLineOut(BaseModel):
    status: Literal["created", "extended", "exists"]
    line_id: int
    moves_added: int
    paused: bool = False  # the line is in a paused branch (adding to it doesn't resume it)
    conflicts: list[ConflictOut] = []  # where this line gives a second move to your live lines


class LineMoveOut(BaseModel):
    ply: int
    uci: str
    san: str


class LineOut(BaseModel):
    id: int
    created_on: date
    next_review_on: date
    paused: bool = False
    moves: list[LineMoveOut]


class LineCountOut(BaseModel):
    lines: int


class LinesThroughOut(BaseModel):
    lines: int
    live: int
    paused: int


class LineIdsIn(BaseModel):
    line_ids: list[int] = Field(min_length=1, max_length=5000)


class ResumeIn(BaseModel):
    swap: bool = False  # pause the live lines that play another move where these clash
    force: bool = False  # resume even if it clashes


class ResumeLinesIn(LineIdsIn, ResumeIn):
    pass


class PauseOut(BaseModel):
    paused: int


class ResumeOut(BaseModel):
    resumed: int
    paused_others: int
    conflicts: list[ConflictOut]


class KeepMoveIn(BaseModel):
    color: Color
    position_id: int
    uci: Uci


class PausedBranchOut(BaseModel):
    paused_at: datetime
    line_ids: list[int]
    lines: int
    path: list[str]
    fen: str


class OpeningRef(BaseModel):
    id: int
    name: str


class MoveRef(BaseModel):
    uci: str
    san: str


class ExplorerMoveOut(BaseModel):
    uci: str
    san: str
    lines: int
    paused: int = 0  # paused lines with this move (a move only in paused lines has lines = 0)
    transposes: bool = False  # reaches a position in the opening's lines by another move order
    opening: OpeningRef | None = None  # leads into a position of this other opening
    reply: MoveRef | None = None  # their move only: your move after it that gets back into the lines / opening
    tag: str | None = None  # branch tag on the position the row leads to (in that row's opening)


class CommentIn(BaseModel):
    fen: str
    comment: str = Field(max_length=10_000)


class CommentOut(BaseModel):
    fen: str
    comment: str
