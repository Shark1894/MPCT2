"""Time spent (Stats tab): stretches reported by the browser, older attempt times, local days."""

from sqlalchemy import text

from tests.test_endgames import KBN
from tests.test_woodpecker import wp_course

T0 = "2026-11-05T23:30:00+00:00"


def stretch(client, key="k-aaaaaaaa", seconds=30.0, **kw):
    body = {"key": key, "category": "openings", "activity": "opening-training", "detail": "Italian",
            "started_at": T0, "seconds": seconds} | kw
    return client.post("/api/time", json=body)


def test_stretches_upsert_and_never_go_down(client, db):
    assert stretch(client).json() == {"key": "k-aaaaaaaa", "seconds": 30.0}
    assert stretch(client, seconds=95.04).json()["seconds"] == 95.0
    assert stretch(client, seconds=10).json()["seconds"] == 95.0  # a late, older report
    assert stretch(client, seconds=999999).json()["seconds"] == 86400.0
    with db.connect() as conn:
        assert conn.execute(text("select count(*) from activity_sessions")).scalar_one() == 1
    assert stretch(client, key="k-bbbbbbbb", category="cooking").status_code == 422
    assert stretch(client, key="bad key!").status_code == 422
    assert stretch(client, key="k-cccccccc", activity="Opening Training").status_code == 422
    assert stretch(client, key="k-dddddddd", seconds=-1).status_code == 422


def test_summary_local_days_and_rows(client, db):
    stretch(client, seconds=120)
    stretch(client, key="k-bbbbbbbb", category="tactics", activity="puzzles-rated", detail=None, seconds=60,
            started_at="2026-11-06T10:00:00Z")
    stretch(client, key="k-zzzzzzzz", seconds=0)  # nothing counted: left out
    utc = client.get("/api/time").json()
    assert utc["tz"] == "UTC" and utc["tracking_since"].startswith("2026-11-05T23:30")
    assert [(r["date"], r["category"], r["activity"], r["detail"], r["seconds"], r["sessions"]) for r in utc["rows"]] == [
        ("2026-11-05", "openings", "opening-training", "Italian", 120.0, 1),
        ("2026-11-06", "tactics", "puzzles-rated", None, 60.0, 1),
    ]
    # 23:30 UTC is already the next day in Berlin
    berlin = client.get("/api/time", params={"tz": "Europe/Berlin"}).json()
    assert berlin["tz"] == "Europe/Berlin" and [r["date"] for r in berlin["rows"]] == ["2026-11-06", "2026-11-06"]
    assert client.get("/api/time", params={"tz": "Mars/Olympus"}).json()["tz"] == "UTC"


def test_older_attempt_times_count_until_tracking_starts(client, db):
    cid = wp_course(client)
    cyc = client.post(f"/api/courses/{cid}/woodpecker/cycles", json={}).json()
    todo = client.get(f"/api/courses/{cid}/woodpecker").json()["todo"]
    client.post(f"/api/woodpecker/cycles/{cyc['id']}/attempts", json={"exercise_id": todo[0], "solved": True, "seconds": 40})
    client.post("/api/endgames/attempts", json={"drill": "kbn", "start_fen": KBN, "color": "white", "result": "mate",
                                                "moves": 30, "seconds": 5000})
    with db.begin() as conn:
        conn.execute(text("""insert into puzzle_attempts (puzzle_id, attempted_at, solved, rated, puzzle_rating,
                             rating_before, rating_after, rd_after, seconds, themes)
                             values ('abc', '2026-11-01T12:00:00Z', true, true, 1500, 1500, 1510, 80, 25, '{}'),
                                    ('abd', '2026-11-01T12:05:00Z', true, false, 1500, 1510, 1510, 80, null, '{}')"""))
        conn.execute(text("update woodpecker_attempts set attempted_at = '2026-11-02T12:00:00Z'"))
        conn.execute(text("update endgame_attempts set finished_at = '2026-11-03T12:00:00Z'"))
    rows = client.get("/api/time").json()["rows"]
    assert [(r["date"], r["category"], r["activity"], r["seconds"]) for r in rows] == [
        ("2026-11-01", "tactics", "puzzles-rated", 25.0),
        ("2026-11-02", "tactics", "woodpecker", 40.0),
        ("2026-11-03", "endgames", "endgame-drill", 600.0),  # capped: probably left open
    ]
    assert rows[1]["detail"] and rows[2]["detail"] == "kbn"
    assert client.get("/api/time").json()["tracking_since"] is None

    # Tracking starts on the 2nd: older times before then still count, later ones come from tracking only.
    stretch(client, started_at="2026-11-02T00:00:00Z", category="tactics", activity="woodpecker", detail=None, seconds=50)
    rows = client.get("/api/time").json()["rows"]
    assert [(r["date"], r["activity"], r["seconds"]) for r in rows] == [
        ("2026-11-01", "puzzles-rated", 25.0), ("2026-11-02", "woodpecker", 50.0)]


