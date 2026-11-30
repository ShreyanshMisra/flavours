"""
Graph Exploration API Routes
"""


import random
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from models.schemas import (
    Bridge,
    Category,
    ChemicalPath,
    DatabaseStats,
    GraphData,
    GraphLink,
    GraphNode,
    IngredientBase,
    PathStep,
    SurprisePairing,
)
from rate_limit import DEFAULT_LIMIT, limiter
from services.datastore import Datastore
from services.neo4j_service import ExploreQueries as Q
from services.neo4j_service import IngredientQueries as IQ
from services.neo4j_service import get_db

router = APIRouter(prefix="/explore", tags=["explore"])

# Mirrors etl/scoring.py (api/ ships without etl/, so the constants are repeated;
# tests/test_scoring.py checks they stay in sync)
EVIDENCE_K = 15
MIN_PAIR_SCORE = 0.1
MIN_SHARED = 3


@router.get("/categories", response_model=list[Category])
@limiter.limit(DEFAULT_LIMIT)
def list_categories(request: Request, db: Datastore = Depends(get_db)):
    """List ingredient categories with counts, largest first."""
    return [Category(**r) for r in db.execute_query(Q.GET_CATEGORIES)]


# Pairs of categories too close for a cross-category pairing to be a surprise
RELATED_CATEGORIES = [
    {"herb", "spice"}, {"herb", "vegetable"},  # FlavorDB files garlic and chive under different ones
    {"botanical", "herb"}, {"botanical", "spice"},
    {"alcohol", "beverage"},
]
SURPRISE_POOL = 300
_WORD = re.compile(r"[a-z]+")


def _is_surprising(r: dict) -> bool:
    if {r["category1"], r["category2"]} in RELATED_CATEGORIES:
        return False
    # "Beans" + "Green Beans" crosses categories but surprises nobody
    return not (set(_WORD.findall(r["name1"].lower())) & set(_WORD.findall(r["name2"].lower())))


@router.get("/surprise", response_model=list[SurprisePairing])
@limiter.limit(DEFAULT_LIMIT)
def get_surprise_pairings(
    request: Request,
    min_score: float = Query(0.3, ge=0, le=1, description="Minimum pairing score"),
    limit: int = Query(6, ge=1, le=50, description="Maximum pairings to return"),
    seed: int | None = Query(
        None,
        description="Shuffle: sample from the strongest few hundred surprising "
                    "pairings with this seed. Omit for the top ones."
    ),
    db: Datastore = Depends(get_db),
):
    """
    Unexpected but chemically strong pairings: ingredients from unrelated
    categories that share distinctive compounds. Each ingredient appears at
    most once per response. The same seed always returns the same sample,
    so responses stay cacheable.
    """
    pool = db.execute_query(Q.SURPRISE_POOL, {"min_score": min_score, "pool": SURPRISE_POOL})
    candidates = [r for r in pool if _is_surprising(r)]
    if seed is not None:
        random.Random(seed).shuffle(candidates)

    picked, used = [], set()
    for r in candidates:
        if r["id1"] in used or r["id2"] in used:
            continue
        used.update((r["id1"], r["id2"]))
        picked.append(r)
        if len(picked) >= limit:
            break

    return [
        SurprisePairing(
            ingredient_1=IngredientBase(id=r["id1"], name=r["name1"], category=r["category1"]),
            ingredient_2=IngredientBase(id=r["id2"], name=r["name2"], category=r["category2"]),
            score=r["score"],
            key_compounds=r.get("key_compounds") or [],
            explanation=r.get("explanation") or "",
        )
        for r in picked
    ]


@router.get("/bridge", response_model=list[Bridge])
@limiter.limit(DEFAULT_LIMIT)
def get_flavour_bridge(
    request: Request,
    ids: str = Query(..., description="2 or 3 comma-separated ingredient IDs"),
    limit: int = Query(10, ge=1, le=30, description="Maximum bridges to return"),
    db: Datastore = Depends(get_db),
):
    """
    Flavour bridge: ingredients that pair with every selected ingredient.

    A two-hop graph query (input -> shared compound -> candidate) that scores
    each candidate against each input with the same IDF-weighted model as the
    stored pairings, so it also finds bridges between ingredients whose
    direct pairing is weak. Ranked by the geometric mean of the per-input
    scores, which rewards bridges that suit all inputs, not just one.
    """
    id_list = list(dict.fromkeys(i.strip() for i in ids.split(",") if i.strip()))
    if not 2 <= len(id_list) <= 3:
        raise HTTPException(status_code=400, detail="Pick 2 or 3 different ingredients")

    rows = db.execute_query(Q.FLAVOUR_BRIDGE, {
        "ids": id_list,
        "limit": limit,
        "min_score": MIN_PAIR_SCORE,
        "min_shared": MIN_SHARED,
        "evidence_k": EVIDENCE_K,
    })
    if not rows:
        for ing_id in id_list:
            if not db.execute_single(IQ.GET_INGREDIENT, {"id": ing_id}):
                raise HTTPException(status_code=404, detail=f"Ingredient not found: {ing_id}")

    bridges = [
        Bridge(
            ingredient=IngredientBase(**r["ingredient"]),
            bridge_score=round(r["bridge_score"], 4),
            links=[{**link, "score": round(link["score"], 4)} for link in r["links"]],
            common_compounds=r["common_compounds"],
        )
        for r in rows
    ]
    bridges.sort(key=lambda b: (-b.bridge_score, b.ingredient.name))
    return bridges


