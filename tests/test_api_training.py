from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.core import srs

from tests.conftest import make_due, count

TODAY = date.today()
CARO = ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5"]  # Black's moves: plies 2 and 4
RUY = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"]  # White's moves: plies 1, 3, 5


@pytest.fixture
def rep(client):
    return client.post("/api/repertoires", json={"name": "Main"}).json()


def make_opening(client, rep, name, color, *lines):
    o = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": name, "color": color}).json()
    ids = [client.post(f"/api/openings/{o['id']}/lines", json={"moves": m}).json()["line_id"] for m in lines]
    return o, ids


def review(client, line_id, attempts, practice=False, **extra):
    """attempts: (ply, uci) or (ply, uci, loss)."""
    return client.post(
        f"/api/lines/{line_id}/reviews",
        json={
            "practice": practice,
            "attempts": [{"ply": a[0], "uci": a[1], "loss": a[2] if len(a) > 2 else None} for a in attempts],
            **extra,
        },
    )


def perfect(moves, color):
    first = 1 if color == "white" else 2
    return [(p, moves[p - 1]) for p in range(first, len(moves) + 1, 2)]


def set_review_date(db, line_id, d):
    """Due on d; when that's today, as if the wait had passed (see conftest.make_due)."""
    if d == TODAY:
        make_due(db, line_id)
        return
    with db.begin() as conn:
        conn.execute(text("UPDATE lines SET next_review_on = :d WHERE id = :id"), {"d": d, "id": line_id})


# ---- which lines to train -------------------------------------------------


def test_due_lines_most_overdue_first(client, rep, db):
    o, (a, b, c) = make_opening(client, rep, "Ruy", "white", RUY, RUY[:4] + ["f1c4"], RUY[:2] + ["d2d4"])
    set_review_date(db, a, TODAY - timedelta(days=1))
    set_review_date(db, b, TODAY + timedelta(days=5))
    set_review_date(db, c, TODAY - timedelta(days=9))

    due = client.get(f"/api/openings/{o['id']}/training").json()
    assert due["opening"] == {"id": o["id"], "name": "Ruy", "color": "white"}
    assert [line["id"] for line in due["lines"]] == [c, a]
    assert [m["san"] for m in due["lines"][1]["moves"]] == ["e4", "e5", "Nf3", "Nc6", "Bb5"]
    assert due["lines"][0]["streak"] == 0

    every = client.get(f"/api/openings/{o['id']}/training", params={"mode": "all"}).json()
    assert [line["id"] for line in every["lines"]] == [c, a, b]

    one = client.get(f"/api/openings/{o['id']}/training", params={"line_id": b}).json()
    assert [line["id"] for line in one["lines"]] == [b]


def test_training_errors(client, rep):
    o, _ = make_opening(client, rep, "Ruy", "white", RUY)
    assert client.get(f"/api/openings/{o['id']}/training", params={"mode": "soon"}).status_code == 422
    assert client.get(f"/api/openings/{o['id']}/training", params={"line_id": 999}).status_code == 404
    assert client.get("/api/openings/999/training").status_code == 404


# ---- recording reviews ----------------------------------------------------


def fsrs_steps(ratings):
    """What FSRS gives for these ratings when each review comes exactly when due:
    [(stage, days to the next review)]."""
    sch = srs.Scheduler()
    memory, gap, out = None, 0, []
    for rating in ratings:
        memory, interval = sch.review(memory, rating, gap)
        out.append((srs.stage_of(memory.stability), interval))
        gap = interval
    return out


@pytest.fixture
def fsrs(client):
    """Schedule lines with FSRS instead of the ladder."""
    assert client.patch("/api/srs", json={"scheduler": "fsrs"}).json()["scheduler"] == "fsrs"


