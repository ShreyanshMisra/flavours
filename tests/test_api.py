"""
API Endpoint Tests

Tests for FastAPI endpoints against an in-memory fake of the Neo4j
service, so they run (and can fail meaningfully) without a database.
"""

import pytest
from fastapi.testclient import TestClient

import main
from main import app
from services.neo4j_service import (
    CompoundQueries,
    ExploreQueries,
    IngredientQueries,
    get_db,
)

# --- Fixture data -----------------------------------------------------------

INGREDIENTS = {
    "basil": {"id": "basil", "name": "Basil", "category": "herb",
              "subcategory": "", "aliases": ["sweet basil"]},
    "tomato": {"id": "tomato", "name": "Tomato", "category": "fruit",
               "subcategory": "", "aliases": []},
    "garlic": {"id": "garlic", "name": "Garlic", "category": "herb",
               "subcategory": "", "aliases": []},
}

PAIRINGS = {
    "basil": [
        {"id": "tomato", "name": "Tomato", "category": "fruit", "score": 0.9,
         "shared_compounds": 5, "key_compounds": ["Linalool"],
         "explanation": "Excellent pairing"},
        {"id": "garlic", "name": "Garlic", "category": "herb", "score": 0.7,
         "shared_compounds": 3, "key_compounds": ["Eugenol"],
         "explanation": "Strong pairing"},
    ],
}

COMPOUNDS = {
    "linalool": {"id": "linalool", "name": "Linalool", "common_name": "linalool",
                 "odor_description": "floral", "odor_notes": ["floral"],
                 "taste_profiles": ["sweet"]},
}

GRAPH_NEIGHBORS = [
    {"id": "tomato", "name": "Tomato", "category": "fruit", "score": 0.9},
    {"id": "garlic", "name": "Garlic", "category": "herb", "score": 0.7},
]

GRAPH_NEIGHBOR_LINKS = [
    {"source": "garlic", "target": "tomato", "score": 0.6},
]

STATS = {"ingredients": 3, "compounds": 1, "contains": 10, "pairings": 2}


# --- Fake Neo4j service -----------------------------------------------------

