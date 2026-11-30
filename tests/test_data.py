"""
Data integrity tests for the committed graph (data/neo4j/*.csv) and the API
snapshot built from it.

These run in CI on every push, so a bad ETL change that collapses scores,
leaks raw FlavorDB strings or breaks referential integrity fails the build.
"""

import csv
from collections import Counter, defaultdict
from pathlib import Path

import pytest

import normalize

NEO4J_DIR = Path(__file__).parent.parent / "data" / "neo4j"


def read(name):
    with open(NEO4J_DIR / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def ingredients():
    return {r["id"]: r for r in read("ingredients.csv")}


@pytest.fixture(scope="module")
def compounds():
    return {r["id"]: r for r in read("compounds.csv")}


@pytest.fixture(scope="module")
def contains():
    return read("contains.csv")


@pytest.fixture(scope="module")
def pairs():
    return read("pairs_with.csv")


@pytest.fixture(scope="module")
def neighbors(pairs):
    adj = defaultdict(list)
    for p in pairs:
        score = float(p["score"])
        adj[p["ingredient_a"]].append((score, p["ingredient_b"]))
        adj[p["ingredient_b"]].append((score, p["ingredient_a"]))
    return {k: [i for _, i in sorted(v, reverse=True)] for k, v in adj.items()}


# --- Shape and referential integrity --------------------------------------------

class TestIntegrity:

    def test_counts(self, ingredients, compounds, contains):
        assert len(ingredients) == 935
        assert len(compounds) == 1788
        assert len(contains) == 60208

    def test_ids_are_unique_slugs(self, ingredients):
        for ing_id in ingredients:
            assert ing_id == ing_id.lower() and " " not in ing_id

    def test_contains_references_exist(self, ingredients, compounds, contains):
        for r in contains:
            assert r["ingredient_id"] in ingredients
            assert r["compound_id"] in compounds

    def test_pairs_reference_ingredients(self, ingredients, pairs):
        for p in pairs:
            assert p["ingredient_a"] in ingredients
            assert p["ingredient_b"] in ingredients

    def test_no_self_or_duplicate_pairs(self, pairs):
        keys = [frozenset((p["ingredient_a"], p["ingredient_b"])) for p in pairs]
        assert all(len(k) == 2 for k in keys)
        assert len(keys) == len(set(keys))

    def test_belongs_to_matches_categories(self, ingredients):
        categories = {r["id"] for r in read("categories.csv")}
        links = read("belongs_to.csv")
        assert len(links) == len(ingredients)
        for r in links:
            assert r["category_id"] in categories
            assert ingredients[r["ingredient_id"]]["category"] == r["category_id"]

    def test_ingredient_counts_match_contains(self, compounds, contains):
        actual = Counter(r["compound_id"] for r in contains)
        for cid, comp in compounds.items():
            assert int(comp["ingredient_count"]) == actual[cid]


# --- Scoring ----------------------------------------------------------------------

class TestScores:

    def test_scores_in_range_and_not_saturated(self, pairs):
        scores = [float(p["score"]) for p in pairs]
        assert min(scores) >= 0.1
        assert max(scores) < 0.99
        assert sum(s >= 0.9 for s in scores) / len(scores) < 0.01

    def test_scores_are_spread_out(self, pairs):
        scores = sorted(float(p["score"]) for p in pairs)
        assert scores[len(scores) // 2] < 0.5       # median
        assert len(set(scores)) > len(scores) / 10  # not a handful of values

    def test_no_large_ties(self, pairs):
        # Before the IDF model, 93,967 pairings were tied at exactly 1.0
        _, largest_tie = Counter(p["score"] for p in pairs).most_common(1)[0]
        assert largest_tie < 200

    def test_no_fake_concentrations(self, contains):
        assert "concentration" not in contains[0]

    def test_pruned_to_top_50_per_ingredient(self, pairs):
        assert len(pairs) < 25_000
        # Every pairing scores at least the 50th-best score of one of its
        # ingredients (compared by score, so ties at the cutoff don't matter)
        scores = defaultdict(list)
        for p in pairs:
            scores[p["ingredient_a"]].append(float(p["score"]))
            scores[p["ingredient_b"]].append(float(p["score"]))
        cutoff = {k: sorted(v, reverse=True)[min(49, len(v) - 1)] for k, v in scores.items()}
        for p in pairs:
            score = float(p["score"])
            assert score >= cutoff[p["ingredient_a"]] or score >= cutoff[p["ingredient_b"]]

    def test_background_compounds_never_lead_key_compounds(self, compounds, pairs):
        by_name = {c["name"]: int(c["ingredient_count"]) for c in compounds.values()}
        for p in pairs:
            first = p["key_compounds"].split(";")[0]
            assert by_name.get(first, 0) < 500, (p, first)

    def test_background_only_overlaps_dropped(self, pairs):
        # Marshmallow's 3 compounds are all near-ubiquitous (thiamine etc.)
        assert not [p for p in pairs if "marshmallow" in (p["ingredient_a"], p["ingredient_b"])]


# --- Known pairings -------------------------------------------------------------

@pytest.mark.parametrize("ingredient, expected", [
    ("basil", {"oregano", "rosemary", "marjoram"}),
    ("garlic", {"onion", "chive", "leek"}),
    ("lemon", {"lime", "orange", "mandarin-orange"}),
    ("cinnamon", {"cassia", "nutmeg"}),
    ("strawberry", {"apple", "pineapple"}),
])
def test_known_pairings_rank_near_the_top(neighbors, ingredient, expected):
    assert expected <= set(neighbors[ingredient][:10])


# --- Cleaned FlavorDB fields ----------------------------------------------------

class TestCleanFields:

    def test_every_ingredient_has_a_known_category(self, ingredients):
        assert {r["category"] for r in ingredients.values()} <= set(normalize.CATEGORIES) - {"other"}

    def test_no_raw_odor_delimiters(self, compounds):
        assert not [c for c in compounds.values() if "@" in c["odor_description"]]

    def test_odor_notes_match_description(self, compounds):
        for c in compounds.values():
            notes = [n for n in c["odor_notes"].split(";") if n]
            assert ", ".join(notes) == c["odor_description"]

    def test_no_self_aliases(self, ingredients):
        for r in ingredients.values():
            for alias in filter(None, r["aliases"].split(";")):
                assert alias.lower() != r["name"].lower()
                assert "-" not in alias

    def test_formula_column_dropped(self, compounds):
        assert "formula" not in next(iter(compounds.values()))


# --- API snapshot ---------------------------------------------------------------

def test_snapshot_matches_csvs(ingredients, compounds, pairs):
    from services.memory_store import InMemoryStore

    store = InMemoryStore()
    assert len(store.ingredients) == len(ingredients)
    assert len(store.compounds) == len(compounds)
    assert len(store.pairs) == len(pairs)
