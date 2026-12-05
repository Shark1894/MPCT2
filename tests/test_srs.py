import pytest
from datetime import date, timedelta

from sqlalchemy import text

from app.core import srs
from tests.conftest import make_due

TODAY = date.today()
CARO = ["e2e4", "c7c6", "d2d4", "d7d5"]


def test_stage_labels():
    assert [srs.stage_of(x) for x in (None, 0.2, 1, 2.3, 3, 11, 14, 46, 60, 500)] == [0, 0, 1, 1, 2, 3, 4, 5, 6, 6]


def test_scheduler_basics():
    sch = srs.Scheduler()
    m, d = sch.review(None, srs.GOOD, 0)
    assert d == 2 and 2 < m.stability < 2.5
    assert abs(sch.retrievability(m, m.stability) - 0.9) < 1e-6  # stability = days to 90%
    assert sch.retrievability(m, 0) == 1
    assert sch.retrievability(None, 3) is None
    m2, d2 = sch.review(m, srs.AGAIN, 2)
    assert d2 == 0 and m2.stability < m.stability and m2.difficulty > m.difficulty
    capped = srs.Scheduler(srs.Settings(max_interval=30))
    m3 = srs.Memory(200, 3)
    assert capped.review(m3, srs.GOOD, 200)[1] == 30
    strict = srs.Scheduler(srs.Settings(retention=0.95))
    assert strict.review(m, srs.GOOD, 2)[1] < sch.review(m, srs.GOOD, 2)[1]  # higher target, shorter waits


def test_replay_matches_step_by_step():
    sch = srs.Scheduler()
    hist = [(TODAY, srs.GOOD), (TODAY + timedelta(days=2), srs.GOOD), (TODAY + timedelta(days=20), srs.AGAIN)]
    out = srs.replay(hist, sch)
    assert out[0][0] is None and out[1][0] > 0.85 and out[2][0] < out[1][0]
    assert out[2][2] == 0


def test_fit_returns_a_full_set():
    hist = [[(TODAY, srs.GOOD), (TODAY + timedelta(days=d), srs.GOOD if i % 3 else srs.AGAIN)] for i in range(60) for d in (1, 3)]
    params = srs.fit(hist)
    assert len(params) == len(srs.DEFAULT_PARAMETERS)
    assert srs.fit([]) == srs.DEFAULT_PARAMETERS


@pytest.fixture(autouse=True)
def fsrs_scheduler(request):
    """These tests are about FSRS setting the dates: switch from the default ladder."""
    if "client" in request.fixturenames:
        request.getfixturevalue("client").patch("/api/srs", json={"scheduler": "fsrs"})


def make_line(client):
    rep = client.post("/api/repertoires", json={"name": "R"}).json()
    o = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Caro", "color": "black"}).json()
    return client.post(f"/api/openings/{o['id']}/lines", json={"moves": CARO}).json()["line_id"]


def good(client, line):
    return client.post(f"/api/lines/{line}/reviews", json={"attempts": [{"ply": 2, "uci": "c7c6"}, {"ply": 4, "uci": "d7d5"}]}).json()


def backdate(db, line, days_ago):
    """Spread the line's reviews over time (oldest first), as if done on those days."""
    with db.begin() as conn:
        ids = conn.execute(text("SELECT id FROM line_reviews WHERE line_id = :l ORDER BY id"), {"l": line}).scalars().all()
        for rid, ago in zip(ids, days_ago):
            conn.execute(text("UPDATE line_reviews SET reviewed_at = now() - make_interval(days => :a) WHERE id = :id"), {"a": ago, "id": rid})


def test_settings_change_recomputes_due_dates(client, db):
    line = make_line(client)
    for _ in range(3):
        make_due(db, line)
        good(client, line)
    backdate(db, line, [59, 57, 46])  # gaps of 2 and 11 days, as FSRS scheduled them
    s = client.get("/api/srs").json()
    assert (s["retention"], s["max_interval"], s["fitted"], s["reviews"]) == (0.9, 60, False, 3)
    s = client.patch("/api/srs", json={"max_interval": 20}).json()
    assert s["max_interval"] == 20
    with db.connect() as conn:
        on, last = conn.execute(text("SELECT next_review_on, srs_reviewed_on FROM lines WHERE id = :id"), {"id": line}).one()
    assert (on - last).days == 20  # was 46, now capped
    assert client.patch("/api/srs", json={"retention": 0.5}).status_code == 422


