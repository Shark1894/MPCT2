"""Paused lines: kept but out of training and counts; resuming; repertoire conflicts."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
AFTER_E4_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2"
AFTER_NF3_NC6 = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"

RUY = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"]
RUY_A6 = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4"]
ITALIAN = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]
SICILIAN = ["e2e4", "c7c5", "g1f3"]
TODAY = date.today()


@pytest.fixture
def rep(client):
    return client.post("/api/repertoires", json={"name": "Main"}).json()


@pytest.fixture
def opening(client, rep):
    return client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Open Games", "color": "white"}).json()


def add(client, opening, moves):
    return client.post(f"/api/openings/{opening['id']}/lines", json={"moves": moves}).json()


def lines(client, opening):
    return {tuple(m["uci"] for m in ln["moves"]): ln for ln in client.get(f"/api/openings/{opening['id']}/lines").json()}


def through(client, opening, fen, action=None, **body):
    url = f"/api/openings/{opening['id']}/lines/through"
    if action is None:
        return client.get(url, params={"fen": fen}).json()
    return client.post(f"{url}/{action}", params={"fen": fen}, json=body if action == "resume" else None).json()


def test_pause_branch_keeps_lines_but_takes_them_out_of_training(client, opening, db):
    add(client, opening, RUY)
    add(client, opening, RUY_A6)
    add(client, opening, SICILIAN)
    assert through(client, opening, AFTER_E4_E5) == {"lines": 1, "live": 1, "paused": 0}  # RUY_A6 extended RUY

    assert through(client, opening, AFTER_E4_E5, "pause") == {"paused": 1}
    assert through(client, opening, AFTER_E4_E5) == {"lines": 1, "live": 0, "paused": 1}
    assert through(client, opening, AFTER_E4_E5, "pause") == {"paused": 0}  # already paused

    by = lines(client, opening)
    assert by[tuple(RUY_A6)]["paused"] is True and by[tuple(SICILIAN)]["paused"] is False
    o = client.get(f"/api/openings/{opening['id']}").json()
    assert (o["lines"], o["due"], o["paused"]) == (1, 1, 1)

    train = client.get(f"/api/openings/{opening['id']}/training", params={"mode": "all"}).json()
    assert [len(ln["moves"]) for ln in train["lines"]] == [3]
    # Asked for by id it still trains
    rid = by[tuple(RUY_A6)]["id"]
    assert client.get(f"/api/openings/{opening['id']}/training", params={"line_id": rid}).json()["lines"][0]["id"] == rid

    d = client.get(f"/api/openings/{opening['id']}/dashboard").json()
    assert (d["stats"]["lines"], d["stats"]["paused"], d["stats"]["due"]) == (1, 1, 1)
    assert {ln["id"]: ln["paused"] for ln in d["lines"]} == {rid: True, by[tuple(SICILIAN)]["id"]: False}

    # The explorer still shows the paused move, flagged
    ex = client.get(f"/api/openings/{opening['id']}/explorer", params={"fen": START}).json()
    e4 = ex[0]
    assert (e4["san"], e4["lines"], e4["paused"]) == ("e4", 1, 1)
    ex = client.get(f"/api/openings/{opening['id']}/explorer", params={"fen": AFTER_E4_E5}).json()
    assert [(m["san"], m["lines"], m["paused"]) for m in ex] == [("Nf3", 0, 1)]

    # The drill only uses live lines
    drill = client.get("/api/drill", params={"opening_id": opening["id"], "count": 20}).json()
    assert {p["line_id"] for p in drill["positions"]} == {by[tuple(SICILIAN)]["id"]}


def test_resume_keeps_stage_and_makes_due_today(client, opening, db):
    lid = add(client, opening, RUY)["line_id"]
    with db.begin() as conn:
        conn.execute(text("UPDATE lines SET stage = 5, next_review_on = :d WHERE id = :i"), {"d": TODAY + timedelta(days=20), "i": lid})
    client.post("/api/lines/pause", json={"line_ids": [lid]})
    r = client.post("/api/lines/resume", json={"line_ids": [lid]}).json()
    assert r == {"resumed": 1, "paused_others": 0, "conflicts": []}
    with db.connect() as conn:
        stage, nxt, paused = conn.execute(text("SELECT stage, next_review_on, paused_at FROM lines WHERE id = :i"), {"i": lid}).one()
    assert (stage, nxt, paused) == (5, TODAY, None)


def test_paused_branches_grouped(client, opening):
    add(client, opening, RUY)
    add(client, opening, ["e2e4", "e7e5", "g1f3", "d7d6", "d2d4"])
    add(client, opening, SICILIAN)
    through(client, opening, AFTER_E4_E5, "pause")
    b = client.get(f"/api/openings/{opening['id']}/paused").json()
    assert len(b) == 1
    assert (b[0]["lines"], b[0]["path"]) == (2, ["e4", "e5", "Nf3"])
    r = client.post("/api/lines/resume", json={"line_ids": b[0]["line_ids"]}).json()
    assert r["resumed"] == 2
    assert client.get(f"/api/openings/{opening['id']}/paused").json() == []


def test_resumed_lines_that_disagree_are_blocked(client, opening):
    add(client, opening, RUY)
    add(client, opening, ITALIAN)  # a conflict between themselves
    through(client, opening, AFTER_NF3_NC6, "pause")
    r = through(client, opening, AFTER_NF3_NC6, "resume", swap=True)
    assert r["resumed"] == 0 and len(r["conflicts"]) == 1
    r = through(client, opening, AFTER_NF3_NC6, "resume", force=True)
    assert r["resumed"] == 2 and len(r["conflicts"]) == 1


def test_conflicts_across_openings_and_swap(client, rep, opening):
    other = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Italian", "color": "white"}).json()
    add(client, opening, RUY)
    # A second move for White after 1.e4 e5 2.Nf3 Nc6, in another opening: a conflict
    res = add(client, other, ITALIAN)
    assert [c["path"] for c in res["conflicts"]] == [["e4", "e5", "Nf3", "Nc6"]]
    c = client.get(f"/api/repertoires/{rep['id']}/conflicts").json()
    assert len(c) == 1
    assert c[0]["color"] == "white"
    assert {m["san"]: [o["name"] for o in m["openings"]] for m in c[0]["moves"]} == {"Bb5": ["Open Games"], "Bc4": ["Italian"]}

    # Opponent alternatives never conflict
    add(client, opening, ["e2e4", "c7c5", "g1f3"])
    assert len(client.get(f"/api/repertoires/{rep['id']}/conflicts").json()) == 1

    # Pause the Italian; resuming it is blocked by the clash, unless swap or force
    through(client, other, START, "pause")
    assert client.get(f"/api/repertoires/{rep['id']}/conflicts").json() == []
    blocked = through(client, other, START, "resume")
    assert blocked["resumed"] == 0 and len(blocked["conflicts"]) == 1
    swapped = through(client, other, START, "resume", swap=True)
    assert (swapped["resumed"], swapped["paused_others"], swapped["conflicts"]) == (1, 1, [])
    ruy = lines(client, opening)[tuple(RUY)]
    assert ruy["paused"] is True  # the Ruy was paused in its place; 1.e4 c5 untouched
    assert lines(client, opening)[("e2e4", "c7c5", "g1f3")]["paused"] is False

    forced = client.post("/api/lines/resume", json={"line_ids": [ruy["id"]], "force": True}).json()
    assert forced["resumed"] == 1 and len(forced["conflicts"]) == 1


def test_keep_move_pauses_the_others(client, rep, opening):
    add(client, opening, RUY)
    add(client, opening, ITALIAN)
    c = client.get(f"/api/repertoires/{rep['id']}/conflicts").json()[0]
    r = client.post(
        f"/api/repertoires/{rep['id']}/conflicts/keep",
        json={"color": "white", "position_id": c["position_id"], "uci": "f1c4"},
    ).json()
    assert r == {"paused": 1}
    by = lines(client, opening)
    assert (by[tuple(RUY)]["paused"], by[tuple(ITALIAN)]["paused"]) == (True, False)
    assert client.get(f"/api/repertoires/{rep['id']}/conflicts").json() == []
    bad = client.post(
        f"/api/repertoires/{rep['id']}/conflicts/keep",
        json={"color": "white", "position_id": c["position_id"], "uci": "f1b5"},  # now paused
    )
    assert bad.status_code == 404


def test_other_colour_never_conflicts(client, rep, opening):
    black = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Black", "color": "black"}).json()
    add(client, opening, RUY)
    add(client, black, ITALIAN)  # same moves, but here they're White's replies (their moves)
    assert client.get(f"/api/repertoires/{rep['id']}/conflicts").json() == []


def test_adding_to_a_paused_line_says_so(client, opening):
    add(client, opening, RUY)
    through(client, opening, START, "pause")
    r = add(client, opening, RUY_A6)
    assert (r["status"], r["paused"], r["conflicts"]) == ("extended", True, [])
