"""
Build the API's read-only fallback snapshot.

Packs data/neo4j/*.csv into api/data/graph_snapshot.json.gz. When Neo4j is
unreachable (Aura paused, network trouble, or no credentials configured), the
API serves the same graph from this file. It lives under api/ because Render
and the Dockerfile only ship that directory.

Usage:
    python etl/build_snapshot.py
"""

import csv
import gzip
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent
NEO4J_DIR = ROOT / "data" / "neo4j"
SNAPSHOT_PATH = ROOT / "api" / "data" / "graph_snapshot.json.gz"

SNAPSHOT_VERSION = 1


def _read(name: str) -> list[dict]:
    with open(NEO4J_DIR / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _split(value: str) -> list[str]:
    return [x for x in (value or "").split(";") if x]


def build(path: Path | None = None) -> Path:
    path = path or SNAPSHOT_PATH
    ingredients = [
        {
            "id": r["id"],
            "name": r["name"],
            "category": r["category"],
            "subcategory": r.get("subcategory") or "",
            "aliases": _split(r.get("aliases")),
            "generic_profile": (r.get("generic_profile") or "").lower() == "true",
            "idf_norm": float(r.get("idf_norm") or 0),
        }
        for r in _read("ingredients.csv")
    ]

    compounds = [
        {
            "id": r["id"],
            "name": r["name"],
            "common_name": r.get("common_name") or "",
            "odor_description": r.get("odor_description") or "",
            "odor_notes": _split(r.get("odor_notes")),
            "taste_profiles": _split(r.get("taste_profiles")),
            "ingredient_count": int(r.get("ingredient_count") or 0),
            "idf": float(r.get("idf") or 0),
        }
        for r in _read("compounds.csv")
    ]

    contains: dict[str, list[str]] = {}
    for r in _read("contains.csv"):
        contains.setdefault(r["ingredient_id"], []).append(r["compound_id"])

    pairs = [
        [
            r["ingredient_a"],
            r["ingredient_b"],
            float(r["score"]),
            int(r["shared_compounds"]),
            _split(r.get("key_compounds")),
            r.get("explanation") or "",
        ]
        for r in _read("pairs_with.csv")
    ]

    snapshot = {
        "version": SNAPSHOT_VERSION,
        "ingredients": ingredients,
        "compounds": compounds,
        "categories": [
            {"id": r["id"], "name": r["name"]} for r in _read("categories.csv")
        ],
        "contains": contains,
        "pairs": pairs,
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 keeps the file byte-identical across rebuilds of the same data
    with gzip.GzipFile(path, "wb", compresslevel=9, mtime=0) as f:
        f.write(json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))

    logger.info(f"Saved: {path} ({path.stat().st_size / 1024:.0f} KB, {len(pairs)} pairings)")
    return path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    build()
