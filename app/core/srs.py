"""Spaced repetition with FSRS (Free Spaced Repetition Scheduler), via fsrs-rs-python.

Each line has a memory state: stability (days until the chance of playing it perfectly falls
to 90%) and difficulty (1-10, how hard it is to make it stick). After a review the state is
updated from the result and the days since the last review, and the line is due again when
its predicted recall falls to your target (desired retention, default 90%), capped at the
maximum wait.

A line is one item: one wrong move fails it (rating Again); a clean run is Good. (Hints only
come after wrong tries, so Hard isn't used, and the app can't tell Easy from Good.) After a
mistake the line is due again the same day, for an immediate retry; FSRS takes same-day
reviews into account.

Stages (0-6) are kept as labels for the screens that use them: the largest stage whose old
ladder wait (0, 1, 3, 7, 14, 30, 60 days) is no longer than the line's stability.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import fsrs_rs_python as fsrs

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
DEFAULT_RETENTION = 0.9
DEFAULT_MAX_INTERVAL = 60
DEFAULT_PARAMETERS = tuple(fsrs.DEFAULT_PARAMETERS)
STAGE_WAITS = (0, 1, 3, 7, 14, 30, 60)  # old ladder: stage labels
TOP_STAGE = len(STAGE_WAITS) - 1


@dataclass(frozen=True)
class Memory:
    stability: float
    difficulty: float


LADDER, FSRS = "ladder", "fsrs"  # which one sets opening lines' next review dates
DEFAULT_SCHEDULER = LADDER


@dataclass(frozen=True)
class Settings:
    scheduler: str = DEFAULT_SCHEDULER
    retention: float = DEFAULT_RETENTION
    max_interval: int = DEFAULT_MAX_INTERVAL
    parameters: tuple[float, ...] = DEFAULT_PARAMETERS


def rating_for(correct: bool) -> int:
    return GOOD if correct else AGAIN


def stage_of(stability: float | None) -> int:
    """Stage label for a stability (0 for a line never reviewed)."""
    if stability is None:
        return 0
    return max(k for k, wait in enumerate(STAGE_WAITS) if wait <= stability)


class Scheduler:
    def __init__(self, settings: Settings = Settings()):
        self.settings = settings
        self.model = fsrs.FSRS(list(settings.parameters))
        decay = -settings.parameters[20]
        self._decay = decay
        self._factor = 0.9 ** (1 / decay) - 1

    def retrievability(self, memory: Memory | None, days: float) -> float | None:
        """Chance of playing the line perfectly `days` after its last review."""
        if memory is None:
            return None
        return (1 + self._factor * max(days, 0) / memory.stability) ** self._decay

    def review(self, memory: Memory | None, rating: int, days: int) -> tuple[Memory, int]:
        """The memory after a review `days` after the previous one, and the days until the next
        (0 after a mistake: due again today)."""
        prev = fsrs.MemoryState(memory.stability, memory.difficulty) if memory else None
        state = getattr(self.model.next_states(prev, self.settings.retention, max(days, 0)), _NAMES[rating])
        new = Memory(float(state.memory.stability), float(state.memory.difficulty))
        if rating == AGAIN:
            return new, 0
        return new, min(self.settings.max_interval, max(1, round(state.interval)))

    def due_on(self, interval: int, today: date) -> date:
        return today + timedelta(days=interval)


_NAMES = {AGAIN: "again", HARD: "hard", GOOD: "good", EASY: "easy"}


def replay(history: list[tuple[date, int]], scheduler: Scheduler) -> list[tuple[float | None, Memory, int]]:
    """Run a line's reviews (date, rating) through FSRS: for each, (predicted recall before it,
    memory after, days to the next)."""
    out = []
    memory, last = None, None
    for day, rating in history:
        days = (day - last).days if last else 0
        recall = scheduler.retrievability(memory, days)
        memory, interval = scheduler.review(memory, rating, days)
        out.append((recall, memory, interval))
        last = day
    return out


def training_items(histories: list[list[tuple[date, int]]]) -> list:
    """FSRS training items: every review after a line's first, with the history before it
    (only once there's been a gap of a day or more: same-day reviews alone can't be fitted)."""
    items = []
    for history in histories:
        reviews, last, gap = [], None, False
        for day, rating in history:
            days = (day - last).days if last else 0
            gap = gap or days > 0
            reviews.append(fsrs.FSRSReview(rating, days))
            last = day
            if len(reviews) >= 2 and gap:
                items.append(fsrs.FSRSItem(list(reviews)))
    return items


def fit(histories: list[list[tuple[date, int]]], current: tuple[float, ...] = DEFAULT_PARAMETERS) -> tuple[float, ...]:
    """Fit FSRS's parameters to these review histories."""
    items = training_items(histories)
    if not items:
        return tuple(current)
    try:
        params = fsrs.FSRS(list(current)).compute_parameters(items)
    except BaseException as exc:  # the Rust optimiser panics on data it can't use
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise NotEnoughHistory("Not enough review history to fit FSRS yet") from exc
    return tuple(float(x) for x in params)


class NotEnoughHistory(ValueError):
    pass
