"""
Ingredient API Routes

Each endpoint is one datastore query (see the query notes in
services/neo4j_service.py).
"""

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from models.schemas import (
    ComparisonResult,
    CompoundInIngredient,
    IngredientBase,
    IngredientDetail,
    Pairing,
)
from rate_limit import DEFAULT_LIMIT, limiter
from services.datastore import Datastore
from services.neo4j_service import IngredientQueries as Q
from services.neo4j_service import get_db

router = APIRouter(prefix="/ingredients", tags=["ingredients"])

NOT_FOUND = HTTPException(status_code=404, detail="Ingredient not found")

# Lucene fulltext query special characters that must be escaped so user
# input like "rosemary (fresh)" doesn't crash the fulltext index parser
_LUCENE_SPECIAL = re.compile(r'(&&|\|\||[+\-!(){}\[\]^"~*?:\\/])')


def escape_lucene(text: str) -> str:
    """Escape Lucene special characters in a fulltext search term."""
    return _LUCENE_SPECIAL.sub(r'\\\1', text)


@router.get("", response_model=list[IngredientBase])
@limiter.limit(DEFAULT_LIMIT)
def list_ingredients(
    request: Request,
    search: str | None = Query(None, description="Search term for ingredient name"),
    category: str | None = Query(None, description="Filter by category"),
    skip: int = Query(0, ge=0, description="Number of items to skip"),
    limit: int = Query(50, ge=1, le=200, description="Maximum items to return"),
    db: Datastore = Depends(get_db),
):
    """
    List or search ingredients.

    - **search**: Optional search term (uses fulltext index)
    - **category**: Optional category filter
    - **skip**: Pagination offset
    - **limit**: Maximum results (max 200)
    """
    search = search.strip() if search else None
    if search:
        results = db.execute_query(
            Q.SEARCH_INGREDIENTS,
            {"search": escape_lucene(search), "limit": limit},
        )
    else:
        results = db.execute_query(
            Q.LIST_INGREDIENTS,
            {"category": category, "skip": skip, "limit": limit},
        )

    return [IngredientBase(**r) for r in results]


@router.get("/{ingredient_id}", response_model=IngredientDetail)
@limiter.limit(DEFAULT_LIMIT)
def get_ingredient(
    request: Request,
    ingredient_id: str,
    db: Datastore = Depends(get_db),
):
    """Get detailed information about a specific ingredient."""
    result = db.execute_single(Q.GET_INGREDIENT, {"id": ingredient_id})
    if not result:
        raise NOT_FOUND
    return IngredientDetail(**result)


@router.get("/{ingredient_id}/compounds", response_model=list[CompoundInIngredient])
@limiter.limit(DEFAULT_LIMIT)
def get_ingredient_compounds(
    request: Request,
    ingredient_id: str,
    db: Datastore = Depends(get_db),
):
    """
    Get all flavour compounds contained in an ingredient.

    Returns compounds sorted by distinctiveness: compounds found in the fewest
    ingredients first. Each carries `ingredient_count`.
    """
    result = db.execute_single(Q.GET_INGREDIENT_COMPOUNDS, {"id": ingredient_id})
    if not result:
        raise NOT_FOUND
    return [CompoundInIngredient(**c) for c in result["compounds"]]


@router.get("/{ingredient_id}/pairings", response_model=list[Pairing])
@limiter.limit(DEFAULT_LIMIT)
def get_ingredient_pairings(
    request: Request,
    ingredient_id: str,
    min_score: float = Query(0.1, ge=0, le=1, description="Minimum pairing score"),
    limit: int = Query(20, ge=1, le=100, description="Maximum pairings to return"),
    db: Datastore = Depends(get_db),
):
    """
    Get pairing recommendations for an ingredient, best first.

    - **min_score**: Minimum pairing score (0-1)
    - **limit**: Maximum results
    """
    result = db.execute_single(
        Q.GET_PAIRINGS,
        {"id": ingredient_id, "min_score": min_score, "limit": limit},
    )
    if not result:
        raise NOT_FOUND
    return [Pairing(**p) for p in result["pairings"]]


@router.get("/{id1}/compare/{id2}", response_model=ComparisonResult)
@limiter.limit(DEFAULT_LIMIT)
def compare_ingredients(
    request: Request,
    id1: str,
    id2: str,
    db: Datastore = Depends(get_db),
):
    """
    Compare two ingredients: their shared flavour compounds (most distinctive
    first) and their pairing score, if they have one.
    """
    result = db.execute_single(Q.COMPARE_INGREDIENTS, {"id1": id1, "id2": id2})
    if not result:
        raise NOT_FOUND

    return ComparisonResult(
        ingredient_1=IngredientBase(**result["ingredient_1"]),
        ingredient_2=IngredientBase(**result["ingredient_2"]),
        shared_compounds=result["shared_compounds"],
        shared_count=len(result["shared_compounds"]),
        pairing_score=result["pairing_score"],
        explanation=result["explanation"],
    )
