"""Test fixtures. Database tests need a throwaway Postgres database:

    TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/mpct_test pytest

The schema is dropped and rebuilt with Alembic at the start of the run (which also
tests the migrations), and every table is emptied before each test.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db.session import get_engine
from app.main import app

ROOT = Path(__file__).resolve().parent.parent
TABLES = "deviation_items, alternative_dismissals, practical_seen, practical_evals, endgame_studies, activity_sessions, endgame_attempts, woodpecker_attempts, woodpecker_cycles, course_exercises, course_chapters, courses, masters_games, explorer_cache, drill_attempts, game_puzzles, game_reviews, app_settings, puzzles, puzzle_attempts, puzzle_rating, puzzle_imports, wild_games, wild_sources, wild_watches, position_evals, game_moves, games, opening_tags, move_attempts, line_reviews, position_comments, moves, lines, openings, repertoires, positions"


@pytest.fixture(scope="session")
def database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    if "test" not in url.rsplit("/", 1)[-1]:
        pytest.exit("Refusing to run: TEST_DATABASE_URL's database name must contain 'test' (it gets wiped)")

    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    engine.dispose()

    settings.database_url = url
    settings.wild_fetch = False
    get_engine.cache_clear()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    yield get_engine()
    get_engine().dispose()


@pytest.fixture
def db(database):
    with database.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    return database


@pytest.fixture
def client(db):
    return TestClient(app)


def count(db, table: str) -> int:
    with db.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def make_due(db, line_id: int) -> None:
    """Make a line due today, as if its wait had passed: the last review moves back by the days
    left, so FSRS sees the real gap (early reviews don't move the schedule)."""
    with db.begin() as conn:
        conn.execute(
            text(
                "UPDATE lines SET srs_reviewed_on = srs_reviewed_on - GREATEST(next_review_on - CURRENT_DATE, 0),"
                " next_review_on = LEAST(next_review_on, CURRENT_DATE) WHERE id = :id"
            ),
            {"id": line_id},
        )
