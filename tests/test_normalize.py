"""
Unit tests for FlavorDB field normalization (etl/normalize.py). The cleaned
committed data is checked in test_data.py.
"""

import pytest

import normalize

# --- Functions ---------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("fishseafood-fish", ("seafood", "Fish")),
    ("essentialoil", ("botanical", "Essential Oil")),
    ("nutseed-legume", ("nut-seed", "Legume")),
    ("beverage-alcoholic", ("alcohol", "")),
    ("vegetable-fruit", ("vegetable", "Fruiting Vegetable")),
    ("something-new", ("other", "")),
])
def test_normalize_category(raw, expected):
    assert normalize.normalize_category(raw) == expected


def test_normalize_category_is_idempotent():
    parent, sub = normalize.normalize_category("fishseafood-fish")
    assert normalize.normalize_category(parent, sub) == (parent, sub)


def test_protein_meat_subcategory_is_not_repeated():
    assert normalize.normalize_category("protein", "meat") == ("meat", "")


@pytest.mark.parametrize("name, aliases, expected", [
    ("Basil", ["basil"], []),
    ("Rye Bread", ["bread-rye"], []),
    ("Champagne", ["wine-champagne"], []),
    ("Eucalyptus", ["eucalyptusoil"], []),
    ("Bantu Beer", ["beer"], []),
    ("Cherry Pepper", ["pimiento"], ["pimiento"]),
    ("Sour Cherry", ["cherry-morello"], ["cherry morello"]),
])
def test_clean_aliases(name, aliases, expected):
    assert normalize.clean_aliases(name, aliases) == expected


def test_parse_odor_splits_and_dedupes():
    assert normalize.parse_odor("sour@cheesy@Sour@ rancid ") == ["sour", "cheesy", "rancid"]
    assert normalize.parse_odor("pungent, suffocating odor@pungent, suffocating odor") == \
        ["pungent, suffocating odor"]
    assert normalize.parse_odor("") == []
