"""Spaced-repetition settings (app_settings key 'srs'): target recall, maximum wait, and FSRS's
parameters (defaults until fitted to your history)."""

from datetime import date, datetime, timezone

from sqlalchemy import Date, cast, select
from sqlalchemy.orm import Session

from app.core import srs
from app.db.models import AppSetting, LineReview

KEY = "srs"


def _raw(s: Session) -> dict:
    row = s.get(AppSetting, KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def get(s: Session) -> srs.Settings:
    v = _raw(s)
    params = v.get("parameters")
    return srs.Settings(
        retention=float(v.get("retention", srs.DEFAULT_RETENTION)),
        max_interval=int(v.get("max_interval", srs.DEFAULT_MAX_INTERVAL)),
        parameters=tuple(params) if isinstance(params, list) and len(params) == len(srs.DEFAULT_PARAMETERS) else srs.DEFAULT_PARAMETERS,
    )


def info(s: Session) -> dict:
    v = _raw(s)
    st = get(s)
    return {
        "retention": st.retention,
        "max_interval": st.max_interval,
        "fitted": "parameters" in v,
        "fitted_at": v.get("fitted_at"),
        "fitted_reviews": v.get("fitted_reviews"),
        "reviews": counted_reviews(s),
    }


def _save(s: Session, v: dict) -> None:
    row = s.get(AppSetting, KEY)
    if row is None:
        s.add(AppSetting(key=KEY, value=v))
    else:
        row.value = v
    s.flush()


def update(s: Session, retention: float | None = None, max_interval: int | None = None) -> dict:
    v = _raw(s)
    if retention is not None:
        v["retention"] = retention
    if max_interval is not None:
        v["max_interval"] = max_interval
    _save(s, v)
    return info(s)


def counted_filter():
    """Reviews that count for the schedule: not practice, and not a clean early or partial run."""
    return LineReview.practice.is_(False) & (LineReview.kind.in_(("due", "relearn")) | LineReview.correct.is_(False))


def counted_reviews(s: Session) -> int:
    from sqlalchemy import func

    return s.scalar(select(func.count(LineReview.id)).where(counted_filter())) or 0


def histories(s: Session) -> dict[int, list[tuple[date, int]]]:
    """Every line's counted reviews: line id -> [(date, rating)] in order."""
    rows = s.execute(
        select(LineReview.line_id, cast(LineReview.reviewed_at, Date), LineReview.correct)
        .where(counted_filter())
        .order_by(LineReview.line_id, LineReview.reviewed_at, LineReview.id)
    ).all()
    out: dict[int, list[tuple[date, int]]] = {}
    for line_id, day, correct in rows:
        out.setdefault(line_id, []).append((day, srs.rating_for(correct)))
    return out


def refit(s: Session) -> dict:
    """Fit FSRS to your review history, then recompute every line's memory and due date with it."""
    hist = histories(s)
    params = srs.fit(list(hist.values()), get(s).parameters)
    v = _raw(s)
    v.update(parameters=list(params), fitted_at=datetime.now(timezone.utc).isoformat(), fitted_reviews=sum(map(len, hist.values())))
    _save(s, v)
    rebuild(s, hist)
    return info(s)


def reset(s: Session) -> dict:
    """Back to FSRS's default parameters (and recompute lines)."""
    v = _raw(s)
    for k in ("parameters", "fitted_at", "fitted_reviews"):
        v.pop(k, None)
    _save(s, v)
    rebuild(s)
    return info(s)


def rebuild(s: Session, hist: dict | None = None) -> int:
    """Recompute every reviewed line's memory and due date from its history with the current
    settings (after a refit or a change of target / maximum wait). Returns lines updated."""
    from app.db.models import Line

    hist = histories(s) if hist is None else hist
    scheduler = srs.Scheduler(get(s))
    lines = {line.id: line for line in s.scalars(select(Line).where(Line.id.in_(list(hist) or [-1])))}
    for line_id, history in hist.items():
        line = lines.get(line_id)
        if line is None:
            continue
        _, memory, interval = srs.replay(history, scheduler)[-1]
        last = history[-1][0]
        line.srs_stability, line.srs_difficulty, line.srs_reviewed_on = memory.stability, memory.difficulty, last
        line.next_review_on = scheduler.due_on(interval, last)
    s.flush()
    return len(lines)
