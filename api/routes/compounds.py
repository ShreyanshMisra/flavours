"""
Compound API Routes
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from models.schemas import CompoundDetail, IngredientBase
from rate_limit import DEFAULT_LIMIT, limiter
from services.datastore import Datastore
from services.neo4j_service import CompoundQueries as Q
from services.neo4j_service import get_db

router = APIRouter(prefix="/compounds", tags=["compounds"])

NOT_FOUND = HTTPException(status_code=404, detail="Compound not found")


@router.get("/{compound_id}", response_model=CompoundDetail)
@limiter.limit(DEFAULT_LIMIT)
def get_compound(
    request: Request,
    compound_id: str,
    db: Datastore = Depends(get_db),
):
    """Get detailed information about a specific flavour compound."""
    result = db.execute_single(Q.GET_COMPOUND, {"id": compound_id})
    if not result:
        raise NOT_FOUND
    return CompoundDetail(**result)


@router.get("/{compound_id}/ingredients", response_model=list[IngredientBase])
@limiter.limit(DEFAULT_LIMIT)
def get_compound_ingredients(
    request: Request,
    compound_id: str,
    limit: int = Query(50, ge=1, le=1000, description="Maximum ingredients to return"),
    db: Datastore = Depends(get_db),
):
    """Get the ingredients that contain a compound, sorted by name."""
    result = db.execute_single(Q.GET_COMPOUND_INGREDIENTS, {"id": compound_id, "limit": limit})
    if not result:
        raise NOT_FOUND
    return [IngredientBase(**i) for i in result["ingredients"]]