class FakeNeo4jService:
    """In-memory stand-in for the datastore, dispatching on query constants.

    Mirrors the Cypher result shapes: one row per endpoint, None when the
    anchoring ingredient/compound doesn't exist.
    """

    def __init__(self):
        self.calls = []

    def verify_connectivity(self):
        return True

    def execute_query(self, query, parameters=None):
        p = parameters or {}
        self.calls.append((query, p))

        if query is IngredientQueries.LIST_INGREDIENTS:
            rows = [i for i in INGREDIENTS.values()
                    if p.get("category") in (None, i["category"])]
            return rows[p["skip"]:p["skip"] + p["limit"]]

        if query is IngredientQueries.SEARCH_INGREDIENTS:
            term = p["search"].lower()
            return [dict(i, score=1.0) for i in INGREDIENTS.values()
                    if term in i["name"].lower()]

        if query is ExploreQueries.GET_CATEGORIES:
            return [{"id": "herb", "name": "herb", "count": 2},
                    {"id": "fruit", "name": "fruit", "count": 1}]

        if query is ExploreQueries.SURPRISE_POOL:
            def row(a, b, score):
                return {"id1": a["id"], "name1": a["name"], "category1": a["category"],
                        "id2": b["id"], "name2": b["name"], "category2": b["category"],
                        "score": score, "key_compounds": ["Linalool"],
                        "explanation": "Excellent pairing"}
            return [row(INGREDIENTS["basil"], INGREDIENTS["tomato"], 0.9),
                    row(INGREDIENTS["tomato"], INGREDIENTS["garlic"], 0.8),
                    row(INGREDIENTS["basil"], INGREDIENTS["garlic"], 0.7)]

        if query is ExploreQueries.FLAVOUR_BRIDGE:
            if any(i not in INGREDIENTS for i in p["ids"]):
                return []
            return [{"ingredient": INGREDIENTS["garlic"], "bridge_score": 0.21234,
                     "links": [{"id": i, "name": INGREDIENTS[i]["name"], "score": 0.2, "shared": 9}
                               for i in p["ids"]],
                     "common_compounds": ["Linalool"]}]

        raise AssertionError(f"Unexpected query: {query}")

    def execute_single(self, query, parameters=None):
        p = parameters or {}
        self.calls.append((query, p))

        if query is IngredientQueries.GET_INGREDIENT:
            return INGREDIENTS.get(p["id"])

        if query is IngredientQueries.GET_PAIRINGS:
            if p["id"] not in INGREDIENTS:
                return None
            rows = [pr for pr in PAIRINGS.get(p["id"], []) if pr["score"] >= p["min_score"]]
            return {"ingredient_id": p["id"], "pairings": rows[:p["limit"]]}

        if query is IngredientQueries.GET_INGREDIENT_COMPOUNDS:
            if p["id"] not in INGREDIENTS:
                return None
            return {"ingredient_id": p["id"], "compounds": [
                {"id": "linalool", "name": "Linalool", "common_name": "",
                 "odor_description": "floral", "odor_notes": ["floral"],
                 "ingredient_count": 12}]}

        if query is IngredientQueries.COMPARE_INGREDIENTS:
            a, b = INGREDIENTS.get(p["id1"]), INGREDIENTS.get(p["id2"])
            if not a or not b:
                return None
            return {
                "ingredient_1": a, "ingredient_2": b,
                "pairing_score": 0.9, "explanation": "Excellent pairing",
                "shared_compounds": [{"id": "linalool", "name": "Linalool",
                                      "common_name": "", "odor_description": "floral",
                                      "odor_notes": ["floral"], "ingredient_count": 12}],
            }

        if query is CompoundQueries.GET_COMPOUND:
            return COMPOUNDS.get(p["id"])

        if query is CompoundQueries.GET_COMPOUND_INGREDIENTS:
            if p["id"] not in COMPOUNDS:
                return None
            return {"compound_id": p["id"], "ingredients": [INGREDIENTS["basil"]]}

        if query is ExploreQueries.EXPLORE_GRAPH:
            if p["center"] not in INGREDIENTS:
                return None
            c = INGREDIENTS[p["center"]]
            basil = p["center"] == "basil"
            return {
                "center": {"id": c["id"], "name": c["name"], "category": c["category"]},
                "neighbors": GRAPH_NEIGHBORS if basil else [],
                "links": GRAPH_NEIGHBOR_LINKS if basil else [],
            }

        if query is ExploreQueries.CHEMICAL_PATH:
            if p["source"] not in INGREDIENTS or p["target"] not in INGREDIENTS:
                return None
            nodes = [INGREDIENTS[p["source"]], INGREDIENTS["garlic"], INGREDIENTS[p["target"]]]
            return {"nodes": [{k: n[k] for k in ("id", "name", "category")} for n in nodes],
                    "links": [{"score": 0.3, "key_compounds": ["Eugenol"]},
                              {"score": 0.25, "key_compounds": []}]}

        if query is ExploreQueries.GET_STATS:
            return STATS

        if query is ExploreQueries.RANDOM_INGREDIENT:
            return INGREDIENTS["basil"]

        raise AssertionError(f"Unexpected query: {query}")


@pytest.fixture
def fake_db():
    fake = FakeNeo4jService()
    app.dependency_overrides[get_db] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(fake_db):
    return TestClient(app)


# --- Root and health --------------------------------------------------------

class TestRootEndpoints:

    def test_root_returns_api_info(self, client):
        response = client.get("/")
        assert response.status_code == 200

        data = response.json()
        assert data["name"] == "Flavour Pairing API"
        assert "endpoints" in data

    def test_health_reports_neo4j(self, client, monkeypatch):
        class Store:
            def probe(self):
                return "connected"

            def status(self):
                return {"backend": "neo4j", "neo4j": "connected"}

        monkeypatch.setattr(main, "get_datastore", lambda: Store())

        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["database"] == "neo4j"

    def test_health_reports_snapshot_fallback(self, client, monkeypatch):
        class Store:
            def status(self):
                return {"backend": "snapshot", "neo4j": "unreachable"}

        monkeypatch.setattr(main, "get_datastore", lambda: Store())

        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["database"] == "snapshot"
        assert data["neo4j"] == "unreachable"

    def test_health_unhealthy_without_any_backend(self, client, monkeypatch):
        class Store:
            def status(self):
                return {"backend": None, "neo4j": "unreachable"}

        monkeypatch.setattr(main, "get_datastore", lambda: Store())

        response = client.get("/health")
        assert response.status_code == 503


# --- Ingredients ------------------------------------------------------------

