"""Flask pages and the simulation API."""

import pytest

from sysdesign.app import create_app


@pytest.fixture()
def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_index_page_loads(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"System Design Simulator" in res.data
    assert b"Yemek Scan lunch rush" in res.data


def test_concepts_page_lists_all_fourteen(client):
    res = client.get("/concepts")
    assert res.status_code == 200
    for name in (b"Scalability", b"Load Balancing", b"Caching",
                 b"Message Queue", b"CDN", b"Microservices"):
        assert name in res.data


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_state_endpoint_shape(client):
    client.post("/api/sim/step", json={"seconds": 2})
    state = client.get("/api/sim/state").get_json()
    for key in ("now", "config", "metrics", "servers", "cache",
                "shards", "queue", "history", "running", "speed"):
        assert key in state
    assert state["now"] >= 2


def test_step_advances_simulation(client):
    before = client.get("/api/sim/state").get_json()["now"]
    after = client.post("/api/sim/step",
                        json={"seconds": 5}).get_json()["now"]
    assert after >= before + 5


def test_pause_and_play(client):
    assert client.post("/api/sim/pause", json={}).get_json()["running"] is False
    assert client.post("/api/sim/play", json={}).get_json()["running"] is True


def test_speed_is_clamped(client):
    res = client.post("/api/sim/speed", json={"speed": 999})
    assert res.get_json()["speed"] == 10.0


def test_config_update_applies_live(client):
    res = client.post("/api/sim/config", json={"server_count": 6,
                                               "lb_strategy": "sticky"})
    body = res.get_json()
    assert body["applied"]["server_count"] == 6
    state = client.get("/api/sim/state").get_json()
    assert state["config"]["lb_strategy"] == "sticky"
    alive = [s for s in state["servers"] if s["alive"]]
    assert len(alive) == 6


def test_scenario_load_and_unknown_scenario(client):
    res = client.post("/api/sim/scenario/lunch_rush", json={})
    body = res.get_json()
    assert body["scenario"]["title"] == "Yemek Scan lunch rush"
    assert body["state"]["scenario"] == "lunch_rush"
    assert client.post("/api/sim/scenario/nope", json={}).status_code == 404


def test_scenarios_and_concepts_api(client):
    scenarios = client.get("/api/scenarios").get_json()["scenarios"]
    assert len(scenarios) == 9
    concepts = client.get("/api/concepts").get_json()["concepts"]
    assert len(concepts) == 14


def test_kill_and_revive_server_via_api(client):
    client.post("/api/sim/step", json={"seconds": 2})
    res = client.post("/api/sim/kill-server", json={})
    assert res.get_json()["ok"] is True
    state = res.get_json()["state"]
    assert any(not s["alive"] for s in state["servers"])
    res = client.post("/api/sim/revive-server", json={})
    assert res.get_json()["ok"] is True
    assert all(s["alive"] for s in res.get_json()["state"]["servers"])


def test_kill_and_revive_primary_via_api(client):
    res = client.post("/api/sim/kill-primary", json={})
    assert res.get_json()["ok"] is True
    assert res.get_json()["state"]["shards"][0]["primary"]["alive"] is False
    res = client.post("/api/sim/revive-primary", json={})
    assert res.get_json()["ok"] is True
    assert res.get_json()["state"]["shards"][0]["primary"]["alive"] is True


def test_expire_hot_keys_via_api(client):
    client.post("/api/sim/step", json={"seconds": 5})
    res = client.post("/api/sim/expire-hot-keys", json={})
    assert res.status_code == 200
    assert "expired" in res.get_json()


def test_reset_restores_defaults(client):
    client.post("/api/sim/scenario/hot_shard", json={})
    state = client.post("/api/sim/reset", json={}).get_json()
    assert state["scenario"] is None
    assert state["config"]["shard_count"] == 1
    assert state["now"] < 1
