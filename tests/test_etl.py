"""
ETL pipeline tests: clean.py -> transform.py -> build_snapshot.py, run end
to end on a tiny fake FlavorDB scrape in a temp directory, plus unit tests
for the pieces.
"""

import csv
import json

import pytest

import build_snapshot
import clean
import transform

# A miniature FlavorDB scrape: raw category strings, slug aliases and
# "@"-delimited odor strings, exactly as FlavorDB returns them.
ENTITIES = [
    {"entity_id": 1, "entity_alias_readable": "Basil", "entity_alias": "basil",
     "category": "herb"},
    {"entity_id": 2, "entity_alias_readable": "Oregano", "entity_alias": "oregano",
     "category": "spice"},
    {"entity_id": 3, "entity_alias_readable": "Rye Bread", "entity_alias": "bread-rye",
     "category": "bakery"},
    {"entity_id": 4, "entity_alias_readable": "Atlantic Salmon", "entity_alias": "salmon",
     "category": "fishseafood-fish"},
    {"entity_id": 5, "entity_alias_readable": "Cherry Pepper", "entity_alias": "pimiento",
     "category": "vegetable-fruit"},
]


def molecule(cid, name, odor=""):
    return {"pubchem_id": cid, "common_name": name, "flavor_profile": odor}


COMMON = molecule(1130, "thiamine", "mild@sour@bitter")
MOLECULES = {
    1: [COMMON, molecule(6549, "Linalool", "floral@citrus@Floral"),
        molecule(637511, "Methyl cinnamate", "balsamic@fruity"),
        molecule(10364, "Carvacrol", "spicy@herbal"),
        molecule(5281515, "beta-Caryophyllene", "woody@spicy")],
    2: [COMMON, molecule(6549, "Linalool"), molecule(637511, "Methyl cinnamate"),
        molecule(10364, "Carvacrol"), molecule(5281515, "beta-Caryophyllene"),
        molecule(7463, "p-Cymene", "citrus")],
    3: [COMMON, molecule(7976, "2-Acetyl-1-pyrroline", "popcorn@roasted"),
        molecule(14286, "Maltol", "caramel")],
    4: [COMMON, molecule(8051, "Trimethylamine", "fishy")],
    5: [COMMON, molecule(6549, "Linalool"), molecule(7463, "p-Cymene"),
        molecule(1049, "2-Isobutyl-3-methoxypyrazine", "green@bell pepper")],
}


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    """Run clean + transform on the fake scrape; return the output dirs."""
    raw, processed, neo4j = tmp_path / "raw", tmp_path / "processed", tmp_path / "neo4j"
    (raw / "compounds").mkdir(parents=True)
    (raw / "entities.json").write_text(json.dumps(ENTITIES))
    for entity_id, mols in MOLECULES.items():
        (raw / "compounds" / f"{entity_id}.json").write_text(json.dumps({"molecules": mols}))

    monkeypatch.setattr(clean, "RAW_DATA_DIR", raw)
    monkeypatch.setattr(clean, "COMPOUNDS_DIR", raw / "compounds")
    monkeypatch.setattr(clean, "PROCESSED_DIR", processed)
    monkeypatch.setattr(transform, "PROCESSED_DIR", processed)
    monkeypatch.setattr(transform, "NEO4J_DIR", neo4j)
    monkeypatch.setattr(build_snapshot, "NEO4J_DIR", neo4j)
    monkeypatch.setattr(build_snapshot, "SNAPSHOT_PATH", tmp_path / "snapshot.json.gz")

    clean.clean_all()
    transform.transform_all(min_score=0.0, min_shared=1, top_k=50)
    return {"processed": processed, "neo4j": neo4j, "snapshot": tmp_path / "snapshot.json.gz"}


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# --- clean.py ------------------------------------------------------------------

class TestClean:

    def test_categories_are_normalized(self, pipeline):
        ings = {i["id"]: i for i in json.loads((pipeline["processed"] / "ingredients.json").read_text())}
        assert ings["atlantic-salmon"]["category"] == "seafood"
        assert ings["atlantic-salmon"]["subcategory"] == "Fish"
        assert ings["cherry-pepper"]["category"] == "vegetable"
        assert ings["rye-bread"]["category"] == "prepared"

    def test_slug_aliases_dropped_real_ones_kept(self, pipeline):
        ings = {i["id"]: i for i in json.loads((pipeline["processed"] / "ingredients.json").read_text())}
        assert ings["basil"]["aliases"] == []
        assert ings["rye-bread"]["aliases"] == []
        assert ings["cherry-pepper"]["aliases"] == ["pimiento"]

    def test_odor_is_parsed_and_deduplicated(self, pipeline):
        comps = {c["id"]: c for c in json.loads((pipeline["processed"] / "compounds.json").read_text())}
        assert comps["6549"]["odor_notes"] == ["floral", "citrus"]
        assert comps["6549"]["odor_description"] == "floral, citrus"

    def test_relationships_have_no_fake_concentration(self, pipeline):
        rels = json.loads((pipeline["processed"] / "ingredient_compounds.json").read_text())
        assert rels and all("concentration" not in r for r in rels)

    def test_categories_built_from_display_parents(self, pipeline):
        cats = json.loads((pipeline["processed"] / "categories.json").read_text())
        assert {c["id"] for c in cats} == {"herb", "spice", "prepared", "seafood", "vegetable"}
        assert {c["name"] for c in cats} >= {"Fish & Seafood", "Prepared Foods"}


