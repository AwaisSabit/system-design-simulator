"""Load balancer strategies and server pool behaviour."""

import random
from collections import Counter

from sysdesign.config import SimConfig
from sysdesign.engine import Simulation
from sysdesign.loadbalancer import LoadBalancer, Server


def make_servers(n=3, capacity=8):
    return [Server(capacity) for _ in range(n)]


def test_round_robin_spreads_evenly():
    servers = make_servers(3)
    lb = LoadBalancer("round_robin")
    rng = random.Random(1)
    picks = Counter(lb.choose(servers, client_id=0, rng=rng).id
                    for _ in range(300))
    assert set(picks.values()) == {100}


def test_round_robin_skips_dead_servers():
    servers = make_servers(3)
    servers[1].alive = False
    lb = LoadBalancer("round_robin")
    rng = random.Random(1)
    picks = {lb.choose(servers, 0, rng).id for _ in range(50)}
    assert servers[1].id not in picks
    assert len(picks) == 2


def test_no_alive_servers_returns_none():
    servers = make_servers(2)
    for s in servers:
        s.alive = False
    lb = LoadBalancer("round_robin")
    assert lb.choose(servers, 0, random.Random(1)) is None


def test_least_connections_picks_emptiest():
    servers = make_servers(3)
    servers[0].active.update({object(), object(), object()})
    servers[1].active.update({object()})
    lb = LoadBalancer("least_connections")
    assert lb.choose(servers, 0, random.Random(1)) is servers[2]


def test_least_connections_counts_queue():
    servers = make_servers(2)
    servers[0].queue.extend([object(), object()])
    lb = LoadBalancer("least_connections")
    assert lb.choose(servers, 0, random.Random(1)) is servers[1]


def test_random_is_roughly_even_when_seeded():
    servers = make_servers(4)
    lb = LoadBalancer("random")
    rng = random.Random(7)
    picks = Counter(lb.choose(servers, 0, rng).id for _ in range(4000))
    for count in picks.values():
        assert 850 < count < 1150


def test_sticky_pins_client_to_one_server():
    servers = make_servers(3)
    lb = LoadBalancer("sticky")
    rng = random.Random(1)
    first = lb.choose(servers, client_id=5, rng=rng)
    for _ in range(20):
        assert lb.choose(servers, client_id=5, rng=rng) is first


def test_sticky_remaps_when_pinned_server_dies():
    servers = make_servers(3)
    lb = LoadBalancer("sticky")
    rng = random.Random(1)
    pinned = lb.choose(servers, client_id=5, rng=rng)
    pinned.alive = False
    replacement = lb.choose(servers, client_id=5, rng=rng)
    assert replacement is not pinned
    assert replacement.alive


def test_draining_server_gets_no_new_requests():
    servers = make_servers(2)
    servers[0].draining = True
    lb = LoadBalancer("round_robin")
    rng = random.Random(1)
    picks = {lb.choose(servers, 0, rng).id for _ in range(20)}
    assert picks == {servers[1].id}


def test_server_load_fraction():
    server = Server(capacity=4)
    server.active.update({object(), object()})
    assert server.load == 0.5
    assert server.busy == 2


def test_scale_up_adds_servers_live():
    sim = Simulation(SimConfig(server_count=2))
    sim.advance(2)
    sim.update_config({"server_count": 5})
    alive = [s for s in sim.servers if s.alive and not s.draining]
    assert len(alive) == 5


def test_scale_down_drains_then_removes():
    sim = Simulation(SimConfig(server_count=4, request_rate=200))
    sim.advance(3)
    sim.update_config({"server_count": 2})
    sim.advance(5)
    alive = [s for s in sim.servers if s.alive and not s.draining]
    assert len(alive) == 2
    assert len(sim.servers) == 2  # drained servers removed


def test_more_servers_reduce_errors_under_load():
    config = SimConfig(request_rate=900, server_count=1)
    small = Simulation(config)
    small.advance(12)
    big = Simulation(SimConfig(request_rate=900, server_count=6))
    big.advance(12)
    assert small.state()["metrics"]["error_rate"] > 0.3
    assert big.state()["metrics"]["error_rate"] < 0.05
