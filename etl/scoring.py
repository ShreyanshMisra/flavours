"""
Pairing score model.

FlavorDB tells us *which* volatile compounds occur in an ingredient, not how
much of each. So the model works on compound presence, and weights each
compound by how distinctive it is across the whole dataset:

    idf(c) = ln(N / df(c))        N = ingredients, df(c) = ingredients containing c

A compound found in 78% of ingredients (e.g. CID 644104, thiamine) carries
almost no information about whether two ingredients taste alike; a compound
found in 12 ingredients (e.g. methyl cinnamate) carries a lot.

Score for ingredients A and B:

    cosine(A, B) = sum_{c in A∩B} idf(c)^2 / (||A|| * ||B||)    ||X|| = sqrt(sum_{c in X} idf(c)^2)
    evidence     = W / (W + EVIDENCE_K)                           W = sum_{c in A∩B} idf(c)
    score        = cosine * evidence

The evidence factor shrinks pairings backed by little shared information.
Cosine alone is scale-free: an ingredient whose entire FlavorDB profile is
thiamine, thiamine HCl and CID 644104 looks "similar" to any other sparse
profile containing them. Measuring evidence as shared IDF mass (rather than
a count of shared molecules) means three background compounds (W ≈ 1.8)
count for almost nothing, while 30 distinctive ones (W ≈ 60) count fully.

Two classes of pairs are not scored at all, because their similarity is an
artifact of the source data rather than chemistry:

* Identical compound sets: many FlavorDB entries are copies of one another
  (e.g. 92 ingredients list the exact same 2 molecules).
* Pairs where both ingredients carry a generic placeholder profile: a
  compound set that FlavorDB copies verbatim onto many unrelated foods
  (72 ingredients share one 93-compound set; 52 fish share one 4-compound
  set). See `find_generic_profile_ingredients`.
"""

from __future__ import annotations

import math
from collections import Counter

EVIDENCE_K = 15  # shared IDF mass at which evidence = 0.5
KEY_COMPOUND_COUNT = 5

# An ingredient is "generic" when its compound set is a near copy of a
# placeholder profile that FlavorDB assigns to many unrelated foods.
GENERIC_MIN_MEMBERS = 5      # a compound set copied verbatim onto this many ingredients is a template
GENERIC_SIMILARITY = 0.8     # Jaccard similarity to the template to be flagged (wheat, zucchini, cashew are 0.85-0.9)


def compute_idf(ingredient_compounds: dict[str, set[str]]) -> dict[str, float]:
    """Inverse document frequency for every compound."""
    n = len(ingredient_compounds)
    df = Counter(c for compounds in ingredient_compounds.values() for c in compounds)
    return {c: math.log(n / count) for c, count in df.items()}


def compound_frequencies(ingredient_compounds: dict[str, set[str]]) -> dict[str, int]:
    """Number of ingredients each compound appears in."""
    return dict(Counter(c for compounds in ingredient_compounds.values() for c in compounds))


def find_generic_profile_ingredients(ingredient_compounds: dict[str, set[str]]) -> set[str]:
    """Ingredients whose compound set is (a near copy of) a placeholder template."""
    signatures = Counter(frozenset(s) for s in ingredient_compounds.values())
    templates = [
        sig for sig, members in signatures.items()
        if members >= GENERIC_MIN_MEMBERS
    ]

    generic = set()
    for ing_id, compounds in ingredient_compounds.items():
        for template in templates:
            union = len(compounds | template)
            if union and len(compounds & template) / union >= GENERIC_SIMILARITY:
                generic.add(ing_id)
                break
    return generic


def name_tier(name: str) -> int:
    """How presentable a compound name is in an explanation.

    0: a readable name (linalool, methyl cinnamate)
    1: a long systematic IUPAC name
    2: a bare database identifier (FlavorDB uses "CID 12345" / "CHEBI:123")
    """
    if not name or name.startswith(("CID ", "CHEBI:")):
        return 2
    if len(name) > 32 or name.count(",") > 1:
        return 1
    return 0


def rank_key_compounds(
    shared: set[str],
    idf: dict[str, float],
    compound_names: dict[str, str],
    limit: int = KEY_COMPOUND_COUNT,
) -> list[str]:
    """Most distinctive (highest-IDF) shared compounds, readable names first."""
    ranked = sorted(
        shared,
        key=lambda c: (
            name_tier(compound_names.get(c, "")),
            -idf[c],
            compound_names.get(c, c).lower(),
        ),
    )
    return [compound_names.get(c, c) for c in ranked[:limit]]


def strength_label(score: float) -> str:
    """Bands chosen from the score distribution (roughly top 1%, 5%, 15%, 30%)."""
    if score >= 0.5:
        return "Excellent"
    if score >= 0.35:
        return "Strong"
    if score >= 0.2:
        return "Good"
    if score >= 0.1:
        return "Moderate"
    return "Weak"


def generate_explanation(key_compounds: list[str], score: float, shared_count: int) -> str:
    """Human-readable pairing explanation."""
    strength = strength_label(score)
    shown = key_compounds[:3]

    if not shown:
        return f"{strength} pairing"
    if len(shown) == 1:
        listed = shown[0]
    else:
        listed = ", ".join(shown[:-1]) + f" and {shown[-1]}"

    noun = "compound" if shared_count == 1 else "compounds"
    return f"{strength} pairing: {shared_count} shared {noun}, most distinctively {listed}"


def score_pair(
    compounds_a: set[str],
    compounds_b: set[str],
    idf: dict[str, float],
    norms: dict[str, float] | None = None,
    id_a: str | None = None,
    id_b: str | None = None,
) -> tuple[float, set[str]]:
    """Return (score, shared compounds) for two compound sets."""
    shared = compounds_a & compounds_b
    if not shared:
        return 0.0, shared

    if norms is not None and id_a is not None and id_b is not None:
        norm_a, norm_b = norms[id_a], norms[id_b]
    else:
        norm_a = math.sqrt(sum(idf[c] ** 2 for c in compounds_a))
        norm_b = math.sqrt(sum(idf[c] ** 2 for c in compounds_b))

    if norm_a == 0 or norm_b == 0:
        return 0.0, shared

    cosine = sum(idf[c] ** 2 for c in shared) / (norm_a * norm_b)
    mass = sum(idf[c] for c in shared)
    evidence = mass / (mass + EVIDENCE_K)
    return cosine * evidence, shared
