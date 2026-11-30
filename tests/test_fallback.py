"""
Tests for the bundled snapshot backend and the Neo4j -> snapshot fallback.
"""

import time
from itertools import pairwise

import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from main import app
from services import datastore as ds
from services.memory_store import InMemoryStore
from services.neo4j_service import IngredientQueries


@pytest.fixture(scope="module")
def store():
    return InMemoryStore()


@pytest.fixture(scope="module")
def client():
    # DATA_BACKEND=memory (see conftest), so this hits the real snapshot
    with TestClient(app) as c:
        yield c


# --- Snapshot served through the real API ------------------------------------

class TestSnapshotApi:

    def test_health_is_instant_and_reports_snapshot(self, client):
        started = time.perf_counter()
        response = client.get("/health")
        assert time.perf_counter() - started < 1
        assert response.status_code == 200
        assert response.json()["database"] == "snapshot"

    def test_stats_match_dataset(self, client):
        stats = client.get("/explore/stats").json()
        assert stats["ingredients"] == 935
        assert stats["compounds"] == 1788

    def test_search(self, client):
        results = client.get("/ingredients?search=basil").json()
        assert results[0]["id"] == "basil"

    def test_pairings_sorted_and_filtered(self, client):
        pairings = client.get("/ingredients/basil/pairings?min_score=0.2&limit=15").json()
        scores = [p["score"] for p in pairings]
        assert scores == sorted(scores, reverse=True)
        assert all(s >= 0.2 for s in scores)
        assert pairings[0]["id"] == "oregano"

    def test_compounds_ordered_by_distinctiveness(self, client):
        compounds = client.get("/ingredients/basil/compounds").json()
        counts = [c["ingredient_count"] for c in compounds]
        assert counts == sorted(counts)
        assert all("concentration" not in c for c in compounds)

    def test_compare(self, client):
        data = client.get("/ingredients/basil/compare/oregano").json()
        assert data["shared_count"] > 100
        assert data["pairing_score"] == pytest.approx(0.4592)

    def test_graph(self, client):
        data = client.get("/explore/graph?center=basil&limit=10").json()
        assert data["nodes"][0]["id"] == "basil"
        assert len(data["nodes"]) == 11

    def test_surprise_pairings_cross_categories(self, client):
        for p in client.get("/explore/surprise?limit=10").json():
            assert p["ingredient_1"]["category"] != p["ingredient_2"]["category"]

    def test_random_respects_min_pairings(self, client, store):
        for _ in range(10):
            ing = client.get("/explore/random?min_pairings=10").json()
            assert len(store.adjacency.get(ing["id"], ())) >= 10

    def test_random_can_exclude_generic_profiles(self, client):
        for _ in range(10):
            ing = client.get("/explore/random?min_pairings=15&include_generic=false").json()
            assert ing["generic_profile"] is False

    def test_unknown_ingredient_404(self, client):
        assert client.get("/ingredients/not-a-food").status_code == 404


# --- Fallback routing ----------------------------------------------------------

class DownNeo4j:
    def __init__(self):
        self.calls = 0

    def execute_query(self, query, parameters=None):
        self.calls += 1
        raise ServiceUnavailable("Aura is paused")

    execute_single = execute_query

    def close(self):
        pass


class StaleNeo4j(DownNeo4j):
    def execute_single(self, query, parameters=None):
        return {"compounds": 1788, "annotated": 0}


def make_datastore(neo4j, state):
    store = ds.Datastore(backend="memory")
    store.neo4j = neo4j
    store.neo4j_state = state
    return store


def test_connectivity_error_falls_back_to_snapshot():
    neo4j = DownNeo4j()
    store = make_datastore(neo4j, ds.CONNECTED)

    row = store.execute_single(IngredientQueries.GET_INGREDIENT, {"id": "basil"})

    assert row["name"] == "Basil"
    assert neo4j.calls == 1
    assert store.neo4j_state == ds.UNREACHABLE
    assert store.status()["backend"] == "snapshot"


def test_requests_skip_neo4j_while_it_is_down():
    neo4j = DownNeo4j()
    store = make_datastore(neo4j, ds.UNREACHABLE)
    store._last_probe = time.monotonic()  # recently probed: no re-probe yet

    store.execute_single(IngredientQueries.GET_INGREDIENT, {"id": "basil"})
    assert neo4j.calls == 0