@router.get("/path", response_model=ChemicalPath)
@limiter.limit(DEFAULT_LIMIT)
def get_chemical_path(
    request: Request,
    source: str = Query(..., description="Start ingredient ID"),
    target: str = Query(..., description="End ingredient ID"),
    db: Datastore = Depends(get_db),
):
    """
    Chemical path: the shortest chain of pairings linking two ingredients
    (up to 4 hops), choosing, among equally short chains, the one whose
    weakest pairing is strongest. Empty when no chain exists within 4 hops.
    """
    if source == target:
        raise HTTPException(status_code=400, detail="Pick two different ingredients")

    result = db.execute_single(Q.CHEMICAL_PATH, {"source": source, "target": target})
    if not result:
        raise HTTPException(status_code=404, detail="Ingredient not found")

    return ChemicalPath(
        nodes=[GraphNode(**n) for n in result["nodes"]],
        links=[PathStep(score=link["score"], key_compounds=link.get("key_compounds") or [])
               for link in result["links"]],
    )


@router.get("/graph", response_model=GraphData)
@limiter.limit(DEFAULT_LIMIT)
def get_graph_data(
    request: Request,
    center: str = Query(..., description="Center ingredient ID"),
    min_score: float = Query(0.15, ge=0, le=1, description="Minimum pairing score"),
    limit: int = Query(20, ge=1, le=50, description="Maximum neighbors to return"),
    cross_min_score: float = Query(
        0.3, ge=0, le=1,
        description="Minimum score for links between neighbors (kept stricter "
                    "than min_score so the graph isn't a hairball)"
    ),
    db: Datastore = Depends(get_db),
):
    """
    Graph data for a force-directed visualization centred on an ingredient:
    the centre, its top pairings (best first), and the pairings among those
    neighbours. Neighbour-to-neighbour links never use a looser threshold than
    the centre's spokes.
    """
    result = db.execute_single(Q.EXPLORE_GRAPH, {
        "center": center,
        "min_score": min_score,
        "limit": limit,
        "cross_min_score": max(min_score, cross_min_score),
    })
    if not result:
        raise HTTPException(status_code=404, detail="Ingredient not found")

    c = result["center"]
    nodes = [GraphNode(id=c["id"], name=c["name"], category=c["category"])]
    links = []
    for n in result["neighbors"]:
        nodes.append(GraphNode(id=n["id"], name=n["name"], category=n.get("category")))
        links.append(GraphLink(source=c["id"], target=n["id"], score=n.get("score", 0)))
    for link in result["links"]:
        links.append(GraphLink(**link))

    return GraphData(nodes=nodes, links=links)


@router.get("/stats", response_model=DatabaseStats)
@limiter.limit(DEFAULT_LIMIT)
def get_database_stats(request: Request, db: Datastore = Depends(get_db)):
    """Counts of ingredients, compounds, and relationships."""
    result = db.execute_single(Q.GET_STATS) or {}
    return DatabaseStats(
        ingredients=result.get("ingredients", 0),
        compounds=result.get("compounds", 0),
        contains_relationships=result.get("contains", 0),
        pairings=result.get("pairings", 0),
    )


@router.get("/random", response_model=IngredientBase)
@limiter.limit(DEFAULT_LIMIT)
def get_random_ingredient(
    request: Request,
    category: str | None = Query(None, description="Optional category filter"),
    min_pairings: int = Query(
        0, ge=0, le=100,
        description="Only pick ingredients with at least this many pairings "
                    "(so a random graph is never empty)"
    ),
    include_generic: bool = Query(
        True,
        description="Include ingredients with a generic placeholder compound "
                    "profile (their neighbourhoods are near-identical)"
    ),
    db: Datastore = Depends(get_db),
):
    """A random ingredient, for "I'm feeling lucky" features."""
    result = db.execute_single(Q.RANDOM_INGREDIENT, {
        "category": category,
        "min_pairings": min_pairings,
        "include_generic": include_generic,
    })
    if not result:
        raise HTTPException(status_code=404, detail="No ingredients found")
    return IngredientBase(**result)