# --- transform.py --------------------------------------------------------------

class TestTransform:

    def test_writes_every_csv(self, pipeline):
        for name in ["ingredients", "compounds", "contains", "categories",
                     "belongs_to", "has_profile", "pairs_with", "taste_profiles"]:
            assert (pipeline["neo4j"] / f"{name}.csv").exists(), name

    def test_herbs_pair_best(self, pipeline):
        pairs = read_csv(pipeline["neo4j"] / "pairs_with.csv")
        best = max(pairs, key=lambda p: float(p["score"]))
        assert {best["ingredient_a"], best["ingredient_b"]} == {"basil", "oregano"}

    def test_ubiquitous_compound_is_never_a_key_compound_first(self, pipeline):
        for p in read_csv(pipeline["neo4j"] / "pairs_with.csv"):
            keys = p["key_compounds"].split(";")
            if len(keys) > 1:
                assert keys[0] != "thiamine"

    def test_background_only_overlap_scores_low(self, pipeline):
        # Salmon and rye bread share only thiamine, which is in every ingredient
        pairs = read_csv(pipeline["neo4j"] / "pairs_with.csv")
        for p in pairs:
            if {p["ingredient_a"], p["ingredient_b"]} == {"atlantic-salmon", "rye-bread"}:
                assert float(p["score"]) == 0

    def test_compound_frequencies(self, pipeline):
        comps = {c["id"]: c for c in read_csv(pipeline["neo4j"] / "compounds.csv")}
        assert comps["1130"]["ingredient_count"] == "5"
        assert comps["8051"]["ingredient_count"] == "1"
        assert "formula" not in comps["1130"]

    def test_snapshot_loads_into_api_store(self, pipeline):
        from services.memory_store import InMemoryStore
        from services.neo4j_service import IngredientQueries

        store = InMemoryStore(pipeline["snapshot"])
        assert len(store.ingredients) == 5
        result = store.execute_single(
            IngredientQueries.GET_PAIRINGS, {"id": "basil", "min_score": 0, "limit": 5}
        )
        assert result["pairings"][0]["id"] == "oregano"

    def test_rerun_from_committed_csvs_is_stable(self, pipeline):
        before = {f.name: f.read_bytes() for f in pipeline["neo4j"].glob("*.csv")}
        transform.transform_all(min_score=0.0, min_shared=1, top_k=50, from_neo4j_csv=True)
        after = {f.name: f.read_bytes() for f in pipeline["neo4j"].glob("*.csv")}
        assert before == after


def test_prune_to_top_k_keeps_either_sides_best():
    pairings = [
        {"ingredient_a": "hub", "ingredient_b": f"leaf{i}", "score": 0.9 - i * 0.1}
        for i in range(5)
    ]
    kept = transform.prune_to_top_k(pairings, k=2)
    # The hub keeps only its top 2, but each leaf's single pairing is its own
    # top 1, so every pairing survives on the leaf's side
    assert len(kept) == 5

    lonely = pairings + [{"ingredient_a": "leaf0", "ingredient_b": "leaf1", "score": 0.05}]
    kept = transform.prune_to_top_k(lonely, k=1)
    assert {(p["ingredient_a"], p["ingredient_b"]) for p in kept} == {
        ("hub", f"leaf{i}") for i in range(5)
    }


def test_duplicate_molecules_keep_the_copy_with_odor_data(tmp_path, monkeypatch):
    # The richer copy is in the file read last, whatever the OS lists first
    compounds_dir = tmp_path / "compounds"
    compounds_dir.mkdir()
    (compounds_dir / "1.json").write_text(json.dumps({"molecules": [molecule(6549, "Linalool")]}))
    (compounds_dir / "9.json").write_text(json.dumps({"molecules": [molecule(6549, "Linalool", "floral@citrus")]}))
    monkeypatch.setattr(clean, "RAW_DATA_DIR", tmp_path)
    monkeypatch.setattr(clean, "COMPOUNDS_DIR", compounds_dir)

    (linalool,) = clean.process_molecules()
    assert linalool["odor_notes"] == ["floral", "citrus"]
