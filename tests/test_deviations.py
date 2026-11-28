from datetime import date, timedelta

import pytest
from sqlalchemy import text

TODAY = date.today()
CARO = ["e2e4", "c7c6", "d2d4", "d7d5", "e4e5", "c8f5"]
CARO2 = ["e2e4", "c7c6", "d2d4", "d7d5", "b1c3", "d5e4"]


@pytest.fixture
def opening(client):
    rep = client.post("/api/repertoires", json={"name": "Main"}).json()
    o = client.post(f"/api/repertoires/{rep['id']}/openings", json={"name": "Caro", "color": "black"}).json()
    a = client.post(f"/api/openings/{o['id']}/lines", json={"moves": CARO}).json()["line_id"]
    b = client.post(f"/api/openings/{o['id']}/lines", json={"moves": CARO2}).json()["line_id"]
    client.post(f"/api/openings/{o['id']}/lines", json={"moves": ["e2e4", "c7c6"]})  # too short to play
    return o, a, b


def deviate(client, o, line, reply, loss, usual="c8f5", best="c8f5", moves=None):
    # 1.e4 c6 2.d4 d5 3.f3 (book: 3.e5; usual reply ...Bf5)
    return client.post(
        "/api/deviations",
        json={
            "opening_id": o["id"],
            "line_id": line,
            "moves": moves or ["e2e4", "c7c6", "d2d4", "d7d5", "f2f3"],
            "book_uci": "e4e5",
            "usual_uci": usual,
            "best_uci": best,
            "reply_uci": reply,
            "reply_loss": loss,
        },
    )


def test_session_has_lines_repertoire_and_due(client, opening):
    o, a, b = opening
    d = client.get(f"/api/openings/{o['id']}/deviation-drill", params={"count": 10}).json()
    assert sorted(g["id"] for g in d["games"]) == sorted([a, b])
    assert d["total_lines"] == 2
    start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"
    after_d5 = "rnbqkbnr/pp2pppp/2p5/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq -"
    assert d["theirs"][after_d5] == ["b1c3", "e4e5"]
    assert d["theirs"][start] == ["e2e4"]
    assert d["mine"]["rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq -"] == ["c7c6"]
    assert d["due"] == [] and d["explorer"] == {}
    assert len(client.get(f"/api/openings/{o['id']}/deviation-drill", params={"count": 1}).json()["games"]) == 1


def test_explorer_moves_from_the_cache(client, opening, db):
    o, *_ = opening
    after_d5 = "rnbqkbnr/pp2pppp/2p5/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq -"
    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO explorer_cache (key, source, data) VALUES (:k, 'masters', CAST(:d AS jsonb))"),
            {"k": after_d5, "d": '{"moves": [{"uci": "e4e5", "san": "e5", "white": 50, "draws": 30, "black": 20}, {"uci": "b1d2", "san": "Nd2", "white": 10, "draws": 5, "black": 5}, {"uci": "a2a3", "san": "a3", "white": 1, "draws": 0, "black": 0}]}'},
        )
    d = client.get(f"/api/openings/{o['id']}/deviation-drill").json()
    assert [m["uci"] for m in d["explorer"][after_d5]] == ["e4e5", "b1d2"]  # a3 is under 3%


@pytest.mark.parametrize(
    "reply,loss,verdict,scheduled",
    [("c8f5", 2.0, "lucky", False), ("e7e6", 1.0, "spotted", False), ("c8f5", 8.0, "autopilot", True), ("g7g5", 30.0, "wrong", True)],
)
def test_verdicts_and_misses_scheduled(client, opening, reply, loss, verdict, scheduled):
    o, a, _ = opening
    r = deviate(client, o, a, reply, loss)
    assert r.status_code == 201, r.text
    d = r.json()
    assert (d["verdict"], d["book_san"], d["usual_san"], d["sans"][-1]) == (verdict, "e5", "Bf5", "f3")
    assert d["next_review_on"] == ((TODAY + timedelta(days=1)).isoformat() if scheduled else None)


def test_facing_it_again_is_a_review(client, opening, db):
    o, a, _ = opening
    item = deviate(client, o, a, "c8f5", 8.0).json()  # autopilot: due tomorrow
    assert client.get(f"/api/openings/{o['id']}/deviation-drill").json()["due"] == []
    with db.begin() as conn:
        conn.execute(text("UPDATE deviation_items SET next_review_on = current_date"))
    (due,) = client.get(f"/api/openings/{o['id']}/deviation-drill").json()["due"]
    assert due["id"] == item["id"]
    r = client.post(f"/api/deviations/{item['id']}/reviews", json={"reply_uci": "e7e6", "reply_loss": 1.0}).json()
    assert (r["verdict"], r["streak"], r["reviews"], r["correct"]) == ("spotted", 1, 1, 1)
    assert r["next_review_on"] == (TODAY + timedelta(days=1)).isoformat()
    r = deviate(client, o, a, "g7g5", 30.0).json()  # met again in a game, missed: drops, due today
    assert (r["id"], r["times_faced"], r["verdict"], r["streak"], r["next_review_on"]) == (item["id"], 2, "wrong", 0, TODAY.isoformat())
    lst = client.get(f"/api/openings/{o['id']}/deviations").json()
    assert lst["due"] == 1 and len(lst["items"]) == 1


def test_remove_and_add(client, opening):
    o, a, _ = opening
    item = deviate(client, o, a, "c8f5", 8.0, best="e7e6").json()
    assert client.delete(f"/api/deviations/{item['id']}").status_code == 204
    assert client.get(f"/api/openings/{o['id']}/deviations").json() == {"items": [], "due": 0}
    item = deviate(client, o, a, "e7e6", 0.0, best="e7e6").json()  # faced again: back
    r = client.post(f"/api/deviations/{item['id']}/add", json={"uci": "e7e6"}).json()
    assert r["status"] == "created" and r["added_line_id"] and r["next_review_on"] is None
    lines = client.get(f"/api/openings/{o['id']}/lines").json()
    assert any(l["id"] == r["added_line_id"] for l in lines)
    assert client.post(f"/api/deviations/{item['id']}/add", json={"uci": "e7e5"}).status_code == 200  # legal too
    assert client.post(f"/api/deviations/{item['id']}/add", json={"uci": "e1e2"}).status_code == 422


def test_invalid_deviations(client, opening):
    o, a, _ = opening
    assert deviate(client, o, a, "c8f5", 1, moves=["e2e4", "c7c6", "d2d4", "d7d5"]).status_code == 422  # last move is mine
    assert deviate(client, o, a, "c8f5", 1, moves=["e2e4", "c7c6", "d2d4", "d7d5", "e4e5"]).status_code == 422  # the book move
    assert deviate(client, o, a, "a1a8", 1).status_code == 422  # illegal reply
    assert client.post("/api/deviations/999/reviews", json={"reply_uci": "e7e6", "reply_loss": 1}).status_code == 404