def test_stale_neo4j_data_is_not_served():
    store = make_datastore(StaleNeo4j(), ds.CHECKING)
    assert store.probe() == ds.STALE
    assert store.status()["backend"] == "snapshot"


def test_unreachable_probe():
    store = make_datastore(DownNeo4j(), ds.CHECKING)
    assert store.probe() == ds.UNREACHABLE


def test_probe_is_debounced():
    neo4j = DownNeo4j()
    store = make_datastore(neo4j, ds.CHECKING)
    store.probe()
    calls = neo4j.calls
    store.probe(min_interval=30)  # within 30s: cached, no new query
    assert neo4j.calls == calls


class CountingNeo4j(DownNeo4j):
    def execute_single(self, query, parameters=None):
        self.calls += 1
        return {"id": "basil", "name": "Basil", "category": "herb"}


def test_neo4j_results_are_cached():
    neo4j = CountingNeo4j()
    store = make_datastore(neo4j, ds.CONNECTED)
    for _ in range(3):
        store.execute_single(IngredientQueries.GET_INGREDIENT, {"id": "basil"})
    assert neo4j.calls == 1


def test_random_ingredient_is_never_cached():
    from services.neo4j_service import ExploreQueries

    neo4j = CountingNeo4j()
    store = make_datastore(neo4j, ds.CONNECTED)
    for _ in range(3):
        store.execute_single(ExploreQueries.RANDOM_INGREDIENT, {})
    assert neo4j.calls == 3


def test_cache_expires():
    cache = ds.QueryCache(maxsize=10, ttl=0.01)
    cache.set("k", "v")
    assert cache.get("k")[1] == "v"
    time.sleep(0.02)
    assert cache.get("k") is None


def test_cache_evicts_least_recently_used():
    cache = ds.QueryCache(maxsize=2, ttl=60)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.get("a")
    cache.set("c", 3)
    assert cache.get("b") is None
    assert cache.get("a")[1] == 1


# --- Flavour bridge, chemical path, surprise (snapshot) ----------------------

class TestDiscoveryFeatures:

    def test_bridge_finds_ingredients_pairing_with_all_inputs(self, client):
        bridges = client.get("/explore/bridge?ids=basil,strawberry&limit=5").json()
        assert bridges[0]["ingredient"]["id"] == "orange"
        for b in bridges:
            assert {link["id"] for link in b["links"]} == {"basil", "strawberry"}
            assert all(link["score"] >= 0.1 and link["shared"] >= 3 for link in b["links"])
            scores = [link["score"] for link in b["links"]]
            assert min(scores) <= b["bridge_score"] <= max(scores)  # geometric mean
            assert not b["ingredient"]["generic_profile"]

    def test_bridge_live_scores_match_stored_pairings(self, client, store):
        bridge = client.get("/explore/bridge?ids=basil,strawberry&limit=1").json()[0]
        stored = store.pair_lookup[frozenset(("basil", "orange"))][2]
        basil = next(link for link in bridge["links"] if link["id"] == "basil")
        assert basil["score"] == pytest.approx(stored, abs=1e-3)

    def test_bridge_with_three_inputs(self, client):
        bridges = client.get("/explore/bridge?ids=coffee,strawberry,cheese&limit=3").json()
        assert bridges and all(len(b["links"]) == 3 for b in bridges)

    def test_path_is_shortest_with_strongest_weakest_link(self, client, store):
        data = client.get("/explore/path?source=basil&target=strawberry").json()
        ids = [n["id"] for n in data["nodes"]]
        assert ids[0] == "basil" and ids[-1] == "strawberry"
        assert len(ids) == 4  # no direct pairing, no 2-hop chain
        for (a, b), step in zip(pairwise(ids), data["links"], strict=True):
            assert store.pair_lookup[frozenset((a, b))][2] == step["score"]

    def test_surprise_pairings_are_cross_category_and_distinct(self, client):
        data = client.get("/explore/surprise?limit=10&seed=1").json()
        seen = set()
        for p in data:
            a, b = p["ingredient_1"], p["ingredient_2"]
            assert a["category"] != b["category"]
            assert not ({a["id"], b["id"]} & seen)
            seen |= {a["id"], b["id"]}