class TestIngredientEndpoints:

    def test_list_ingredients(self, client):
        response = client.get("/ingredients")
        assert response.status_code == 200

        names = {i["name"] for i in response.json()}
        assert names == {"Basil", "Tomato", "Garlic"}

    def test_list_ingredients_with_limit(self, client):
        response = client.get("/ingredients?limit=2")
        assert response.status_code == 200
        assert len(response.json()) == 2

    def test_list_ingredients_with_category(self, client):
        response = client.get("/ingredients?category=herb")
        assert response.status_code == 200

        data = response.json()
        assert len(data) == 2
        assert all(i["category"] == "herb" for i in data)

    def test_search_ingredients(self, client):
        response = client.get("/ingredients?search=bas")
        assert response.status_code == 200
        assert [i["id"] for i in response.json()] == ["basil"]

    def test_search_escapes_lucene_special_characters(self, client, fake_db):
        response = client.get("/ingredients", params={"search": 'basil (fresh) + "raw"/2'})
        assert response.status_code == 200

        search_calls = [p for q, p in fake_db.calls
                        if q is IngredientQueries.SEARCH_INGREDIENTS]
        assert search_calls, "search query was never executed"
        assert search_calls[0]["search"] == 'basil \\(fresh\\) \\+ \\"raw\\"\\/2'

    def test_get_ingredient(self, client):
        response = client.get("/ingredients/basil")
        assert response.status_code == 200

        data = response.json()
        assert data["name"] == "Basil"
        assert data["aliases"] == ["sweet basil"]

    def test_get_ingredient_not_found(self, client):
        response = client.get("/ingredients/does-not-exist")
        assert response.status_code == 404

    def test_get_pairings(self, client):
        response = client.get("/ingredients/basil/pairings")
        assert response.status_code == 200

        data = response.json()
        assert [p["id"] for p in data] == ["tomato", "garlic"]
        assert data[0]["score"] == 0.9

    def test_get_pairings_respects_min_score(self, client):
        response = client.get("/ingredients/basil/pairings?min_score=0.8")
        assert response.status_code == 200
        assert [p["id"] for p in response.json()] == ["tomato"]

    def test_compare_ingredients(self, client):
        response = client.get("/ingredients/basil/compare/tomato")
        assert response.status_code == 200

        data = response.json()
        assert data["ingredient_1"]["id"] == "basil"
        assert data["ingredient_2"]["id"] == "tomato"
        assert data["shared_count"] == 1
        assert data["shared_compounds"][0]["ingredient_count"] == 12
        assert "concentration_1" not in data["shared_compounds"][0]
        assert data["pairing_score"] == 0.9

    def test_compare_unknown_ingredient_returns_404(self, client):
        response = client.get("/ingredients/basil/compare/does-not-exist")
        assert response.status_code == 404


# --- Compounds --------------------------------------------------------------

class TestCompoundEndpoints:

    def test_compound_ingredients(self, client):
        response = client.get("/compounds/linalool/ingredients")
        assert response.status_code == 200
        assert [i["id"] for i in response.json()] == ["basil"]

    def test_compound_ingredients_unknown_compound_404(self, client):
        assert client.get("/compounds/nope/ingredients").status_code == 404

    def test_removed_endpoints_are_gone(self, client):
        assert client.get("/compounds").status_code in (404, 405)
        assert client.get("/explore/taste-profiles").status_code == 404

    def test_get_compound(self, client):
        response = client.get("/compounds/linalool")
        assert response.status_code == 200
        assert response.json()["odor_notes"] == ["floral"]

    def test_get_compound_not_found(self, client):
        response = client.get("/compounds/does-not-exist")
        assert response.status_code == 404


# --- Explore ----------------------------------------------------------------

