"""
Data Transformation Script

Computes pairing scores and generates Neo4j-ready CSV files.
Output: data/neo4j/*.csv files for graph import
"""

import csv
import json
import logging
import math
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
import build_snapshot  # noqa: E402
import normalize  # noqa: E402
import scoring  # noqa: E402

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Directories
PROCESSED_DIR = Path(__file__).parent.parent / "data" / "processed"
NEO4J_DIR = Path(__file__).parent.parent / "data" / "neo4j"


def ensure_directories():
    """Create output directories if they don't exist."""
    NEO4J_DIR.mkdir(parents=True, exist_ok=True)


def load_json(filepath: Path) -> Any | None:
    """Load data from JSON file if it exists."""
    if filepath.exists():
        with open(filepath, encoding='utf-8') as f:
            return json.load(f)
    return None


def save_json(data: Any, filepath: Path):
    """Save data to JSON file."""
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    logger.info(f"Saved: {filepath}")


def save_csv(data: list, filepath: Path, fieldnames: list):
    """Save data to CSV file."""
    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)
    logger.info(f"Saved: {filepath} ({len(data)} rows)")


def build_ingredient_compound_map(ingredient_compounds: list) -> dict[str, set[str]]:
    """Build mapping of ingredient_id -> set of compound ids."""
    mapping = defaultdict(set)
    for rel in ingredient_compounds:
        mapping[rel['ingredient_id']].add(rel['compound_id'])
    return dict(mapping)


def compute_all_pairings(
    ingredients: list,
    ingredient_compounds: list,
    compounds: list,
    min_score: float = 0.1,
    min_shared: int = 3
) -> list:
    """
    Compute pairings for all ingredient pairs above threshold.

    See etl/scoring.py for the model. Pairs with identical compound sets, and
    pairs where both sides carry FlavorDB's generic placeholder profile, are
    skipped because their overlap says nothing about flavour.
    """
    compound_names = {c['id']: c['name'] for c in compounds}
    ing_compounds = build_ingredient_compound_map(ingredient_compounds)

    idf = scoring.compute_idf(ing_compounds)
    norms = {i: math.sqrt(sum(idf[c] ** 2 for c in s)) for i, s in ing_compounds.items()}
    generic = scoring.find_generic_profile_ingredients(ing_compounds)
    signatures = {i: frozenset(s) for i, s in ing_compounds.items()}

    ingredient_ids = [ing['id'] for ing in ingredients if ing['id'] in ing_compounds]
    logger.info(
        f"Computing pairings for {len(ingredient_ids)} ingredients "
        f"({len(generic)} with a generic placeholder profile)..."
    )

    pairings = []
    skipped_duplicates = skipped_generic = 0

    for id_a, id_b in combinations(ingredient_ids, 2):
        if signatures[id_a] == signatures[id_b]:
            skipped_duplicates += 1
            continue
        if id_a in generic and id_b in generic:
            skipped_generic += 1
            continue

        score, shared = scoring.score_pair(
            ing_compounds[id_a], ing_compounds[id_b], idf, norms, id_a, id_b
        )
        if len(shared) < min_shared or score < min_score:
            continue

        key_compounds = scoring.rank_key_compounds(shared, idf, compound_names)
        score = round(score, 4)
        pairings.append({
            'ingredient_a': id_a,
            'ingredient_b': id_b,
            'score': score,
            'shared_compounds': len(shared),
            'key_compounds': key_compounds,
            'explanation': scoring.generate_explanation(key_compounds, score, len(shared)),
        })

    logger.info(
        f"Computed {len(pairings)} pairings above threshold "
        f"(skipped {skipped_duplicates} identical-profile and "
        f"{skipped_generic} generic-profile pairs)"
    )
    return pairings


