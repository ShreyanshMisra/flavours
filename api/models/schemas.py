"""
Pydantic Models for API Request/Response Schemas
"""


from pydantic import BaseModel, Field


# Base models
class IngredientBase(BaseModel):
    """Base ingredient information."""
    id: str
    name: str
    category: str
    subcategory: str | None = ""
    # True when FlavorDB lists the same compound set for many unrelated
    # ingredients, so this ingredient's pairings are approximate.
    generic_profile: bool = False


class IngredientDetail(IngredientBase):
    """Detailed ingredient information including aliases."""
    aliases: list[str] = []


class CompoundBase(BaseModel):
    """Base compound information."""
    id: str
    name: str
    common_name: str | None = ""


class CompoundDetail(CompoundBase):
    """Detailed compound information."""
    odor_description: str | None = ""
    odor_notes: list[str] = []
    taste_profiles: list[str] = []
    ingredient_count: int | None = None


class CompoundInIngredient(CompoundBase):
    """Compound found in an ingredient.

    FlavorDB records which compounds occur, not how much, so instead of a
    concentration each compound carries how many ingredients contain it:
    the lower the count, the more distinctive the compound.
    """
    odor_description: str | None = ""
    odor_notes: list[str] = []
    ingredient_count: int | None = None


# Pairing models
class Pairing(BaseModel):
    """Pairing recommendation."""
    id: str
    name: str
    category: str
    score: float = Field(..., ge=0, le=1)
    shared_compounds: int
    key_compounds: list[str] = []
    explanation: str


class SharedCompound(BaseModel):
    """Shared compound between two ingredients."""
    id: str
    name: str
    common_name: str | None = ""
    odor_description: str | None = ""
    odor_notes: list[str] = []
    ingredient_count: int | None = None


class ComparisonResult(BaseModel):
    """Result of comparing two ingredients."""
    ingredient_1: IngredientBase
    ingredient_2: IngredientBase
    shared_compounds: list[SharedCompound]
    pairing_score: float | None = None
    shared_count: int
    explanation: str | None = None


# Category and taste profile models
class Category(BaseModel):
    """Ingredient category."""
    id: str
    name: str
    count: int = 0


# Graph exploration models
class GraphNode(BaseModel):
    """Node in the graph visualization."""
    id: str
    name: str
    category: str | None = None
    type: str = "ingredient"  # ingredient, compound, category


class GraphLink(BaseModel):
    """Link between nodes in graph visualization."""
    source: str
    target: str
    score: float | None = None
    type: str = "pairs_with"  # pairs_with, contains, belongs_to


class GraphData(BaseModel):
    """Graph data for visualization."""
    nodes: list[GraphNode]
    links: list[GraphLink]


class SurprisePairing(BaseModel):
    """Unexpected pairing between different categories."""
    ingredient_1: IngredientBase
    ingredient_2: IngredientBase
    score: float
    key_compounds: list[str] = []
    explanation: str


class BridgeLink(BaseModel):
    """How strongly a bridge ingredient pairs with one of the inputs."""
    id: str
    name: str
    score: float
    shared: int


class Bridge(BaseModel):
    """An ingredient that pairs with every selected input."""
    ingredient: IngredientBase
    bridge_score: float  # geometric mean of the per-input pairing scores
    links: list[BridgeLink]
    common_compounds: list[str] = []  # in the bridge AND every input


class PathStep(BaseModel):
    """One pairing along a chemical path."""
    score: float
    key_compounds: list[str] = []


class ChemicalPath(BaseModel):
    """Shortest chain of pairings between two ingredients."""
    nodes: list[GraphNode]
    links: list[PathStep]


# Stats models
class DatabaseStats(BaseModel):
    """Database statistics."""
    ingredients: int
    compounds: int
    contains_relationships: int
    pairings: int


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    database: str  # backend serving requests: "neo4j" or "snapshot"
    neo4j: str | None = None  # connected | checking | unreachable | stale | not configured | disabled
    message: str | None = None
