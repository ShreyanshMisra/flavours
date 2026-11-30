"""
In-memory read-only graph store.

Serves the same named queries as Neo4j (the constants in neo4j_service.py)
from api/data/graph_snapshot.json.gz, which etl/build_snapshot.py builds from
the same CSVs that are loaded into Neo4j. The dataset is static and small
(935 ingredients, 1,788 compounds, ~57k pairings), so the whole graph fits
comfortably in memory and loads in well under a second.

Routes stay database-agnostic: they call execute_query / execute_single with
a query constant, and this class dispatches on that constant.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import random
import re
import time
from collections.abc import Callable
from pathlib import Path

from services.neo4j_service import (
    CompoundQueries as CQ,
)
from services.neo4j_service import (
    ExploreQueries as EQ,
)
from services.neo4j_service import (
    IngredientQueries as IQ,
)

logger = logging.getLogger(__name__)

SNAPSHOT_PATH = Path(
    os.getenv("GRAPH_SNAPSHOT_PATH", Path(__file__).parent.parent / "data" / "graph_snapshot.json.gz")
)

# Routes escape Lucene syntax for the Neo4j fulltext index; undo that here.
_LUCENE_ESCAPE = re.compile(r"\\(.)")


class UnsupportedQuery(Exception):
    """Raised for queries the snapshot can't answer."""


def _ingredient_row(ing: dict) -> dict:
    return {
        "id": ing["id"],
        "name": ing["name"],
        "category": ing["category"],
        "subcategory": ing["subcategory"],
        "generic_profile": ing["generic_profile"],
    }


