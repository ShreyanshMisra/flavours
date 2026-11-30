"""
Neo4j parity tests: every endpoint must answer identically from Neo4j and
from the bundled snapshot.

The snapshot backend is what most tests exercise; this is what proves the
Cypher matches it. Runs only when a Neo4j loaded by `python etl/load.py` is
available (CI starts one as a service container):

    NEO4J_TEST_URI=bolt://localhost:7687 NEO4J_TEST_PASSWORD=... pytest tests/test_neo4j_parity.py
"""

import os

import pytest
from fastapi.testclient import TestClient

from main import app
from services import datastore as ds
from services import neo4j_service
from services.neo4j_service import get_db

URI = os.getenv("NEO4J_TEST_URI")

pytestmark = pytest.mark.skipif(not URI, reason="set NEO4J_TEST_URI to run against a real Neo4j")

PATHS = [
    "/ingredients/basil",
    "/ingredients/basil/compounds",
    "/ingredients/basil/pairings?limit=30",
    "/ingredients/garlic/pairings?min_score=0.3",
    "/ingredients/marshmallow/pairings",
    "/ingredients/basil/compare/oregano",
    "/ingredients/basil/compare/marshmallow",
    "/ingredients/basil/compare/basil",
    "/ingredients?category=herb&limit=200",
    "/explore/graph?center=basil&limit=20",
    "/explore/graph?center=lemon&min_score=0.3&limit=10",
    "/explore/graph?center=marshmallow",
    "/explore/surprise?limit=15",
    "/explore/stats",
    "/explore/categories",
    "/compounds/6549",
    "/compounds/6549/ingredients?limit=500",
    "/explore/bridge?ids=basil,strawberry",
    "/explore/bridge?ids=coffee,strawberry,cheese&limit=5",
    "/explore/bridge?ids=salmon,lemon",
    "/explore/path?source=basil&target=strawberry",
    "/explore/path?source=salmon&target=chocolate",
    "/explore/path?source=coffee&target=oyster",
    "/explore/surprise",
    "/explore/surprise?seed=42&limit=10",
    "/explore/bridge?ids=basil,nope",
    "/explore/path?source=basil&target=nope",
    "/ingredients/nope",
    "/ingredients/nope/compounds",
    "/ingredients/nope/pairings",
    "/ingredients/basil/compare/nope",
    "/explore/graph?center=nope",
    "/compounds/nope/ingredients",
]


@pytest.fixture(scope="module")
def stores():
    mp = pytest.MonkeyPatch()
    mp.setattr(neo4j_service, "NEO4J_URI", URI)
    mp.setattr(neo4j_service, "NEO4J_USER", os.getenv("NEO4J_TEST_USER", "neo4j"))
    mp.setattr(neo4j_service, "NEO4J_PASSWORD", os.getenv("NEO4J_TEST_PASSWORD", "testpassword123"))
    mp.setattr(neo4j_service, "NEO4J_DATABASE", os.getenv("NEO4J_TEST_DATABASE") or None)

    neo4j = ds.Datastore(backend="neo4j")
    assert neo4j.probe() == ds.CONNECTED, "Neo4j is not loaded with the current data"
    memory = ds.Datastore(backend="memory")
    yield neo4j, memory

    neo4j.close()
    mp.undo()


def fetch(store, path):
    app.dependency_overrides[get_db] = lambda: store
    try:
        response = TestClient(app).get(path)
    finally:
        app.dependency_overrides.clear()
    body = response.json()
    if isinstance(body, dict) and body.get("links") and "source" in body["links"][0]:
        # Link order within a graph is irrelevant (path steps are ordered)
        body["links"].sort(key=lambda link: (link["source"], link["target"]))
    return response.status_code, body


@pytest.mark.parametrize("path", PATHS)
def test_neo4j_matches_snapshot(stores, path):
    neo4j, memory = stores
    assert fetch(neo4j, path) == fetch(memory, path)


def test_queries_are_served_from_cache(stores):
    neo4j, _ = stores
    fetch(neo4j, "/ingredients/basil/pairings?limit=7")
    hits = neo4j.cache.hits
    fetch(neo4j, "/ingredients/basil/pairings?limit=7")
    assert neo4j.cache.hits == hits + 1
