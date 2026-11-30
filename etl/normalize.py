"""
Normalization of raw FlavorDB fields.

Shared by clean.py (raw scrape -> processed JSON) and transform.py's
--from-neo4j-csv path (re-cleaning the committed CSVs), so both produce
identical output. Every function is idempotent: running it on its own output
changes nothing.
"""

from __future__ import annotations

import re

# Display categories. FlavorDB uses 34 compound strings like
# "fishseafood-fish" or "nutseed-legume"; these collapse them into parents
# that read well in the UI. Colors live in frontend/src/utils/categories.js.
CATEGORIES: dict[str, str] = {
    "fruit": "Fruit",
    "vegetable": "Vegetables",
    "herb": "Herbs",
    "spice": "Spices",
    "seafood": "Fish & Seafood",
    "meat": "Meat",
    "dairy": "Dairy",
    "grain": "Grains & Cereals",
    "nut-seed": "Nuts, Seeds & Legumes",
    "fungus": "Mushrooms & Fungi",
    "beverage": "Beverages",
    "alcohol": "Alcoholic Drinks",
    "botanical": "Botanicals & Oils",
    "pantry": "Pantry & Condiments",
    "prepared": "Prepared Foods",
    "other": "Other",
}

# Raw FlavorDB category -> (parent id, subcategory label)
_RAW_CATEGORIES: dict[str, tuple[str, str]] = {
    "fruit": ("fruit", ""),
    "fruit-berry": ("fruit", "Berry"),
    "fruit-citrus": ("fruit", "Citrus"),
    "fruit-essence": ("fruit", "Essence"),
    "vegetable": ("vegetable", ""),
    "vegetable-cabbage": ("vegetable", "Brassica"),
    "vegetable-root": ("vegetable", "Root"),
    "vegetable-tuber": ("vegetable", "Tuber"),
    "vegetable-gourd": ("vegetable", "Gourd & Squash"),
    "vegetable-fruit": ("vegetable", "Fruiting Vegetable"),
    "vegetable-stem": ("vegetable", "Stem"),
    "herb": ("herb", ""),
    "spice": ("spice", ""),
    "fishseafood-fish": ("seafood", "Fish"),
    "fishseafood-seafood": ("seafood", "Shellfish & Other"),
    "fish": ("seafood", "Fish"),
    "seafood": ("seafood", ""),
    "protein": ("meat", ""),
    "meat": ("meat", ""),
    "dairy": ("dairy", ""),
    "cerealcrop-cereal": ("grain", "Cereal"),
    "cerealcrop-maize": ("grain", "Maize"),
    "grain": ("grain", ""),
    "cereal": ("grain", "Cereal"),
    "nutseed-nut": ("nut-seed", "Nut"),
    "nutseed-seed": ("nut-seed", "Seed"),
    "nutseed-legume": ("nut-seed", "Legume"),
    "seed": ("nut-seed", "Seed"),
    "nut": ("nut-seed", "Nut"),
    "legume": ("nut-seed", "Legume"),
    "fungus": ("fungus", ""),
    "beverage": ("beverage", ""),
    "beverage-caffeinated": ("beverage", "Caffeinated"),
    "beverage-alcoholic": ("alcohol", ""),
    "alcoholic beverage": ("alcohol", ""),
    "plant": ("botanical", "Plant"),
    "flower": ("botanical", "Flower"),
    "essentialoil": ("botanical", "Essential Oil"),
    "essential oil": ("botanical", "Essential Oil"),
    "plantderivative": ("pantry", "Plant Derivative"),
    "plant derivative": ("pantry", "Plant Derivative"),
    "additive": ("pantry", "Additive"),
    "bakery": ("prepared", "Bakery & Snacks"),
    "dish": ("prepared", "Dish"),
}

# FlavorDB's own subcategory values that are redundant once mapped
_REDUNDANT_SUBCATEGORIES = {"meat", "cereal"}


def normalize_category(raw: str, subcategory: str = "") -> tuple[str, str]:
    """Map a raw FlavorDB category to (parent id, subcategory label)."""
    key = (raw or "").strip().lower()
    sub = (subcategory or "").strip()

    if key in _RAW_CATEGORIES:
        parent, label = _RAW_CATEGORIES[key]
    elif key in CATEGORIES:
        parent, label = key, ""
    else:
        parent, label = "other", ""

    # Keep an existing label when re-normalizing already-clean data
    if not label and sub and sub.lower() not in _REDUNDANT_SUBCATEGORIES:
        label = sub[:1].upper() + sub[1:]
    if sub.lower() == "flower":
        label = "Flower"
    return parent, label


_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def clean_aliases(name: str, aliases: list[str]) -> list[str]:
    """Drop aliases that only restate the name.

    FlavorDB's entity_alias is usually a slug of the name: "basil" for Basil,
    "bread-rye" for Rye Bread, "wine-champagne" for Champagne,
    "eucalyptusoil" for Eucalyptus, or a more generic parent ("beer" for
    Bantu Beer). None of those is a real alternative name. What survives is
    genuinely different ("liquorice", "pimiento", "cherry morello"), shown
    with spaces instead of hyphens.
    """
    name_tokens = _tokens(name)
    name_compact = "".join(sorted(name_tokens))
    name_joined = "".join(_TOKEN.findall(name.lower()))
    seen: set[str] = set()
    kept = []
    for alias in aliases:
        alias = " ".join((alias or "").replace("-", " ").split())
        tokens = _tokens(alias)
        compact = "".join(_TOKEN.findall(alias.lower()))
        if (
            not tokens
            or tokens <= name_tokens
            or name_joined in compact
            or compact in name_joined
            or "".join(sorted(tokens)) == name_compact
            or compact in seen
        ):
            continue
        seen.add(compact)
        kept.append(alias)
    return kept


def parse_odor(raw: str) -> list[str]:
    """Split FlavorDB's "@"-delimited odor string into clean, unique notes.

    "sour@cheesy@sweat@rancid@cheese" -> ["sour", "cheesy", "sweat", "rancid", "cheese"]
    """
    notes: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[@;]", raw or ""):
        note = " ".join(part.split()).strip(" .").lower()
        if note and note not in seen:
            seen.add(note)
            notes.append(note)
    return notes


def format_odor(notes: list[str]) -> str:
    """Human-readable odor description."""
    return ", ".join(notes)