def test_ladder_clean_reviews_climb_the_stages(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    for n, (stage, days) in enumerate([(1, 1), (2, 3), (3, 7), (4, 14), (5, 30), (6, 60), (6, 60)], start=1):
        set_review_date(db, line, TODAY)
        body = review(client, line, perfect(CARO, "black")).json()
        assert (body["correct"], body["streak"], body["early"], body["counted"]) == (True, stage, False, True)
        assert body["next_review_on"] == (TODAY + timedelta(days=days)).isoformat()
        assert body["stability"] is not None and (body["recall"] is None) == (n == 1)  # FSRS tracked alongside
    assert client.get(f"/api/openings/{o['id']}/training").json()["lines"] == []


def test_ladder_mistake_drops_one_stage(client, rep, db):
    """Stage 4 (14 days) missed: stage 3, due today; put right: 7 days; missed again while
    relearning: no further drop."""
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    for _ in range(4):
        set_review_date(db, line, TODAY)
        r = review(client, line, perfect(CARO, "black")).json()
    assert r["streak"] == 4
    set_review_date(db, line, TODAY)
    wrong = [(2, "c7c5"), (2, "c7c6"), (4, "d7d5")]
    r = review(client, line, wrong).json()
    assert (r["streak"], r["next_review_on"]) == (3, TODAY.isoformat())
    r = review(client, line, wrong).json()
    assert (r["streak"], r["next_review_on"]) == (3, TODAY.isoformat())
    r = review(client, line, perfect(CARO, "black")).json()
    assert (r["kind"], r["streak"], r["next_review_on"]) == ("relearn", 3, (TODAY + timedelta(days=7)).isoformat())
    m = client.get(f"/api/lines/{line}/memory").json()
    assert (m["stage"], m["scheduler"]) == (3, "ladder")


def test_ladder_bottom_miss_comes_back_tomorrow(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    r = review(client, line, [(2, "c7c5"), (2, "c7c6"), (4, "d7d5")]).json()
    assert (r["streak"], r["next_review_on"]) == (0, TODAY.isoformat())
    r = review(client, line, perfect(CARO, "black")).json()
    assert (r["streak"], r["next_review_on"]) == (1, (TODAY + timedelta(days=1)).isoformat())


def test_switching_scheduler(client, rep, db):
    """To FSRS: dates and stages worked out again from the memory. Back to the ladder: dates kept,
    the line moves on from its stage at its next review."""
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    for _ in range(2):
        set_review_date(db, line, TODAY)
        ladder = review(client, line, perfect(CARO, "black")).json()
    assert (ladder["streak"], ladder["next_review_on"]) == (2, (TODAY + timedelta(days=3)).isoformat())
    with db.begin() as conn:  # the first review a day earlier, as the ladder's 1-day wait had it
        conn.execute(text("UPDATE line_reviews SET reviewed_at = reviewed_at - interval '1 day' WHERE id = (SELECT min(id) FROM line_reviews)"))
    (_, _, _), (_, memory, interval) = srs.replay([(TODAY - timedelta(days=1), srs.GOOD), (TODAY, srs.GOOD)], srs.Scheduler())
    fsrs_due = (TODAY + timedelta(days=interval)).isoformat()
    assert client.patch("/api/srs", json={"scheduler": "fsrs"}).json()["scheduler"] == "fsrs"
    m = client.get(f"/api/lines/{line}/memory").json()
    assert (m["scheduler"], m["next_review_on"], m["stage"]) == ("fsrs", fsrs_due, srs.stage_of(memory.stability))
    assert client.patch("/api/srs", json={"scheduler": "ladder"}).json()["scheduler"] == "ladder"
    back = client.get(f"/api/lines/{line}/memory").json()
    assert (back["next_review_on"], back["stage"]) == (fsrs_due, m["stage"])  # kept
    set_review_date(db, line, TODAY)
    r = review(client, line, perfect(CARO, "black")).json()
    stage = min(m["stage"] + 1, 6)
    assert (r["streak"], r["next_review_on"]) == (stage, (TODAY + timedelta(days=(0, 1, 3, 7, 14, 30, 60)[stage])).isoformat())


def test_correct_reviews_build_streak_and_push_review_date(client, rep, db, fsrs):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    expected = fsrs_steps([srs.GOOD] * 6)
    assert [d for _, d in expected] == [2, 11, 46, 60, 60, 60]  # FSRS defaults, capped at 60 days
    for n, (stage, days) in enumerate(expected, start=1):
        set_review_date(db, line, TODAY)  # due: only due reviews move the schedule
        r = review(client, line, perfect(CARO, "black"))
        assert r.status_code == 201
        body = r.json()
        assert (body["correct"], body["mistakes"], body["streak"], body["early"]) == (True, 0, stage, False)
        assert body["next_review_on"] == (TODAY + timedelta(days=days)).isoformat()
        assert (body["recall"] is None) == (n == 1)  # predicted from the second review on
        if n > 1:
            assert 0.88 < body["recall"] < 0.92 or days == 60  # reviewed when due: about the 90% target
    assert count(db, "line_reviews") == 6
    assert count(db, "move_attempts") == 12
    assert client.get(f"/api/openings/{o['id']}/training").json()["lines"] == []  # nothing due


def test_mistake_lowers_stability_and_makes_line_due_today(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    for _ in range(3):
        set_review_date(db, line, TODAY)
        before = review(client, line, perfect(CARO, "black")).json()
    set_review_date(db, line, TODAY)
    r = review(client, line, [(2, "c7c6"), (4, "e7e6"), (4, "d7d6"), (4, "d7d5")]).json()
    assert (r["correct"], r["mistakes"]) == (False, 2)
    assert r["stability"] < before["stability"] / 5 and r["streak"] < before["streak"]
    assert r["next_review_on"] == TODAY.isoformat()
    due = client.get(f"/api/openings/{o['id']}/training").json()["lines"]
    assert [(line_["id"], line_["streak"]) for line_ in due] == [(line, r["streak"])]
    with db.connect() as conn:
        row = conn.execute(text("SELECT rating, recall, stability FROM line_reviews ORDER BY id DESC LIMIT 1")).one()
    assert row.rating == srs.AGAIN and row.recall is not None and abs(row.stability - r["stability"]) < 1e-6

def test_practice_retry_does_not_change_schedule(client, rep):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    review(client, line, perfect(CARO, "black"))  # due in 2 days
    wrong = review(client, line, [(2, "c7c5"), (2, "c7c6"), (4, "d7d5")]).json()  # early mistake: due today
    assert wrong["next_review_on"] == TODAY.isoformat()
    r = review(client, line, perfect(CARO, "black"), practice=True).json()
    assert (r["correct"], r["practice"], r["streak"], r["stability"]) == (True, True, wrong["streak"], wrong["stability"])
    assert r["next_review_on"] == TODAY.isoformat()
    # The next real review relearns the line (same day), ignoring the practice run
    r = review(client, line, perfect(CARO, "black")).json()
    assert r["kind"] == "relearn" and r["next_review_on"] >= (TODAY + timedelta(days=1)).isoformat()


def test_relearning_a_well_known_line(client, rep, db):
    """A well-known line missed: due today; put right the same day, it comes back after a short
    wait (well under what it had); then it grows again, more slowly than before."""
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    for _ in range(4):
        set_review_date(db, line, TODAY)
        known = review(client, line, perfect(CARO, "black")).json()
    set_review_date(db, line, TODAY)
    wrong = [(2, "c7c5"), (2, "c7c6"), (4, "d7d5")]
    r = review(client, line, wrong).json()
    assert (r["next_review_on"], r["early"]) == (TODAY.isoformat(), False)
    r2 = review(client, line, wrong).json()  # missed again the same day
    assert r2["next_review_on"] == TODAY.isoformat() and r2["stability"] <= r["stability"]
    r = review(client, line, perfect(CARO, "black")).json()
    assert (r["correct"], r["early"], r["kind"]) == (True, False, "relearn")
    assert TODAY + timedelta(days=1) <= date.fromisoformat(r["next_review_on"]) < TODAY + timedelta(days=14)
    with db.connect() as conn:
        kinds = conn.execute(text("SELECT kind, rating FROM line_reviews ORDER BY id")).all()
    assert [tuple(k) for k in kinds[-4:]] == [("due", 3), ("due", 1), ("relearn", 1), ("relearn", 3)]


def test_early_clean_review_leaves_schedule_alone(client, rep, db, fsrs):
    """Training a line before it's due can't skip the waits."""
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    first = review(client, line, perfect(CARO, "black")).json()  # new lines are due
    assert (first["streak"], first["early"], first["next_review_on"]) == (1, False, (TODAY + timedelta(days=2)).isoformat())
    for _ in range(3):  # trained again (e.g. from a dashboard row) while not due
        r = review(client, line, perfect(CARO, "black")).json()
        assert (r["correct"], r["early"], r["practice"], r["kind"]) == (True, True, False, "early")
        assert (r["stability"], r["next_review_on"]) == (first["stability"], first["next_review_on"])
    assert count(db, "line_reviews") == 4  # still recorded: they count towards accuracy
    dash = client.get(f"/api/openings/{o['id']}/dashboard").json()
    assert (dash["stats"]["reviews"], dash["stats"]["accuracy"]) == (4, 1.0)
    # Once due, the next review moves it on from where it was
    set_review_date(db, line, TODAY)
    r = review(client, line, perfect(CARO, "black")).json()
    assert (r["early"], r["next_review_on"]) == (False, (TODAY + timedelta(days=fsrs_steps([srs.GOOD] * 2)[1][1])).isoformat())


def test_early_review_with_a_mistake_still_counts(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    set_review_date(db, line, TODAY)
    review(client, line, perfect(CARO, "black"))
    set_review_date(db, line, TODAY)
    before = review(client, line, perfect(CARO, "black")).json()  # due in 11 days
    r = review(client, line, [(2, "c7c5"), (2, "c7c6"), (4, "d7d5")]).json()
    assert (r["correct"], r["early"], r["next_review_on"]) == (False, True, TODAY.isoformat())
    assert r["stability"] < before["stability"]
    assert [x["id"] for x in client.get(f"/api/openings/{o['id']}/training").json()["lines"]] == [line]


def test_white_line_review(client, rep):
    _, (line,) = make_opening(client, rep, "Ruy", "white", RUY)
    r = review(client, line, perfect(RUY, "white")).json()
    assert (r["correct"], r["streak"]) == (True, 1)


@pytest.mark.parametrize(
    "attempts",
    [
        [(2, "c7c6")],  # ply 4 never played
        [(1, "e2e4"), (2, "c7c6"), (4, "d7d5")],  # ply 1 is the opponent's move
        [(2, "c7c6"), (4, "d7d5"), (6, "a7a6")],  # ply 6 doesn't exist
        [(2, "c7c6"), (4, "d7d6")],  # last move never played correctly
    ],
)
def test_invalid_reviews_rejected(client, rep, db, attempts):
    _, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    assert review(client, line, attempts).status_code == 422
    assert count(db, "line_reviews") == 0


def test_review_missing_line(client):
    assert review(client, 999, [(1, "e2e4")]).status_code == 404


def test_deleting_line_deletes_its_history(client, rep, db):
    _, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    review(client, line, perfect(CARO, "black"))
    client.delete(f"/api/lines/{line}")
    assert (count(db, "line_reviews"), count(db, "move_attempts")) == (0, 0)


def test_extending_a_line_keeps_history_and_makes_it_due(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    review(client, line, perfect(CARO, "black"))
    client.post(f"/api/openings/{o['id']}/lines", json={"moves": CARO + ["c8f5"]})
    due = client.get(f"/api/openings/{o['id']}/training").json()["lines"]
    assert [(d["id"], d["streak"], len(d["moves"])) for d in due] == [(line, 1, 6)]


# ---- partial and transposed reviews, alternatives, transpositions -------------------

CARO_ALT = ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3"]  # Black's moves: 2, 4


def test_transposed_review_is_neutral(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    set_review_date(db, line, TODAY)
    r = review(client, line, [(2, "c7c6"), (4, "e7e6")], transposed=True)
    assert r.status_code == 201, r.text
    r = r.json()
    assert (r["kind"], r["practice"], r["mistakes"], r["streak"], r["next_review_on"]) == ("transposed", True, 0, 0, TODAY.isoformat())
    assert review(client, line, [(2, "c7c6")], transposed=True).status_code == 422  # must end off the line
    assert review(client, line, [(2, "c7c5"), (2, "c7c6"), (4, "e7e6")], transposed=True).status_code == 422


def test_partial_review_mistakes_count_clean_changes_nothing(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    for _ in range(3):
        set_review_date(db, line, TODAY)
        known = review(client, line, perfect(CARO, "black")).json()
    r = review(client, line, [(4, "d7d5")], from_ply=4).json()
    assert (r["kind"], r["streak"], r["early"], r["stability"]) == ("partial", known["streak"], False, known["stability"])
    assert r["next_review_on"] == known["next_review_on"]
    assert review(client, line, [(2, "c7c6")], from_ply=4).status_code == 422  # outside the part
    r = review(client, line, [(2, "c7c6")], to_ply=2).json()  # drill stopped after ply 2: clean
    assert (r["kind"], r["stability"]) == ("partial", known["stability"])
    r = review(client, line, [(4, "e7e6"), (4, "d7d5")], from_ply=3).json()
    assert (r["kind"], r["correct"], r["next_review_on"]) == ("partial", False, TODAY.isoformat())
    assert r["stability"] < known["stability"]


def test_transposition_lookup(client, rep, db):
    o, (a,) = make_opening(client, rep, "Caro", "black", CARO)
    o2, (b,) = make_opening(client, rep, "Caro 2", "black", ["d2d4", "c7c6", "e2e4", "d7d5", "b1c3"])
    fen = "rnbqkbnr/pp1ppppp/2p5/8/3PP3/8/PPP2PPP/RNBQKBNR b KQkq - 0 2"  # 1.e4 c6 2.d4 = 1.d4 c6 2.e4
    t = client.get(f"/api/openings/{o['id']}/transposition", params={"fen": fen, "exclude_line_id": a}).json()
    assert t is None  # Black to move here: not a point where the opponent moves next
    fen = "rnbqkbnr/pp2pppp/2p5/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3"  # after ...d5, White to move
    t = client.get(f"/api/openings/{o['id']}/transposition", params={"fen": fen, "exclude_line_id": a}).json()
    assert (t["line"]["id"], t["from_ply"], t["opening"]["name"]) == (b, 5, "Caro 2")
    assert [m["san"] for m in t["line"]["moves"]][-1] == "Nc3"
    t = client.get(f"/api/openings/{o['id']}/transposition", params={"fen": fen}).json()
    assert t["line"]["id"] == a  # same opening first
    assert client.get(f"/api/openings/{o['id']}/transposition", params={"fen": "bad"}).json() is None


def test_alternatives_after_three_good_tries(client, rep, db):
    o, (line,) = make_opening(client, rep, "Caro", "black", CARO)
    alt = [(2, "c7c6"), (4, "e7e6", 2.0), (4, "d7d5")]  # ...e6 instead of ...d5, within 5%
    for n in range(1, 4):
        r = review(client, line, alt).json()
        assert [a["san"] for a in r["alerts"]] == (["e6"] if n == 3 else [])
        if n == 3:
            assert r["alerts"][0]["book_san"] == "d5" and r["alerts"][0]["count"] == 3
    (a,) = client.get(f"/api/openings/{o['id']}/alternatives").json()
    assert (a["san"], a["count"], [m["san"] for m in a["book"]], [m["san"] for m in a["path"]]) == ("e6", 3, ["d5"], ["e4", "c6", "d4"])
    review(client, line, [(2, "c7c6"), (4, "e7e5", 12.0), (4, "d7d5")])  # a bad move doesn't count
    assert client.post(f"/api/openings/{o['id']}/alternatives/dismiss", json={"position_id": a["position_id"], "uci": "e7e6"}).status_code == 204
    assert client.get(f"/api/openings/{o['id']}/alternatives").json() == []
    for n in range(3):
        r = review(client, line, alt).json()
    assert [x["san"] for x in r["alerts"]] == ["e6"]  # back after 3 more
    assert client.get(f"/api/openings/{o['id']}/alternatives").json()[0]["count"] == 6
