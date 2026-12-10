"""Database schema. Mirrors the legacy SQLite layout (openings -> lines -> moves, moves
linking a before-position to an after-position) with a repertoires table instead of
one .db file per repertoire, enforced foreign keys and cascading deletes.

Review history: line_reviews (one row per finished training attempt at a line) and
move_attempts (every move tried during it, including the wrong move actually played).
"""

from datetime import date, datetime

from sqlalchemy import (
    SmallInteger,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Repertoire(Base):
    __tablename__ = "repertoires"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    openings: Mapped[list["Opening"]] = relationship(back_populates="repertoire", passive_deletes=True)


class Opening(Base):
    __tablename__ = "openings"
    __table_args__ = (
        UniqueConstraint("repertoire_id", "name", name="uq_openings_repertoire_name"),
        CheckConstraint("color IN ('white', 'black')", name="color"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    repertoire_id: Mapped[int] = mapped_column(ForeignKey("repertoires.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    color: Mapped[str] = mapped_column(String(5))
    created_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())

    repertoire: Mapped[Repertoire] = relationship(back_populates="openings")
    lines: Mapped[list["Line"]] = relationship(back_populates="opening", passive_deletes=True)


class Line(Base):
    __tablename__ = "lines"
    __table_args__ = (Index("ix_lines_opening_review", "opening_id", "next_review_on"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    opening_id: Mapped[int] = mapped_column(ForeignKey("openings.id", ondelete="CASCADE"))
    created_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    next_review_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    # Stage 0-6: sets the wait on the fixed ladder (app/core/scheduling.py); with the FSRS
    # scheduler it's the label of the stability.
    stage: Mapped[int] = mapped_column(SmallInteger, server_default="0", default=0)
    # FSRS memory (app/core/srs.py): null until the line's first counted review. Kept up to date
    # whichever scheduler sets the dates, so its predictions are always there.
    srs_stability: Mapped[float | None]
    srs_difficulty: Mapped[float | None]
    srs_reviewed_on: Mapped[date | None] = mapped_column(Date)
    # Bookmark: set when starred; the optional note belongs to the bookmark.
    bookmarked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bookmark_note: Mapped[str | None] = mapped_column(Text)
    # Paused: kept (moves, stage, history) but out of training, due counts and the repertoire
    # checks until resumed. Lines paused together share the time (one branch).
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    opening: Mapped[Opening] = relationship(back_populates="lines")
    moves: Mapped[list["Move"]] = relationship(
        back_populates="line", order_by="Move.ply", passive_deletes=True
    )


class Position(Base):
    """A position shared by all repertoires, identified by app.core.positions.position_key."""

    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(Text, unique=True)


class Move(Base):
    __tablename__ = "moves"
    __table_args__ = (
        UniqueConstraint("line_id", "ply", name="uq_moves_line_ply"),
        CheckConstraint("ply >= 1", name="ply_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id", ondelete="CASCADE"))
    ply: Mapped[int]
    uci: Mapped[str] = mapped_column(String(5))
    san: Mapped[str] = mapped_column(String(10))
    position_before_id: Mapped[int] = mapped_column(ForeignKey("positions.id"), index=True)
    position_after_id: Mapped[int] = mapped_column(ForeignKey("positions.id"), index=True)

    line: Mapped[Line] = relationship(back_populates="moves")


class PositionComment(Base):
    """A note on a position, kept per repertoire."""

    __tablename__ = "position_comments"

    repertoire_id: Mapped[int] = mapped_column(ForeignKey("repertoires.id", ondelete="CASCADE"), primary_key=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"), primary_key=True)
    comment: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class LineReview(Base):
    """One finished training attempt at a line.

    `streak` is the line's stage after this review (app/core/scheduling.py), and
    `stage_before` its stage going in. `kind` says what sort of review it was:
    'due' (scheduled), 'early' (not due yet: a clean one leaves the stage and schedule
    alone), 'relearn' (the last real review was a mistake), 'practice' (a retry after a
    clean run: recorded, no schedule change), 'partial' (part of the line, reached by a
    transposition or in the deviation drill: mistakes count, clean runs change nothing) or
    'transposed' (left the line by transposing into another: neutral, stored as practice).
    Recall by stage on the Stats tab uses the 'due' ones.
    """

    __tablename__ = "line_reviews"
    __table_args__ = (
        Index("ix_line_reviews_line_time", "line_id", "reviewed_at"),
        CheckConstraint("kind IN ('due', 'early', 'relearn', 'practice', 'partial', 'transposed')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("lines.id", ondelete="CASCADE"))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    correct: Mapped[bool] = mapped_column(Boolean)
    practice: Mapped[bool] = mapped_column(Boolean, server_default="false")
    mistakes: Mapped[int] = mapped_column(server_default="0")
    streak: Mapped[int] = mapped_column(server_default="0")
    stage_before: Mapped[int] = mapped_column(server_default="0")
    kind: Mapped[str] = mapped_column(String(10), server_default="due")
    # FSRS, for reviews that counted: the rating, the predicted chance of a perfect run
    # beforehand (null for a line's first), and the memory after
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    recall: Mapped[float | None]
    stability: Mapped[float | None]
    difficulty: Mapped[float | None]

    attempts: Mapped[list["MoveAttempt"]] = relationship(
        back_populates="review", order_by="MoveAttempt.id", passive_deletes=True
    )


class MoveAttempt(Base):
    """A move tried during a review: the expected move (move_id) and what was played."""

    __tablename__ = "move_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    line_review_id: Mapped[int] = mapped_column(ForeignKey("line_reviews.id", ondelete="CASCADE"), index=True)
    move_id: Mapped[int] = mapped_column(ForeignKey("moves.id", ondelete="CASCADE"), index=True)
    played_uci: Mapped[str] = mapped_column(String(5))
    correct: Mapped[bool] = mapped_column(Boolean)
    # win% the move gave away against the engine's best (wrong moves the browser checked)
    loss: Mapped[float | None]

    review: Mapped[LineReview] = relationship(back_populates="attempts")


class DrillAttempt(Base):
    """One position answered in the position drill (practice: never touches the schedule).

    `correct` = right on the first try; `wrong` = the wrong moves tried, in order. These
    feed the dashboard's problem positions alongside training mistakes.
    """

    __tablename__ = "drill_attempts"
    __table_args__ = (Index("ix_drill_attempts_opening_position", "opening_id", "position_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    opening_id: Mapped[int] = mapped_column(ForeignKey("openings.id", ondelete="CASCADE"))
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"))
    expected_uci: Mapped[str] = mapped_column(String(5))
    correct: Mapped[bool] = mapped_column(Boolean)
    wrong: Mapped[list[str]] = mapped_column(ARRAY(String(5)), server_default="{}")
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExplorerCache(Base):
    """A position's statistics from the Lichess opening explorer (masters games), cached so
    each position is asked about once. `data` keeps the totals and the moves list as Lichess
    sends them: {white, draws, black, moves: [{uci, san, white, draws, black, averageRating}]}."""

    __tablename__ = "explorer_cache"

    key: Mapped[str] = mapped_column(Text, primary_key=True)  # EPD, like positions.key
    source: Mapped[str] = mapped_column(String(10), primary_key=True)  # "masters"
    data: Mapped[dict] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MastersGame(Base):
    """A game from the Lichess masters database, fetched when it's opened from the board's
    Masters panel (kept so it opens again without asking Lichess). `pgn` is the text Lichess
    sent; `moves` the main line in UCI. Dates there are often just a year (played_on is then
    None and year/month say what is known)."""

    __tablename__ = "masters_games"

    id: Mapped[str] = mapped_column(String(12), primary_key=True)  # Lichess masters game id
    white: Mapped[str] = mapped_column(String(100), server_default="")
    black: Mapped[str] = mapped_column(String(100), server_default="")
    white_elo: Mapped[int | None]
    black_elo: Mapped[int | None]
    event: Mapped[str] = mapped_column(String(200), server_default="")
    site: Mapped[str] = mapped_column(String(200), server_default="")
    round: Mapped[str] = mapped_column(String(20), server_default="")
    year: Mapped[int | None]
    month: Mapped[int | None]
    played_on: Mapped[date | None] = mapped_column(Date)
    result: Mapped[str] = mapped_column(String(7))
    moves: Mapped[str] = mapped_column(Text)
    pgn: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OpeningTag(Base):
    """A named branch of an opening: every line in the opening that passes through
    the tagged position carries the tag (including lines added later)."""

    __tablename__ = "opening_tags"
    __table_args__ = (
        UniqueConstraint("opening_id", "name", name="uq_opening_tags_name"),
        UniqueConstraint("opening_id", "position_id", name="uq_opening_tags_position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    opening_id: Mapped[int] = mapped_column(ForeignKey("openings.id", ondelete="CASCADE"), index=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id"))
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Game(Base):
    """A played game (over the board or online), shared across repertoires."""

    __tablename__ = "games"
    __table_args__ = (
        CheckConstraint("result IN ('1-0', '0-1', '1/2-1/2', '*')", name="result"),
        CheckConstraint("category IN ('otb', 'online', 'practice', 'other')", name="category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    white: Mapped[str] = mapped_column(String(100), server_default="")
    black: Mapped[str] = mapped_column(String(100), server_default="")
    white_team: Mapped[str] = mapped_column(String(100), server_default="")
    black_team: Mapped[str] = mapped_column(String(100), server_default="")
    competition: Mapped[str] = mapped_column(String(150), server_default="")
    played_on: Mapped[date | None] = mapped_column(Date, index=True)
    result: Mapped[str] = mapped_column(String(7), server_default="*")
    start_fen: Mapped[str | None] = mapped_column(Text)  # null = the normal starting position
    # The Games tab's groups: your over-the-board games, online games, practice vs the engine,
    # and other people's games (saved masters / tournament games, anything else).
    category: Mapped[str] = mapped_column(String(10), server_default="otb", index=True)
    # The game's id on lichess.org when it was imported from there (one copy per Lichess game).
    lichess_id: Mapped[str | None] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    moves: Mapped[list["GameMove"]] = relationship(
        back_populates="game", order_by="GameMove.ply", passive_deletes=True
    )


class GameMove(Base):
    __tablename__ = "game_moves"
    __table_args__ = (UniqueConstraint("game_id", "ply", name="uq_game_moves_game_ply"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    ply: Mapped[int]
    uci: Mapped[str] = mapped_column(String(5))
    san: Mapped[str] = mapped_column(String(10))

    game: Mapped[Game] = relationship(back_populates="moves")


class PositionEval(Base):
    """Saved engine analysis of a position (any position, not only repertoire ones).

    Keyed like positions.key (python-chess EPD), so transpositions share it. `lines` are
    the engine's best moves, best first: [{"uci", "score": {"cp"|"mate"}, "pv": [uci...]}],
    scores from White's point of view. `movetime_ms` is the thinking time it got; a
    review asking for more time re-analyses, less time reuses it.
    """

    __tablename__ = "position_evals"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    movetime_ms: Mapped[int]
    depth: Mapped[int]
    lines: Mapped[list] = mapped_column(JSONB)
    engine: Mapped[str] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PracticalEval(Base):
    """Engine analysis for the Practical tab (several best moves per position), kept apart from
    position_evals (the reviews' two-line evals). Keyed like positions.key. `lines`: best first,
    [{"uci", "score": {"cp"|"mate"}, "pv": [uci...]}], scores from White's point of view. A saved
    eval serves any request for at most as many lines and as much thinking time."""

    __tablename__ = "practical_evals"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    multipv: Mapped[int]
    movetime_ms: Mapped[int]
    depth: Mapped[int]  # the depth the search reached
    # the depth it was asked for: a search the time limit stopped short of it still serves it
    # (searching again would stop at the same limit)
    asked_depth: Mapped[int] = mapped_column(server_default="0")
    lines: Mapped[list] = mapped_column(JSONB)
    engine: Mapped[str] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PracticalSeen(Base):
    """A move you've looked at in the Practical tab (opened on the board), so you can tell which
    suggestions you've already been through. `key` is the position (like positions.key), `uci`
    the move played there."""

    __tablename__ = "practical_seen"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    uci: Mapped[str] = mapped_column(String(5), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WildWatch(Base):
    """A branch tag you want to see in tournament games ("in the wild"); its name is the tag's.
    opening_id and position_id copy the tag's; `hash` is the position's Polyglot hash
    (app.core.wild.key_hash), as stored per game. Removing the tag removes the watch."""

    __tablename__ = "wild_watches"
    __table_args__ = (UniqueConstraint("opening_id", "position_id", name="uq_wild_watches_position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("opening_tags.id", ondelete="CASCADE"), unique=True)
    opening_id: Mapped[int] = mapped_column(ForeignKey("openings.id", ondelete="CASCADE"), index=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id"))
    hash: Mapped[int] = mapped_column(BigInteger, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WildGame(Base):
    """A tournament game fetched from Lichess broadcasts or The Week in Chess.

    `moves` is the whole game in UCI (space-separated); `hashes` holds the Polyglot hash of
    the position after each of the first moves (hashes[1] = after White's first move), so
    `hashes @> ARRAY[h]` finds games reaching a position and array_position gives the ply.
    """

    __tablename__ = "wild_games"
    __table_args__ = (Index("ix_wild_games_hashes", "hashes", postgresql_using="gin"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    game_key: Mapped[str] = mapped_column(String(40), unique=True)
    source: Mapped[str] = mapped_column(String(10))  # "lichess" | "twic"
    source_ref: Mapped[str] = mapped_column(String(60))  # e.g. "twic1669", "lichess:abcd1234"
    white: Mapped[str] = mapped_column(String(100), server_default="")
    black: Mapped[str] = mapped_column(String(100), server_default="")
    white_elo: Mapped[int | None]
    black_elo: Mapped[int | None]
    event: Mapped[str] = mapped_column(String(200), server_default="")
    site: Mapped[str] = mapped_column(String(200), server_default="")
    round: Mapped[str] = mapped_column(String(20), server_default="")
    played_on: Mapped[date | None] = mapped_column(Date, index=True)
    result: Mapped[str] = mapped_column(String(7))
    plies: Mapped[int]
    moves: Mapped[str] = mapped_column(Text)
    hashes: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # first opened on the board


class WildSource(Base):
    """One fetched download: a TWIC issue ("twic:1669") or a Lichess broadcast ("lichess:<tour id>")."""

    __tablename__ = "wild_sources"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    finished: Mapped[bool] = mapped_column(Boolean, server_default="false")  # no need to fetch again
    games: Mapped[int] = mapped_column(server_default="0")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())



class Puzzle(Base):
    """A puzzle from the Lichess puzzle database (CC0). `fen` is the position before the
    opponent's move; `moves` (UCI) starts with that move, then the solution. `rnd` is a
    random key for picking puzzles at random quickly. Replaced wholesale on re-import, so
    nothing refers to it by foreign key."""

    __tablename__ = "puzzles"
    __table_args__ = (
        Index("ix_puzzles_rnd", "rnd"),
        Index("ix_puzzles_themes", "themes", postgresql_using="gin"),
        Index("ix_puzzles_opening_tags", "opening_tags", postgresql_using="gin"),
    )

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    fen: Mapped[str] = mapped_column(Text)
    moves: Mapped[str] = mapped_column(Text)
    rating: Mapped[int]
    rating_deviation: Mapped[int]
    popularity: Mapped[int]
    nb_plays: Mapped[int]
    themes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    game_url: Mapped[str] = mapped_column(Text, server_default="")
    opening_tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    rnd: Mapped[int]


class PuzzleAttempt(Base):
    """One go at a puzzle. Only the first go at a puzzle is rated (rated=true)."""

    __tablename__ = "puzzle_attempts"
    __table_args__ = (Index("ix_puzzle_attempts_puzzle", "puzzle_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    puzzle_id: Mapped[str] = mapped_column(String(10))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    solved: Mapped[bool] = mapped_column(Boolean)
    rated: Mapped[bool] = mapped_column(Boolean)
    puzzle_rating: Mapped[int]
    rating_before: Mapped[float]
    rating_after: Mapped[float]
    rd_after: Mapped[float]
    seconds: Mapped[int | None]
    themes: Mapped[list[str]] = mapped_column(ARRAY(Text))  # copied, so stats survive a re-import


class PuzzleRating(Base):
    """Your current puzzle rating (one row)."""

    __tablename__ = "puzzle_rating"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    rating: Mapped[float]
    rd: Mapped[float]
    volatility: Mapped[float]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PuzzleImport(Base):
    """A finished import of the Lichess puzzle database."""

    __tablename__ = "puzzle_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    puzzles: Mapped[int]
    source: Mapped[str] = mapped_column(Text)


class AppSetting(Base):
    """Small app-wide settings (key -> JSON), e.g. your names in games."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict | list | str | None] = mapped_column(JSONB)


class GameReview(Base):
    """A finished engine review of one of your games (every position analysed). It counts only
    while `moves_hash` matches the game's moves; editing the moves makes the game unreviewed."""

    __tablename__ = "game_reviews"

    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    moves_hash: Mapped[str] = mapped_column(String(40))
    movetime_ms: Mapped[int]
    white_accuracy: Mapped[float | None]
    black_accuracy: Mapped[float | None]
    counts: Mapped[dict] = mapped_column(JSONB)  # {"w": {"inaccuracy", "mistake", "blunder"}, "b": {...}}
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GamePuzzle(Base):
    """A mistake of yours in one of your games, as a puzzle: from `fen` (before your move) find
    `best_uci`. The puzzle is shown like a Lichess one: from `setup_fen` the opponent's last
    move `setup_uci` is played first. Practised with spaced repetition, like repertoire lines."""

    __tablename__ = "game_puzzles"
    __table_args__ = (
        UniqueConstraint("game_id", "ply", name="uq_game_puzzles_game_ply"),
        Index("ix_game_puzzles_due", "next_review_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), index=True)
    ply: Mapped[int]  # your move in the game (1 = White's first)
    color: Mapped[str] = mapped_column(String(5))
    fen: Mapped[str] = mapped_column(Text)
    setup_fen: Mapped[str] = mapped_column(Text)
    setup_uci: Mapped[str] = mapped_column(String(5))
    played_uci: Mapped[str] = mapped_column(String(5))
    played_san: Mapped[str] = mapped_column(String(10))
    best_uci: Mapped[str] = mapped_column(String(5))
    best_san: Mapped[str] = mapped_column(String(10))
    best_pv: Mapped[str] = mapped_column(Text, server_default="")  # UCI, the engine's line
    before: Mapped[float]  # your winning chances with the best move (0-100)
    after: Mapped[float]  # after the move you played
    label: Mapped[str] = mapped_column(String(10))  # mistake | blunder
    dismissed: Mapped[bool] = mapped_column(server_default="false")  # removed by you: not shown again
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    streak: Mapped[int] = mapped_column(server_default="0")
    next_review_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())
    reviews: Mapped[int] = mapped_column(server_default="0")
    correct: Mapped[int] = mapped_column(server_default="0")
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    relearning: Mapped[bool] = mapped_column(server_default="false")  # last review was a miss


# ---- the Training tab: courses worked through move by move (tactics, strategy, endgames) ----


class Course(Base):
    """A course in the Training tab (e.g. a Chessable tactics or strategy course): chapters of
    exercises, worked through in order. `chessable_id` (the course's bid) makes a re-import update
    the same course."""

    __tablename__ = "courses"
    __table_args__ = (CheckConstraint("kind IN ('tactics', 'strategy', 'endgames', 'woodpecker', 'other')", name="kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(10), server_default="other")
    chessable_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chapters: Mapped[list["CourseChapter"]] = relationship(
        back_populates="course", cascade="all, delete-orphan", passive_deletes=True, order_by="CourseChapter.position"
    )


class CourseChapter(Base):
    __tablename__ = "course_chapters"
    __table_args__ = (UniqueConstraint("course_id", "chessable_id", name="uq_course_chapters_course_chessable"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    chessable_id: Mapped[int | None] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(server_default="0")  # order in the course

    course: Mapped[Course] = relationship(back_populates="chapters")
    exercises: Mapped[list["CourseExercise"]] = relationship(
        back_populates="chapter", cascade="all, delete-orphan", passive_deletes=True, order_by="CourseExercise.position"
    )


class CourseExercise(Base):
    """One exercise: from `start_fen`, the moves in `ucis` (space-separated); you play `color`'s
    moves, the other side's are played for you. `comments` holds the author's notes by ply
    (0 = the start position, n = after move n). kind 'info' is a page to read (no test),
    'reference' is stepped through rather than tested. Progress: status new / solved / missed."""

    __tablename__ = "course_exercises"
    __table_args__ = (
        UniqueConstraint("chapter_id", "chessable_id", name="uq_course_exercises_chapter_chessable"),
        CheckConstraint("status IN ('new', 'solved', 'missed')", name="status"),
        CheckConstraint("kind IN ('line', 'info', 'reference')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("course_chapters.id", ondelete="CASCADE"), index=True)
    chessable_id: Mapped[int | None] = mapped_column(BigInteger)
    position: Mapped[int] = mapped_column(server_default="0")  # order in the chapter
    title: Mapped[str] = mapped_column(String(200), server_default="")
    kind: Mapped[str] = mapped_column(String(10), server_default="line")
    color: Mapped[str] = mapped_column(String(5))
    start_fen: Mapped[str] = mapped_column(Text)
    ucis: Mapped[str] = mapped_column(Text, server_default="")
    sans: Mapped[str] = mapped_column(Text, server_default="")
    comments: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(String(6), server_default="new")
    attempts: Mapped[int] = mapped_column(server_default="0")
    solved_count: Mapped[int] = mapped_column(server_default="0")
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    chapter: Mapped[CourseChapter] = relationship(back_populates="exercises")


class WoodpeckerCycle(Base):
    """One pass through a Woodpecker course's puzzles (the Woodpecker Method: solve the whole set,
    then again faster, each cycle aiming at half the days of the one before). `chapter_ids` limits
    the cycle to some chapters (None = all). Finished when every puzzle in scope has an attempt
    (or ended early by starting a new set). Cycles come in sets: a fresh run of halving cycles (e.g.
    the easy chapters first, then everything), numbered from 1 within each set."""

    __tablename__ = "woodpecker_cycles"
    __table_args__ = (UniqueConstraint("course_id", "set_number", "number", name="uq_woodpecker_cycles_course_set_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    set_number: Mapped[int] = mapped_column(server_default="1")
    number: Mapped[int]
    chapter_ids: Mapped[list[int] | None] = mapped_column(ARRAY(BigInteger))
    target_days: Mapped[int | None]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WoodpeckerAttempt(Base):
    """The first go at a puzzle in a cycle (later goes in the same cycle are practice, not stored):
    right or not, and the seconds it took (from your first move being due to the end)."""

    __tablename__ = "woodpecker_attempts"
    __table_args__ = (UniqueConstraint("cycle_id", "exercise_id", name="uq_woodpecker_attempts_cycle_exercise"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("woodpecker_cycles.id", ondelete="CASCADE"), index=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("course_exercises.id", ondelete="CASCADE"), index=True)
    solved: Mapped[bool]
    seconds: Mapped[float]
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EndgameAttempt(Base):
    """One go at an endgame drill (Training tab) from `start_fen`, played against perfect defence.
    result: mate / promoted (success); fifty / stalemate / material / repetition / thrown /
    gave-up (not). moves = your moves; optimal = your moves with perfect play (from the tablebase's
    depth to mate, when known)."""

    __tablename__ = "endgame_attempts"
    __table_args__ = (Index("ix_endgame_attempts_drill_finished", "drill", "finished_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    drill: Mapped[str] = mapped_column(String(10))
    start_fen: Mapped[str] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(5))
    success: Mapped[bool]
    result: Mapped[str] = mapped_column(String(12))
    moves: Mapped[int]
    optimal: Mapped[int | None]
    hints: Mapped[int] = mapped_column(server_default="0")
    seconds: Mapped[float]
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EndgameStudy(Base):
    """A composed endgame study (Training tab › Endgame studies), imported from a PGN file. From
    `start_fen` you play `color` (the side to move); `ucis` is the solution, the other side's moves
    played for you. `key` (start position + moves) makes importing the same study again update it.
    `material_group`: pawn / minor / rook / rook_minor / queen / many. `stipulation`: win / draw / ''.
    Progress: new / solved / missed. Favourites, like bookmarked lines: `favourited_at` + a note."""

    __tablename__ = "endgame_studies"
    __table_args__ = (
        CheckConstraint("status IN ('new', 'solved', 'missed')", name="status"),
        Index("ix_endgame_studies_group", "material_group", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[int] = mapped_column(BigInteger, unique=True)
    collection: Mapped[str] = mapped_column(String(100), index=True)  # the file it came from (as named on import)
    position: Mapped[int] = mapped_column(server_default="0")  # order in its collection
    title: Mapped[str] = mapped_column(String(200), server_default="")
    composer: Mapped[str] = mapped_column(String(200), server_default="")
    year: Mapped[int | None]
    source: Mapped[str] = mapped_column(String(200), server_default="")
    stipulation: Mapped[str] = mapped_column(String(5), server_default="")
    material: Mapped[str] = mapped_column(String(60), server_default="")  # "R+P v B"
    material_group: Mapped[str] = mapped_column(String(10))
    pieces: Mapped[int] = mapped_column(server_default="0")  # on the board at the start, kings included
    color: Mapped[str] = mapped_column(String(5))
    start_fen: Mapped[str] = mapped_column(Text)
    ucis: Mapped[str] = mapped_column(Text, server_default="")
    sans: Mapped[str] = mapped_column(Text, server_default="")
    comments: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(String(6), server_default="new")
    attempts: Mapped[int] = mapped_column(server_default="0")
    solved_count: Mapped[int] = mapped_column(server_default="0")
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    favourited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    favourite_note: Mapped[str] = mapped_column(Text, server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ActivitySession(Base):
    """Time spent in one part of the app (Stats tab). The browser counts active seconds (visible
    and touched within the last 2 minutes) per stretch of one activity, and sends them under a
    key of its own making, so repeated reports of the same stretch update one row.
    category: openings / tactics / endgames / strategy / games / analysis; activity: the part of
    the app (opening-training, puzzles-rated, woodpecker, endgame-drill, ...)."""

    __tablename__ = "activity_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(36), unique=True)
    category: Mapped[str] = mapped_column(String(10))
    activity: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    seconds: Mapped[float]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- moves played instead of the repertoire's, and the deviation drill ----


class AlternativeDismissal(Base):
    """"Keep mine" on a move you keep playing instead of your repertoire move: hidden until
    you've played it ALTERNATIVE_AGAIN more times than `count` (the count when dismissed)."""

    __tablename__ = "alternative_dismissals"

    repertoire_id: Mapped[int] = mapped_column(ForeignKey("repertoires.id", ondelete="CASCADE"), primary_key=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"), primary_key=True)
    uci: Mapped[str] = mapped_column(String(5), primary_key=True)
    count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeviationItem(Base):
    """A deviation faced in the deviation drill: the opponent left your repertoire after
    `moves` (UCIs from the start, the deviation last). Your reply and its verdict are the
    latest time you faced it. Misses (autopilot, wrong) are scheduled like lines
    (streak = stage, next_review_on); spotted/lucky ones aren't (next_review_on null)."""

    __tablename__ = "deviation_items"
    __table_args__ = (
        UniqueConstraint("opening_id", "key", name="uq_deviation_items_opening_key"),
        CheckConstraint("verdict IN ('spotted', 'lucky', 'autopilot', 'wrong')", name="verdict"),
        Index("ix_deviation_items_due", "next_review_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    opening_id: Mapped[int] = mapped_column(ForeignKey("openings.id", ondelete="CASCADE"), index=True)
    line_id: Mapped[int | None] = mapped_column(ForeignKey("lines.id", ondelete="SET NULL"))
    key: Mapped[str] = mapped_column(Text)  # EPD after the deviation
    fen: Mapped[str] = mapped_column(Text)
    moves: Mapped[str] = mapped_column(Text)  # space-separated UCIs, the deviation last
    sans: Mapped[str] = mapped_column(Text)
    book_uci: Mapped[str] = mapped_column(String(5))  # their move in your line
    book_san: Mapped[str] = mapped_column(String(10))
    usual_uci: Mapped[str | None] = mapped_column(String(5))  # your reply to the book move
    usual_san: Mapped[str | None] = mapped_column(String(10))
    best_uci: Mapped[str] = mapped_column(String(5))
    best_san: Mapped[str] = mapped_column(String(10))
    reply_uci: Mapped[str] = mapped_column(String(5))
    reply_san: Mapped[str] = mapped_column(String(10))
    reply_loss: Mapped[float]
    verdict: Mapped[str] = mapped_column(String(10))
    streak: Mapped[int] = mapped_column(server_default="0")
    next_review_on: Mapped[date | None] = mapped_column(Date)
    relearning: Mapped[bool] = mapped_column(server_default="false")
    reviews: Mapped[int] = mapped_column(server_default="0")
    correct: Mapped[int] = mapped_column(server_default="0")
    times_faced: Mapped[int] = mapped_column(server_default="1")
    dismissed: Mapped[bool] = mapped_column(server_default="false")
    added_line_id: Mapped[int | None] = mapped_column(ForeignKey("lines.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_faced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