def prune_to_top_k(pairings: list, k: int = 50) -> list:
    """Keep each ingredient's k strongest pairings.

    A pairing survives if it is in the top k of *either* ingredient, so the
    result stays symmetric: B never disappears from A's list just because A
    is outside B's own top k. The UI never shows more than 50 neighbours, so
    k=50 drops only pairings nobody can see (64% of them) and keeps the
    CSVs, the API snapshot and the Aura load small.
    """
    by_ingredient = defaultdict(list)
    for idx, pair in enumerate(pairings):
        by_ingredient[pair['ingredient_a']].append(idx)
        by_ingredient[pair['ingredient_b']].append(idx)

    keep = set()
    for indices in by_ingredient.values():
        indices.sort(key=lambda i: -pairings[i]['score'])
        keep.update(indices[:k])

    pruned = [pairings[i] for i in sorted(keep)]
    logger.info(f"Kept {len(pruned)} of {len(pairings)} pairings (top {k} per ingredient)")
    return pruned


def annotate(ingredients: list, compounds: list, ingredient_compounds: list):
    """Attach dataset-level statistics used by the API and UI.

    `idf` (per compound) and `idf_norm` (per ingredient) let the API compute
    the exact pairing score for any two ingredients at query time, which the
    flavour-bridge feature needs for pairs that were pruned or never stored.
    """
    ing_compounds = build_ingredient_compound_map(ingredient_compounds)
    freq = scoring.compound_frequencies(ing_compounds)
    idf = scoring.compute_idf(ing_compounds)
    generic = scoring.find_generic_profile_ingredients(ing_compounds)

    for comp in compounds:
        comp['ingredient_count'] = freq.get(comp['id'], 0)
        comp['idf'] = idf.get(comp['id'], 0.0)
    for ing in ingredients:
        ing['generic_profile'] = ing['id'] in generic
        ing['idf_norm'] = math.sqrt(sum(idf[c] ** 2 for c in ing_compounds.get(ing['id'], ())))


def generate_neo4j_csvs(
    ingredients: list,
    compounds: list,
    categories: list,
    taste_profiles: list,
    ingredient_compounds: list,
    pairings: list
):
    """Generate CSV files for Neo4j LOAD CSV import."""

    ensure_directories()

    # 1. Ingredients CSV
    ing_fields = ['id', 'name', 'category', 'subcategory', 'aliases', 'generic_profile', 'idf_norm']
    ing_rows = []
    for ing in ingredients:
        ing_rows.append({
            'id': ing['id'],
            'name': ing['name'],
            'category': ing['category'],
            'subcategory': ing.get('subcategory', ''),
            'aliases': ';'.join(ing.get('aliases', [])),  # Semi-colon separated
            'generic_profile': str(bool(ing.get('generic_profile'))).lower(),
            'idf_norm': round(ing.get('idf_norm', 0.0), 6),
        })
    save_csv(ing_rows, NEO4J_DIR / "ingredients.csv", ing_fields)

    # 2. Compounds CSV
    # FlavorDB provides no molecular formulas, so there is no formula column
    comp_fields = ['id', 'name', 'common_name', 'odor_description', 'odor_notes', 'taste_profiles', 'ingredient_count', 'idf']
    comp_rows = []
    for comp in compounds:
        comp_rows.append({
            'id': comp['id'],
            'name': comp['name'],
            'common_name': comp.get('common_name', ''),
            'odor_description': comp.get('odor_description', ''),
            'odor_notes': ';'.join(comp.get('odor_notes', [])),
            'taste_profiles': ';'.join(comp.get('taste_profiles', [])),
            'ingredient_count': comp.get('ingredient_count', 0),
            'idf': round(comp.get('idf', 0.0), 6),
        })
    save_csv(comp_rows, NEO4J_DIR / "compounds.csv", comp_fields)

    # 3. Categories CSV
    cat_fields = ['id', 'name', 'parent_id']
    cat_rows = []
    for cat in categories:
        cat_rows.append({
            'id': cat['id'],
            'name': cat['name'],
            'parent_id': cat.get('parent_id', ''),
        })
    save_csv(cat_rows, NEO4J_DIR / "categories.csv", cat_fields)

    # 4. Taste Profiles CSV
    taste_fields = ['id', 'name', 'description']
    taste_rows = []
    for tp in taste_profiles:
        taste_rows.append({
            'id': tp['id'],
            'name': tp['name'],
            'description': tp.get('description', ''),
        })
    save_csv(taste_rows, NEO4J_DIR / "taste_profiles.csv", taste_fields)

    # 5. CONTAINS relationships (ingredient -> compound)
    # FlavorDB records presence only, so CONTAINS carries no concentration.
    contains_fields = ['ingredient_id', 'compound_id', 'source']
    contains_rows = []
    for rel in ingredient_compounds:
        contains_rows.append({
            'ingredient_id': rel['ingredient_id'],
            'compound_id': rel['compound_id'],
            'source': rel.get('source', 'flavordb'),
        })
    save_csv(contains_rows, NEO4J_DIR / "contains.csv", contains_fields)

    # 6. BELONGS_TO relationships (ingredient -> category)
    belongs_fields = ['ingredient_id', 'category_id']
    belongs_rows = []
    seen = set()
    for ing in ingredients:
        cat_id = ing['category'].lower().replace(' ', '-')
        key = (ing['id'], cat_id)
        if key not in seen:
            belongs_rows.append({
                'ingredient_id': ing['id'],
                'category_id': cat_id,
            })
            seen.add(key)
    save_csv(belongs_rows, NEO4J_DIR / "belongs_to.csv", belongs_fields)

    # 7. HAS_PROFILE relationships (compound -> taste profile)
    profile_fields = ['compound_id', 'taste_profile_id', 'intensity']
    profile_rows = []
    for comp in compounds:
        for tp in comp.get('taste_profiles', []):
            profile_rows.append({
                'compound_id': comp['id'],
                'taste_profile_id': tp,
                'intensity': 0.7,  # Default intensity
            })
    save_csv(profile_rows, NEO4J_DIR / "has_profile.csv", profile_fields)

    # 8. PAIRS_WITH relationships (ingredient -> ingredient)
    pairs_fields = ['ingredient_a', 'ingredient_b', 'score', 'shared_compounds', 'key_compounds', 'explanation']
    pairs_rows = []
    for pair in pairings:
        pairs_rows.append({
            'ingredient_a': pair['ingredient_a'],
            'ingredient_b': pair['ingredient_b'],
            'score': pair['score'],
            'shared_compounds': pair['shared_compounds'],
            'key_compounds': ';'.join(pair['key_compounds']),
            'explanation': pair['explanation'],
        })
    save_csv(pairs_rows, NEO4J_DIR / "pairs_with.csv", pairs_fields)

    logger.info("Neo4j CSV generation complete!")