# ---- recall by stage -------------------------------------------------------


def test_recall_by_stage_counts_due_reviews_only(client, db):
    from datetime import date, timedelta

    from sqlalchemy import text

    rep = client.post("/api/repertoires", json={"name": "R"}).json()
    o = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Caro", "color": "black"}).json()
    line = client.post(f"/api/openings/{o['id']}/lines", json={"moves": ["e2e4", "c7c6", "d2d4", "d7d5"]}).json()["line_id"]
    d = date.today()
    rows = [  # (days ago, correct, practice, stage_before, streak, kind)
        (40, True, False, 0, 1, "due"),
        (38, True, False, 1, 2, "due"),  # 2-day gap at stage 1
        (34, True, False, 2, 3, "due"),
        (30, True, False, 3, 3, "early"),
        (20, False, False, 3, 1, "due"),  # 14 days since the last real review
        (20, True, False, 1, 1, "relearn"),
        (20, True, True, 1, 1, "practice"),
        (2, True, False, 1, 2, "due"),
    ]
    with db.begin() as conn:
        for ago, correct, practice, before, streak, kind in rows:
            conn.execute(
                text(
                    "INSERT INTO line_reviews (line_id, reviewed_at, correct, practice, streak, stage_before, kind)"
                    " VALUES (:l, :t, :c, :p, :s, :b, :k)"
                ),
                {"l": line, "t": d - timedelta(days=ago), "c": correct, "p": practice, "s": streak, "b": before, "k": kind},
            )
    r = client.get("/api/recall").json()
    got = {x["stage"]: (x["reviews"], x["correct"], x["median_gap_days"]) for x in r["stages"] if x["reviews"]}
    assert got == {0: (1, 1, None), 1: (2, 2, 10.0), 2: (1, 1, 4.0), 3: (1, 0, 10.0)}
    assert [x["wait_days"] for x in r["stages"]] == [0, 1, 3, 7, 14, 30, 60]
    assert r["relearn"] == {"reviews": 1, "correct": 1}
    assert r["early"] == {"reviews": 1, "correct": 1}
    recent = client.get("/api/recall", params={"days": 7}).json()
    assert [(x["stage"], x["reviews"]) for x in recent["stages"] if x["reviews"]] == [(1, 1)]
    assert recent["relearn"]["reviews"] == 0
    assert client.get("/api/recall", params={"days": 0}).status_code == 422


def test_recall_by_opening_and_branch_with_line_length(client, db):
    from datetime import date, timedelta

    from sqlalchemy import text

    rep = client.post("/api/repertoires", json={"name": "R"}).json()
    caro = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Caro", "color": "black"}).json()
    ruy = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Ruy", "color": "white"}).json()
    adv = client.post(f"/api/openings/{caro['id']}/lines", json={"moves": ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5"]}).json()["line_id"]
    cls = client.post(f"/api/openings/{caro['id']}/lines", json={"moves": ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3"]}).json()["line_id"]
    r1 = client.post(f"/api/openings/{ruy['id']}/lines", json={"moves": ["e2e4", "e7e5", "g1f3"]}).json()["line_id"]
    tag = client.post(
        f"/api/openings/{caro['id']}/tags",
        json={"name": "Advance", "fen": "rnbqkbnr/pp2pppp/2p5/3pP3/3P4/8/PPP2PPP/RNBQKBNR b KQkq - 0 3"},
    ).json()
    d = date.today()
    with db.begin() as conn:
        for line, correct in [(adv, True), (adv, False), (cls, True), (r1, True)]:
            conn.execute(
                text("INSERT INTO line_reviews (line_id, reviewed_at, correct, streak, stage_before, kind) VALUES (:l, :t, :c, 2, 1, 'due')"),
                {"l": line, "t": d - timedelta(days=1), "c": correct},
            )
    stage1 = lambda **p: client.get("/api/recall", params=p).json()["stages"][1]  # noqa: E731
    a = stage1()
    assert (a["reviews"], a["correct"]) == (4, 3)
    assert a["your_moves"] == round((3 + 3 + 2 + 2) / 4, 1)  # Advance: 3 of yours, Classical 2, Ruy 2
    c = stage1(opening_id=caro["id"])
    assert (c["reviews"], c["correct"], c["your_moves"]) == (3, 2, round(8 / 3, 1))
    b = stage1(opening_id=caro["id"], tag_id=tag["id"])
    assert (b["reviews"], b["correct"], b["your_moves"]) == (2, 1, 3.0)
    assert stage1(opening_id=ruy["id"])["reviews"] == 1
    assert client.get("/api/recall", params={"opening_id": 999}).status_code == 404