def test_refit_and_reset(client, db):
    line = make_line(client)
    for _ in range(3):
        make_due(db, line)
        good(client, line)
    assert client.post("/api/srs/refit").status_code in (200, 422)  # all on one day: may be unusable
    backdate(db, line, [59, 57, 46])
    s = client.post("/api/srs/refit").json()
    assert s["fitted"] and s["fitted_reviews"] == 3 and s["fitted_at"]
    s = client.post("/api/srs/reset").json()
    assert not s["fitted"] and s["fitted_reviews"] is None


def test_refit_recomputes_past_predictions(client, db):
    line = make_line(client)
    for _ in range(3):
        make_due(db, line)
        good(client, line)
    backdate(db, line, [59, 57, 46])
    with db.begin() as conn:  # pretend the stored predictions came from another model
        conn.execute(text("UPDATE line_reviews SET recall = 0.5 WHERE recall IS NOT NULL"))
    client.patch("/api/srs", json={"retention": 0.9})  # any change rebuilds
    with db.connect() as conn:
        recalls = conn.execute(text("SELECT recall FROM line_reviews ORDER BY reviewed_at")).scalars().all()
    assert recalls[0] is None and all(r > 0.8 for r in recalls[1:])


def bad(client, line):
    return client.post(
        f"/api/lines/{line}/reviews", json={"attempts": [{"ply": 2, "uci": "e7e6"}, {"ply": 2, "uci": "c7c6"}, {"ply": 4, "uci": "d7d5"}]}
    ).json()


def test_review_reports_memory_before_and_after(client, db):
    line = make_line(client)
    first = good(client, line)
    assert first["counted"] and first["stability_before"] is None and first["days_since"] is None
    assert 2 < first["stability"] < 2.5 and 1 <= first["difficulty"] <= 10
    assert 0.85 < first["recall_at_due"] <= 0.95  # due when recall reaches the target
    miss = bad(client, line)  # early, but a mistake counts
    assert miss["counted"] and miss["stability_before"] == first["stability"] and miss["days_since"] == 0
    retry = good(client, line)  # same-day relearn: stability barely recovers, so due tomorrow
    assert retry["kind"] == "relearn" and retry["counted"] and retry["stability_before"] == miss["stability"]
    assert retry["stability"] < first["stability"] and retry["streak"] == 0
    again = good(client, line)  # early clean run: memory untouched
    assert not again["counted"] and again["stability"] == retry["stability"]
    assert again["recall_at_due"] == retry["recall_at_due"]


def test_line_memory(client, db):
    line = make_line(client)
    m = client.get(f"/api/lines/{line}/memory").json()
    assert m["stability"] is None and m["recall_now"] is None and m["reviews"] == [] and m["retention"] == 0.9
    good(client, line)
    bad(client, line)
    good(client, line)
    m = client.get(f"/api/lines/{line}/memory").json()
    assert [r["kind"] for r in m["reviews"]] == ["relearn", "early", "due"]  # newest first
    assert [r["rating"] for r in m["reviews"]] == [srs.GOOD, srs.AGAIN, srs.GOOD]
    assert m["days_since"] == 0 and m["recall_now"] > 0.99 and m["stage"] == 0 and not m["fitted"]
    assert m["reviews"][0]["stability"] == m["stability"]
    assert 0.85 < m["recall_at_due"] <= 0.95  # due when recall reaches the target (rounded to whole days)
    with db.begin() as conn:  # ten days later
        conn.execute(text("UPDATE lines SET srs_reviewed_on = srs_reviewed_on - 10, next_review_on = next_review_on - 10 WHERE id = :id"), {"id": line})
    m = client.get(f"/api/lines/{line}/memory").json()
    assert m["days_since"] == 10 and m["recall_now"] < 0.9
    assert client.get("/api/lines/999999/memory").status_code == 404


def test_dashboard_lines_carry_recall(client, db):
    line = make_line(client)
    rep = client.get("/api/repertoires").json()[0]
    opening = client.get(f"/api/repertoires/{rep['id']}/openings").json()[0]
    row = client.get(f"/api/openings/{opening['id']}/dashboard").json()["lines"][0]
    assert row["recall"] is None and row["stability"] is None
    good(client, line)
    row = client.get(f"/api/openings/{opening['id']}/dashboard").json()["lines"][0]
    assert row["recall"] > 0.99 and row["stability"] > 2
