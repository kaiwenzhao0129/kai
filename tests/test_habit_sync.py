"""Synthetic single-owner checks. Intentionally do not start the device lifespan."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from kai.backend import create_app
from kai.backend.auth import COOKIE_NAME, cookie_value
from kai.backend.habit_sync import PATH, Batch, exchange
from kai.config import load_config

TOKEN = "synthetic-test-fixture-abcdefghijklmnopqrstuvwxyz"
AUTH = {"Authorization": "Bearer " + TOKEN}
SITE = {
    "Origin": "http://testserver",
    "Sec-Fetch-Site": "same-origin",
    "X-Kai-Habits": "1",
}


def client(path, secured=True):
    env = {"KAI_DATA_DIR": str(path)}
    if secured:
        env["KAI_AUTH_TOKEN"] = TOKEN
    return TestClient(create_app(load_config(environ=env)))


def payload(epoch, writer, count, index=0):
    counts = [0] * 30
    counts[index] = count
    return dict(
        op="sync",
        epoch=epoch,
        writer=writer * 32,
        days=[[int(time.time() // 86400), *counts]],
    )


def test_auth_required_even_in_open_development_mode(tmp_path):
    assert client(tmp_path, False).post(PATH, json={"op": "join"}).status_code == 404
    c = client(tmp_path)
    assert c.post(PATH, json={"op": "join"}).status_code == 401
    c.cookies.set(COOKIE_NAME, cookie_value(TOKEN))
    for headers in [
        {},
        dict(SITE, Origin="https://elsewhere.invalid"),
        dict(SITE, **{"Sec-Fetch-Site": "cross-site"}),
        {"Authorization": "Bearer incorrect"},
    ]:
        assert c.post(PATH, json={"op": "join"}, headers=headers).status_code == 403
    r = c.post(PATH, json={"op": "join"}, headers=SITE)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert (
        c.post("/memory/store", json={"content": "fixture"}, headers=SITE).status_code
        == 401
    )


def test_two_browsers_and_bridge_merge_retry_and_reset(tmp_path):
    c = client(tmp_path)

    def send(batch):
        r = c.post(PATH, json=batch, headers=AUTH)
        assert r.status_code == 200, r.text
        return r.json()

    epoch = send({"op": "join"})["epoch"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                send,
                [
                    payload(epoch, "a", 1),
                    payload(epoch, "b", 1),
                    payload(epoch, "c", 1, 1),
                ],
            )
        )
    for count in (2, 2, 1, 2, 2):
        assert send(payload(epoch, "a", count))["scores"][:2] == [9, 3]
    assert send(payload(epoch, "b", 4))["scores"][0] == 12
    assert send(dict(op="reset", epoch=epoch, writer="b" * 32)) == {
        "disconnected": True
    }
    assert send(payload(epoch, "a", 4)) == {"disconnected": True}
    skewed = payload(epoch, "a", 1)
    skewed["days"][0][0] += 1
    assert send(skewed) == {"disconnected": True}
    fresh = send({"op": "join"})
    skewed["epoch"] = fresh["epoch"]
    assert c.post(PATH, json=skewed, headers=AUTH).status_code == 400
    assert fresh["epoch"] != epoch and not any(fresh["scores"])


@pytest.mark.parametrize("bad", [-1, 5, True, 1.5, "2", None])
def test_schema_does_not_accept_free_text_or_bad_counters(tmp_path, bad):
    c = client(tmp_path)
    msg = payload("f" * 32, "b", bad)
    for body in [
        msg,
        {"op": "join", "text": "fixture"},
        {"op": "sync", "writer": "a" * 32},
    ]:
        assert c.post(PATH, json=body, headers=AUTH).status_code == 400
    assert (
        c.post(PATH, json={"op": "join", "extra": "x" * 1600}, headers=AUTH).status_code
        == 413
    )


def test_daily_merge_is_order_independent_and_expires(tmp_path):
    today = 21000
    minute = today * 1440
    join = Batch(op="join")
    for reverse in (False, True):
        path = tmp_path / f"order-{reverse}.sqlite"
        epoch = exchange(path, join, minute)["epoch"]
        rows = [[today - 1, 1, *([0] * 29)], [today, 1, *([0] * 29)]]
        data = Batch(
            op="sync",
            writer="c" * 32,
            epoch=epoch,
            days=rows[::-1] if reverse else rows,
        )
        assert exchange(path, data, minute)["scores"][0] == 5
        assert exchange(path, join, minute + 1440)["scores"][0] == 4
        assert not any(exchange(path, join, minute + 14 * 1440)["scores"])
