"""
Unit tests for the pairing score model (etl/scoring.py). The committed
data it produces is checked in test_data.py.
"""

import math

import pytest

import scoring

# --- Model --------------------------------------------------------------------

def make_dataset():
    """Ten ingredients; 'common' is in all of them, 'rare' in two."""
    data = {f"ing{i}": {"common", f"own{i}"} for i in range(10)}
    data["ing0"] |= {"rare", "x", "y"}
    data["ing1"] |= {"rare", "x", "y"}
    return data


def test_ubiquitous_compound_has_zero_weight():
    idf = scoring.compute_idf(make_dataset())
    assert idf["common"] == 0
    assert idf["rare"] == pytest.approx(math.log(10 / 2))


def test_sharing_only_ubiquitous_compounds_scores_zero():
    data = make_dataset()
    idf = scoring.compute_idf(data)
    score, shared = scoring.score_pair(data["ing2"], data["ing3"], idf)
    assert shared == {"common"}
    assert score == 0


def test_distinctive_overlap_beats_background_overlap():
    data = make_dataset()
    idf = scoring.compute_idf(data)
    distinctive, _ = scoring.score_pair(data["ing0"], data["ing1"], idf)
    background, _ = scoring.score_pair(data["ing0"], data["ing2"], idf)
    assert distinctive > background


def test_identical_sets_do_not_saturate_at_one():
    # Two identical 3-compound sets: cosine is 1, but the evidence factor
    # keeps a thinly supported pairing well below the ceiling.
    data = {"a": {"p", "q", "r"}, "b": {"p", "q", "r"}, "c": {"s"}, "d": {"t"}}
    idf = scoring.compute_idf(data)
    score, _ = scoring.score_pair(data["a"], data["b"], idf)
    mass = 3 * math.log(4 / 2)
    assert score == pytest.approx(mass / (mass + scoring.EVIDENCE_K))
    assert score < 0.2


def test_sparse_profiles_of_background_compounds_score_low():
    # Marshmallow-style: the whole profile is 3 near-ubiquitous compounds
    data = {f"food{i}": {"bg1", "bg2", "bg3", f"own{i}"} for i in range(20)}
    data["sparse"] = {"bg1", "bg2", "bg3"}
    idf = scoring.compute_idf(data)
    score, shared = scoring.score_pair(data["sparse"], data["food0"], idf)
    assert len(shared) == 3
    assert score < 0.1


def test_key_compounds_rank_rarest_readable_names_first():
    data = make_dataset()
    idf = scoring.compute_idf(data)
    names = {"rare": "Methyl cinnamate", "x": "CID 644104", "common": "Thiamine", "y": "y"}
    # 'x' and 'y' are as rare as 'rare'. Readable names come first, rarest
    # first within them; bare database ids go last regardless of rarity.
    shared = data["ing0"] & data["ing1"]
    ranked = scoring.rank_key_compounds(shared, idf, names)
    assert ranked == ["Methyl cinnamate", "y", "Thiamine", "CID 644104"]


def test_generic_profiles_detected():
    template = {f"c{i}" for i in range(30)}
    data = {f"copy{i}": set(template) for i in range(scoring.GENERIC_MIN_MEMBERS)}
    data["near"] = set(template) | {"extra"}
    data["real"] = {"c1", "c2", "unique1", "unique2"}
    generic = scoring.find_generic_profile_ingredients(data)
    assert "near" in generic
    assert "real" not in generic
    assert all(f"copy{i}" in generic for i in range(scoring.GENERIC_MIN_MEMBERS))