class TestExploreEndpoints:

    def test_categories(self, client):
        response = client.get("/explore/categories")
        assert response.status_code == 200
        assert {c["id"]: c["count"] for c in response.json()} == \
            {"herb": 2, "fruit": 1}

    def test_surprise_pairings_use_each_ingredient_once(self, client):
        data = client.get("/explore/surprise").json()
        # basil+tomato is taken; tomato+garlic would reuse tomato; basil+garlic
        # is herb+herb (same category in the fixture is fine, but basil is used)
        assert [(p["ingredient_1"]["id"], p["ingredient_2"]["id"]) for p in data] == [("basil", "tomato")]

    def test_surprise_shuffle_is_deterministic_per_seed(self, client):
        first = client.get("/explore/surprise?seed=3").json()
        assert first == client.get("/explore/surprise?seed=3").json()

    def test_bridge(self, client):
        data = client.get("/explore/bridge?ids=basil,tomato").json()
        assert data[0]["ingredient"]["id"] == "garlic"
        assert data[0]["bridge_score"] == 0.2123  # rounded
        assert [link["id"] for link in data[0]["links"]] == ["basil", "tomato"]

    def test_bridge_validates_inputs(self, client):
        assert client.get("/explore/bridge?ids=basil").status_code == 400
        assert client.get("/explore/bridge?ids=basil,basil").status_code == 400
        assert client.get("/explore/bridge?ids=a,b,c,d").status_code == 400
        assert client.get("/explore/bridge?ids=basil,nope").status_code == 404

    def test_path(self, client):
        data = client.get("/explore/path?source=basil&target=tomato").json()
        assert [n["id"] for n in data["nodes"]] == ["basil", "garlic", "tomato"]
        assert [step["score"] for step in data["links"]] == [0.3, 0.25]

    def test_path_validates_inputs(self, client):
        assert client.get("/explore/path?source=basil&target=basil").status_code == 400
        assert client.get("/explore/path?source=basil&target=nope").status_code == 404

    def test_graph_includes_center_neighbors_and_cross_links(self, client):
        response = client.get("/explore/graph?center=basil")
        assert response.status_code == 200

        data = response.json()
        assert [n["id"] for n in data["nodes"]] == ["basil", "tomato", "garlic"]

        center_links = [(link["target"], link["score"]) for link in data["links"]
                        if link["source"] == "basil"]
        assert center_links == [("tomato", 0.9), ("garlic", 0.7)]

        cross_links = [link for link in data["links"] if link["source"] != "basil"]
        assert cross_links == [{"source": "garlic", "target": "tomato",
                                "score": 0.6, "type": "pairs_with"}]

    def test_graph_cross_links_use_stricter_threshold(self, client, fake_db):
        # Cross-links between neighbors should never use a looser threshold
        # than the center spokes.
        client.get("/explore/graph?center=basil&min_score=0.2")

        cross_calls = [p for q, p in fake_db.calls
                       if q is ExploreQueries.EXPLORE_GRAPH]
        assert cross_calls, "graph query was never executed"
        assert cross_calls[0]["cross_min_score"] >= cross_calls[0]["min_score"]
        assert cross_calls[0]["cross_min_score"] == 0.3

    def test_graph_unknown_center_returns_404(self, client):
        response = client.get("/explore/graph?center=does-not-exist")
        assert response.status_code == 404

    def test_stats(self, client):
        response = client.get("/explore/stats")
        assert response.status_code == 200
        assert response.json() == {
            "ingredients": 3,
            "compounds": 1,
            "contains_relationships": 10,
            "pairings": 2,
        }

    def test_random_ingredient(self, client):
        response = client.get("/explore/random")
        assert response.status_code == 200
        assert response.json()["id"] == "basil"


# --- Security / config --------------------------------------------------------

class TestSecurityConfig:

    def test_json_responses_get_strict_csp(self, client):
        csp = client.get("/").headers["content-security-policy"]
        assert csp == "default-src 'none'; frame-ancestors 'none'"

    def test_docs_csp_allows_swagger_assets(self, client):
        response = client.get("/docs")
        assert response.status_code == 200
        csp = response.headers["content-security-policy"]
        assert "https://cdn.jsdelivr.net" in csp
        assert "frame-ancestors 'none'" in csp

    def test_cors_is_read_only(self, client):
        def preflight(method):
            return client.options("/explore/stats", headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": method,
            })

        assert preflight("GET").status_code == 200
        assert preflight("POST").status_code == 400

    def test_cors_origins_are_trimmed(self):
        assert all(o == o.strip() and o for o in main.CORS_ORIGINS)

    def test_one_shared_limiter(self):
        from rate_limit import limiter
        from routes import compounds, explore, ingredients

        assert main.app.state.limiter is limiter
        for module in (compounds, explore, ingredients):
            assert module.limiter is limiter

    def test_successful_reads_are_cacheable(self, client):
        assert client.get("/explore/stats").headers["cache-control"] == "public, max-age=3600"

    def test_random_and_errors_are_not_cached(self, client):
        assert client.get("/explore/random").headers["cache-control"] == "no-store"
        assert client.get("/ingredients/nope").headers["cache-control"] == "no-store"

    def test_no_api_key_scaffolding(self):
        assert not hasattr(main, "verify_api_key")