class InMemoryStore:
    """Read-only graph built from the bundled snapshot."""

    def __init__(self, path: Path = SNAPSHOT_PATH):
        started = time.perf_counter()
        with gzip.open(path, "rt", encoding="utf-8") as f:
            snap = json.load(f)

        self.ingredients: dict[str, dict] = {i["id"]: i for i in snap["ingredients"]}
        self.compounds: dict[str, dict] = {c["id"]: c for c in snap["compounds"]}
        self.contains: dict[str, set[str]] = {k: set(v) for k, v in snap["contains"].items()}

        self.compound_ingredients: dict[str, list[str]] = {}
        for ing_id, comp_ids in self.contains.items():
            for cid in comp_ids:
                self.compound_ingredients.setdefault(cid, []).append(ing_id)

        # Pairings: keep each one once, index it from both ends.
        # Tuple layout: (a, b, score, shared_count, key_compounds, explanation)
        self.pairs: list[tuple] = [tuple(p) for p in snap["pairs"]]
        self.adjacency: dict[str, list[tuple[str, tuple]]] = {}
        self.pair_lookup: dict[frozenset, tuple] = {}
        for p in self.pairs:
            a, b = p[0], p[1]
            self.adjacency.setdefault(a, []).append((b, p))
            self.adjacency.setdefault(b, []).append((a, p))
            self.pair_lookup[frozenset((a, b))] = p
        for neighbors in self.adjacency.values():
            neighbors.sort(key=lambda n: (-n[1][2], self.ingredients[n[0]]["name"]))

        # Surprise candidates: cross-category, best first
        self.cross_category = sorted(
            (p for p in self.pairs
             if self.ingredients[p[0]]["category"] != self.ingredients[p[1]]["category"]),
            key=lambda p: (-p[2], self.ingredients[p[0]]["name"], self.ingredients[p[1]]["name"]),
        )

        self.ingredients_by_name = sorted(self.ingredients.values(), key=lambda i: i["name"])
        self.categories = snap["categories"]

        # Same shapes as the Cypher in neo4j_service.py: queries that
        # return one row are "single", the rest return lists of rows.
        self._single: dict[str, Callable] = {
            IQ.GET_INGREDIENT: self._get_ingredient,
            IQ.GET_INGREDIENT_COMPOUNDS: self._ingredient_compounds,
            IQ.GET_PAIRINGS: self._pairings,
            IQ.COMPARE_INGREDIENTS: self._compare,
            CQ.GET_COMPOUND: self._get_compound,
            CQ.GET_COMPOUND_INGREDIENTS: self._compound_ingredients,
            EQ.EXPLORE_GRAPH: self._explore_graph,
            EQ.CHEMICAL_PATH: self._chemical_path,
            EQ.GET_STATS: self._get_stats,
            EQ.RANDOM_INGREDIENT: self._random_ingredient,
        }
        self._many: dict[str, Callable] = {
            IQ.LIST_INGREDIENTS: self._list_ingredients,
            IQ.SEARCH_INGREDIENTS: self._search_ingredients,
            EQ.GET_CATEGORIES: self._categories,
            EQ.SURPRISE_POOL: self._surprise_pool,
            EQ.FLAVOUR_BRIDGE: self._flavour_bridge,
        }

        logger.info(
            f"Loaded graph snapshot: {len(self.ingredients)} ingredients, "
            f"{len(self.compounds)} compounds, {len(self.pairs)} pairings "
            f"in {(time.perf_counter() - started) * 1000:.0f} ms"
        )

    # --- Service interface (mirrors Neo4jService) ---------------------------

    def verify_connectivity(self) -> bool:
        return True

    def execute_query(self, query: str, parameters: dict | None = None) -> list:
        handler = self._many.get(query)
        if handler is None:
            raise UnsupportedQuery(query)
        return handler(parameters or {})

    def execute_single(self, query: str, parameters: dict | None = None) -> dict | None:
        handler = self._single.get(query)
        if handler is None:
            raise UnsupportedQuery(query)
        return handler(parameters or {})

    # --- Ingredients --------------------------------------------------------

    def _get_ingredient(self, p):
        ing = self.ingredients.get(p["id"])
        if not ing:
            return None
        return {**_ingredient_row(ing), "aliases": ing["aliases"]}

    def _list_ingredients(self, p):
        category = p.get("category")
        rows = [i for i in self.ingredients_by_name if category is None or i["category"] == category]
        skip, limit = p.get("skip", 0), p.get("limit", 50)
        return [_ingredient_row(i) for i in rows[skip:skip + limit]]

    def _search_ingredients(self, p):
        term = _LUCENE_ESCAPE.sub(r"\1", p["search"]).strip().lower()
        if not term:
            return []

        def rank(ing) -> float | None:
            names = [ing["name"].lower(), *(a.lower() for a in ing["aliases"])]
            best = None
            for name in names:
                if name == term:
                    score = 4.0
                elif name.startswith(term):
                    score = 3.0
                elif any(word.startswith(term) for word in re.split(r"[\s\-/,()]+", name)):
                    score = 2.0
                elif term in name:
                    score = 1.0
                else:
                    continue
                best = score if best is None else max(best, score)
            return best

        scored = [(rank(i), i) for i in self.ingredients.values()]
        hits = sorted(
            ((s, i) for s, i in scored if s is not None),
            key=lambda x: (-x[0], len(x[1]["name"]), x[1]["name"]),
        )
        return [{**_ingredient_row(i), "score": s} for s, i in hits[:p.get("limit", 50)]]

    def _compound_row(self, cid: str) -> dict:
        c = self.compounds[cid]
        return {
            "id": c["id"],
            "name": c["name"],
            "common_name": c["common_name"],
            "odor_description": c["odor_description"],
            "odor_notes": c["odor_notes"],
            "ingredient_count": c["ingredient_count"],
        }

    def _by_rarity(self, compound_ids) -> list[dict]:
        rows = [self._compound_row(cid) for cid in compound_ids if cid in self.compounds]
        rows.sort(key=lambda r: (r["ingredient_count"], r["name"]))
        return rows

    def _ingredient_compounds(self, p):
        if p["id"] not in self.ingredients:
            return None
        return {
            "ingredient_id": p["id"],
            "compounds": self._by_rarity(self.contains.get(p["id"], ())),
        }

    def _compare(self, p):
        a, b = self.ingredients.get(p["id1"]), self.ingredients.get(p["id2"])
        if not a or not b:
            return None
        shared = self.contains.get(a["id"], set()) & self.contains.get(b["id"], set())
        pair = self.pair_lookup.get(frozenset((a["id"], b["id"])))
        return {
            "ingredient_1": _ingredient_row(a),
            "ingredient_2": _ingredient_row(b),
            "pairing_score": pair[2] if pair else None,
            "explanation": pair[5] if pair else None,
            "shared_compounds": self._by_rarity(shared),
        }

    @staticmethod
    def _pair_fields(p: tuple) -> dict:
        return {
            "score": p[2],
            "shared_compounds": p[3],
            "key_compounds": p[4],
            "explanation": p[5],
        }

    def _pairings(self, p):
        if p["id"] not in self.ingredients:
            return None
        rows = []
        for other_id, pair in self.adjacency.get(p["id"], ()):
            if pair[2] < p["min_score"]:
                break  # sorted by score
            other = self.ingredients[other_id]
            rows.append({
                "id": other_id,
                "name": other["name"],
                "category": other["category"],
                **self._pair_fields(pair),
            })
            if len(rows) >= p["limit"]:
                break
        return {"ingredient_id": p["id"], "pairings": rows}

    # --- Compounds ----------------------------------------------------------

    def _get_compound(self, p):
        return self.compounds.get(p["id"])

    def _compound_ingredients(self, p):
        if p["id"] not in self.compounds:
            return None
        ids = self.compound_ingredients.get(p["id"], [])
        rows = sorted((self.ingredients[i] for i in ids), key=lambda i: i["name"])
        return {
            "compound_id": p["id"],
            "ingredients": [_ingredient_row(i) for i in rows[:p.get("limit", 50)]],
        }

    # --- Explore ------------------------------------------------------------

    def _categories(self, _):
        counts: dict[str, int] = {}
        for ing in self.ingredients.values():
            counts[ing["category"]] = counts.get(ing["category"], 0) + 1
        rows = [
            {"id": c["id"], "name": c["name"], "count": counts.get(c["id"], 0)}
            for c in self.categories if counts.get(c["id"], 0) > 0
        ]
        return sorted(rows, key=lambda r: -r["count"])

    def _surprise_pool(self, p):
        rows = []
        for pair in self.cross_category:
            if pair[2] < p["min_score"] or len(rows) >= p["pool"]:
                break
            a, b = self.ingredients[pair[0]], self.ingredients[pair[1]]
            if a["generic_profile"] or b["generic_profile"]:
                continue
            rows.append({
                "id1": a["id"], "name1": a["name"], "category1": a["category"],
                "id2": b["id"], "name2": b["name"], "category2": b["category"],
                "score": pair[2], "key_compounds": pair[4], "explanation": pair[5],
            })
        return rows

    def _flavour_bridge(self, p):
        """Same model as FLAVOUR_BRIDGE in neo4j_service.py."""
        ids = p["ids"]
        if any(i not in self.ingredients for i in ids):
            return []

        # Accumulate (shared, dot, mass) for every candidate/input pair by
        # walking input -> compound -> candidate, like the Cypher does
        per_input: dict[str, dict[str, list]] = {}
        for i in ids:
            acc: dict[str, list] = {}
            for cid in self.contains.get(i, ()):
                w = self.compounds[cid]["idf"]
                for x in self.compound_ingredients.get(cid, ()):
                    if x in ids or self.ingredients[x]["generic_profile"]:
                        continue
                    stats = acc.setdefault(x, [0, 0.0, 0.0])
                    stats[0] += 1
                    stats[1] += w * w
                    stats[2] += w
            per_input[i] = acc

        candidates = []
        for x in set.intersection(*(set(acc) for acc in per_input.values())):
            links = []
            for i in ids:
                shared, dot, mass = per_input[i][x]
                norm = self.ingredients[x]["idf_norm"] * self.ingredients[i]["idf_norm"]
                score = dot / norm * mass / (mass + p["evidence_k"]) if norm else 0.0
                if shared < p["min_shared"] or score < p["min_score"]:
                    break
                links.append({"id": i, "name": self.ingredients[i]["name"],
                              "score": score, "shared": shared})
            else:
                product = 1.0
                for link in links:
                    product *= link["score"]
                candidates.append((product ** (1.0 / len(links)), x, links))

        candidates.sort(key=lambda c: (-c[0], self.ingredients[c[1]]["name"]))
        rows = []
        for bridge_score, x, links in candidates[:p["limit"]]:
            common = set(self.contains.get(x, ()))
            for i in ids:
                common &= self.contains.get(i, set())
            named = [
                self.compounds[c] for c in common
                if not self.compounds[c]["name"].startswith(("CID ", "CHEBI:"))
            ]
            named.sort(key=lambda c: (-c["idf"], c["name"]))
            rows.append({
                "ingredient": _ingredient_row(self.ingredients[x]),
                "links": links,
                "bridge_score": bridge_score,
                "common_compounds": [c["name"] for c in named[:3]],
            })
        return rows

    def _chemical_path(self, p):
        """Same rule as CHEMICAL_PATH: shortest, then strongest weakest link."""
        source, target = p["source"], p["target"]
        if source not in self.ingredients or target not in self.ingredients:
            return None
        empty = {"source": source, "target": target, "nodes": [], "links": []}

        # BFS layers (max 4 hops), remembering every shortest predecessor
        depth = {source: 0}
        parents: dict[str, list[tuple[str, tuple]]] = {}
        frontier = [source]
        for d in range(1, 5):
            nxt = []
            for u in frontier:
                for v, pair in self.adjacency.get(u, ()):
                    if v not in depth:
                        depth[v] = d
                        nxt.append(v)
                    if depth[v] == d:
                        parents.setdefault(v, []).append((u, pair))
            if target in depth:
                break
            frontier = nxt
        if target not in depth or target == source:
            return empty

        # Enumerate every shortest path back from the target
        best = None

        def walk(node, nodes, pairs):
            nonlocal best
            if node == source:
                path_nodes = [source] + nodes[::-1]
                path_pairs = pairs[::-1]
                scores = [pair[2] for pair in path_pairs]
                total = 0.0
                for sc in scores:  # same summation order as the Cypher reduce()
                    total += sc
                rank = (-min(scores), -total, "".join(n + "/" for n in path_nodes))
                if best is None or rank < best[0]:
                    best = (rank, path_nodes, path_pairs)
                return
            for parent, pair in parents.get(node, ()):
                walk(parent, nodes + [node], pairs + [pair])

        walk(target, [], [])
        _, path_nodes, pairs = best
        return {
            "source": source,
            "target": target,
            "nodes": [
                {"id": n, "name": self.ingredients[n]["name"], "category": self.ingredients[n]["category"]}
                for n in path_nodes
            ],
            "links": [{"score": pair[2], "key_compounds": pair[4]} for pair in pairs],
        }

    def _top_neighbors(self, center: str, min_score: float, limit: int) -> list[tuple[str, float]]:
        out = []
        for other_id, pair in self.adjacency.get(center, ()):
            if pair[2] < min_score or len(out) >= limit:
                break
            out.append((other_id, pair[2]))
        return out

    def _explore_graph(self, p):
        center = self.ingredients.get(p["center"])
        if not center:
            return None
        neighbors = [
            {
                "id": other_id,
                "name": self.ingredients[other_id]["name"],
                "category": self.ingredients[other_id]["category"],
                "score": score,
            }
            for other_id, score in self._top_neighbors(center["id"], p["min_score"], p["limit"])
        ]
        ids = sorted(n["id"] for n in neighbors)
        links = []
        for idx, a in enumerate(ids):
            for b in ids[idx + 1:]:
                pair = self.pair_lookup.get(frozenset((a, b)))
                if pair and pair[2] >= p["cross_min_score"]:
                    links.append({"source": a, "target": b, "score": pair[2]})
        return {
            "center": {"id": center["id"], "name": center["name"], "category": center["category"]},
            "neighbors": neighbors,
            "links": links,
        }

    def _get_stats(self, _):
        return {
            "ingredients": len(self.ingredients),
            "compounds": len(self.compounds),
            "contains": sum(len(v) for v in self.contains.values()),
            "pairings": len(self.pairs),
        }

    def _random_ingredient(self, p):
        category = p.get("category")
        min_pairings = p.get("min_pairings", 0)
        include_generic = p.get("include_generic", True)
        pool = [
            i for i in self.ingredients.values()
            if (category is None or i["category"] == category)
            and (include_generic or not i["generic_profile"])
            and len(self.adjacency.get(i["id"], ())) >= min_pairings
        ]
        return _ingredient_row(random.choice(pool)) if pool else None