def load_from_neo4j_csvs() -> tuple[list, list, list, list, list]:
    """
    Rebuild the processed structures from the committed data/neo4j/*.csv files.

    data/processed/ is gitignored (it needs a full FlavorDB scrape), so this
    lets the scoring model be re-run on a fresh clone.
    """
    def read(name):
        with open(NEO4J_DIR / name, newline='', encoding='utf-8') as f:
            return list(csv.DictReader(f))

    def split(v):
        return [x for x in (v or '').split(';') if x]

    ingredients = []
    for r in read("ingredients.csv"):
        category, subcategory = normalize.normalize_category(r['category'], r.get('subcategory', ''))
        ingredients.append({
            'id': r['id'], 'name': r['name'], 'category': category, 'subcategory': subcategory,
            'aliases': normalize.clean_aliases(r['name'], split(r.get('aliases'))),
        })

    compounds = []
    for r in read("compounds.csv"):
        # Prefer the already-split notes; fall back to the raw "@" string
        notes = split(r.get('odor_notes')) or normalize.parse_odor(r.get('odor_description', ''))
        compounds.append({
            'id': r['id'], 'name': r['name'], 'common_name': r.get('common_name', ''),
            'odor_description': normalize.format_odor(notes), 'odor_notes': notes,
            'taste_profiles': split(r.get('taste_profiles')),
        })

    counts = Counter(i['category'] for i in ingredients)
    categories = [
        {'id': cat_id, 'name': normalize.CATEGORIES[cat_id], 'parent_id': ''}
        for cat_id in normalize.CATEGORIES if counts.get(cat_id)
    ]
    taste_profiles = [
        {'id': r['id'], 'name': r['name'], 'description': r.get('description', '')}
        for r in read("taste_profiles.csv")
    ]
    ingredient_compounds = [
        {'ingredient_id': r['ingredient_id'], 'compound_id': r['compound_id'],
         'source': r.get('source') or 'flavordb'}
        for r in read("contains.csv")
    ]
    return ingredients, compounds, categories, taste_profiles, ingredient_compounds


