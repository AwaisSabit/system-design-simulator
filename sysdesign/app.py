"""Flask web UI and JSON API for the system design simulator.

The browser polls /api/sim/state a few times a second. Each poll
advances the simulation by the real time since the last poll times
the chosen speed, so what you watch is the engine actually running.
Controls POST back to the API and take effect live.
"""

from __future__ import annotations

import threading
import time

from flask import Flask, jsonify, render_template, request

from .concepts import CONCEPTS
from .config import SimConfig
from .engine import Simulation
from .scenarios import SCENARIOS, all_public_info, load_scenario

MAX_ADVANCE_PER_POLL_S = 5.0   # sim-seconds; avoids spiral after a stall


class SimRunner:
    """Owns the one simulation instance and its play state."""

    def __init__(self):
        self.sim = Simulation()
        self.running = True
        self.speed = 1.0
        self.scenario: str | None = None
        self._last_poll = time.monotonic()
        self.lock = threading.Lock()

    def advance_to_now(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_poll
        self._last_poll = now
        if self.running and elapsed > 0:
            self.sim.advance(min(elapsed * self.speed,
                                 MAX_ADVANCE_PER_POLL_S))

    def snapshot(self) -> dict:
        state = self.sim.state()
        state["running"] = self.running
        state["speed"] = self.speed
        state["scenario"] = self.scenario
        return state


def create_app() -> Flask:
    app = Flask(__name__)
    runner = SimRunner()
    app.extensions["sim_runner"] = runner

    # ---------------- pages ----------------
    @app.get("/")
    def index():
        return render_template("index.html", scenarios=all_public_info())

    @app.get("/concepts")
    def concepts():
        return render_template("concepts.html", concepts=CONCEPTS)

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    # ---------------- simulation API ----------------
    @app.get("/api/sim/state")
    def sim_state():
        with runner.lock:
            runner.advance_to_now()
            return jsonify(runner.snapshot())

    @app.post("/api/sim/play")
    def sim_play():
        with runner.lock:
            runner.running = True
            runner._last_poll = time.monotonic()
            return jsonify({"running": True})

    @app.post("/api/sim/pause")
    def sim_pause():
        with runner.lock:
            runner.advance_to_now()
            runner.running = False
            return jsonify({"running": False})

    @app.post("/api/sim/step")
    def sim_step():
        body = request.get_json(silent=True) or {}
        seconds = float(body.get("seconds", 1.0))
        seconds = max(0.05, min(seconds, 60.0))
        with runner.lock:
            runner.sim.advance(seconds)
            runner._last_poll = time.monotonic()
            return jsonify(runner.snapshot())

    @app.post("/api/sim/speed")
    def sim_speed():
        body = request.get_json(silent=True) or {}
        with runner.lock:
            runner.advance_to_now()
            runner.speed = max(0.1, min(float(body.get("speed", 1.0)), 10.0))
            return jsonify({"speed": runner.speed})

    @app.post("/api/sim/reset")
    def sim_reset():
        with runner.lock:
            runner.sim.reset(SimConfig())
            runner.scenario = None
            runner._last_poll = time.monotonic()
            return jsonify(runner.snapshot())

    @app.post("/api/sim/config")
    def sim_config():
        body = request.get_json(silent=True) or {}
        with runner.lock:
            runner.advance_to_now()
            applied = runner.sim.update_config(body)
            return jsonify({"applied": applied,
                            "config": runner.sim.config.to_dict()})

    @app.post("/api/sim/scenario/<name>")
    def sim_scenario(name: str):
        if name not in SCENARIOS:
            return jsonify({"error": f"unknown scenario: {name}"}), 404
        with runner.lock:
            info = load_scenario(runner.sim, name)
            runner.scenario = name
            runner.running = True
            runner._last_poll = time.monotonic()
            return jsonify({"scenario": info, "state": runner.snapshot()})

    @app.get("/api/scenarios")
    def api_scenarios():
        return jsonify({"scenarios": all_public_info()})

    @app.get("/api/concepts")
    def api_concepts():
        return jsonify({"concepts": CONCEPTS})

    # ---------------- failure injection ----------------
    @app.post("/api/sim/kill-server")
    def kill_server():
        body = request.get_json(silent=True) or {}
        with runner.lock:
            runner.advance_to_now()
            ok = runner.sim.kill_server(body.get("server_id"))
            return jsonify({"ok": ok, "state": runner.snapshot()})

    @app.post("/api/sim/revive-server")
    def revive_server():
        body = request.get_json(silent=True) or {}
        with runner.lock:
            runner.advance_to_now()
            ok = runner.sim.revive_server(body.get("server_id"))
            return jsonify({"ok": ok, "state": runner.snapshot()})

    @app.post("/api/sim/kill-primary")
    def kill_primary():
        body = request.get_json(silent=True) or {}
        with runner.lock:
            runner.advance_to_now()
            ok = runner.sim.kill_primary(int(body.get("shard_id", 0)))
            return jsonify({"ok": ok, "state": runner.snapshot()})

    @app.post("/api/sim/revive-primary")
    def revive_primary():
        body = request.get_json(silent=True) or {}
        with runner.lock:
            runner.advance_to_now()
            ok = runner.sim.revive_primary(int(body.get("shard_id", 0)))
            return jsonify({"ok": ok, "state": runner.snapshot()})

    @app.post("/api/sim/expire-hot-keys")
    def expire_hot_keys():
        with runner.lock:
            runner.advance_to_now()
            expired = runner.sim.expire_hot_keys()
            return jsonify({"expired": expired, "state": runner.snapshot()})

    return app


app = create_app()

if __name__ == "__main__":  # pragma: no cover
    app.run(host="127.0.0.1", port=5000, debug=False)