def transform_all(
    min_score: float = 0.1,
    min_shared: int = 3,
    top_k: int = 50,
    from_neo4j_csv: bool = False,
):
    """Run full transformation pipeline."""

    if from_neo4j_csv:
        logger.info("Loading committed Neo4j CSVs...")
        ingredients, compounds, categories, taste_profiles, ingredient_compounds = \
            load_from_neo4j_csvs()
    else:
        logger.info("Loading processed data...")
        ingredients = load_json(PROCESSED_DIR / "ingredients.json")
        compounds = load_json(PROCESSED_DIR / "compounds.json")
        categories = load_json(PROCESSED_DIR / "categories.json")
        taste_profiles = load_json(PROCESSED_DIR / "taste_profiles.json")
        ingredient_compounds = load_json(PROCESSED_DIR / "ingredient_compounds.json")

    if not all([ingredients, compounds, ingredient_compounds]):
        logger.error("Missing processed data. Run clean.py first (or pass --from-neo4j-csv).")
        return

    annotate(ingredients, compounds, ingredient_compounds)

    logger.info("Computing pairing scores...")
    pairings = compute_all_pairings(
        ingredients,
        ingredient_compounds,
        compounds,
        min_score=min_score,
        min_shared=min_shared
    )
    if top_k:
        pairings = prune_to_top_k(pairings, top_k)

    if not from_neo4j_csv:
        save_json(pairings, PROCESSED_DIR / "pairings.json")

    logger.info("Generating Neo4j CSV files...")
    generate_neo4j_csvs(
        ingredients,
        compounds,
        categories,
        taste_profiles,
        ingredient_compounds,
        pairings
    )

    # The API's in-memory fallback is built from the CSVs just written
    build_snapshot.build()

    print("\n=== Transformation Summary ===")
    print(f"Ingredients: {len(ingredients)}")
    print(f"Compounds: {len(compounds)}")
    print(f"Ingredient-Compound relations: {len(ingredient_compounds)}")
    print(f"Pairings (score >= {min_score}, shared >= {min_shared}, top {top_k} each): {len(pairings)}")

    if pairings:
        scores = sorted(p['score'] for p in pairings)
        def q(f):
            return scores[min(len(scores) - 1, int(f * len(scores)))]

        ties = Counter(scores).most_common(1)[0]
        print(f"Score distribution: min {scores[0]}, median {q(0.5)}, "
              f"p95 {q(0.95)}, max {scores[-1]}; largest tie: {ties[1]} pairs at {ties[0]}")

        names = {ing['id']: ing['name'] for ing in ingredients}
        print("\nTop 10 Pairings:")
        for pair in sorted(pairings, key=lambda x: -x['score'])[:10]:
            print(f"  {names[pair['ingredient_a']]} + {names[pair['ingredient_b']]}: {pair['score']:.3f}")
            print(f"    {pair['explanation']}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Transform data and compute pairings")
    parser.add_argument(
        "--min-score",
        type=float,
        default=0.1,
        help="Minimum pairing score to include (default: 0.1)"
    )
    parser.add_argument(
        "--min-shared",
        type=int,
        default=3,
        help="Minimum shared compounds to include (default: 3)"
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=50,
        help="Keep each ingredient's k best pairings; 0 keeps all (default: 50)"
    )
    parser.add_argument(
        "--from-neo4j-csv",
        action="store_true",
        help="Re-score from the committed data/neo4j/*.csv instead of data/processed/"
    )

    args = parser.parse_args()

    transform_all(
        min_score=args.min_score,
        min_shared=args.min_shared,
        top_k=args.top_k,
        from_neo4j_csv=args.from_neo4j_csv,
    )
