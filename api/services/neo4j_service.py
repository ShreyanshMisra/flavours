"""
Neo4j Database Service

Owns the Neo4j driver. Connection timeouts are deliberately tight: when Aura
is paused or unreachable we would rather fail in a few seconds and let
services/datastore.py serve the in-memory snapshot than leave a visitor
waiting on a socket.
"""

import os
from collections.abc import Generator
from contextlib import contextmanager

from dotenv import load_dotenv
from neo4j import Driver, GraphDatabase, Session

# Load environment variables
load_dotenv()

# Neo4j connection settings. With no password configured the API runs from
# the bundled snapshot only (handy for local demos and CI).
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", None)

CONNECTION_TIMEOUT = float(os.getenv("NEO4J_CONNECTION_TIMEOUT", "5"))
ACQUISITION_TIMEOUT = float(os.getenv("NEO4J_ACQUISITION_TIMEOUT", "10"))
# Bounds the driver's internal retry loop for managed transactions
MAX_RETRY_TIME = float(os.getenv("NEO4J_MAX_RETRY_TIME", "5"))


def neo4j_configured() -> bool:
    return bool(NEO4J_PASSWORD)


class Neo4jService:
    """Thin wrapper around a pooled Neo4j driver."""

    def __init__(self):
        if not NEO4J_PASSWORD:
            raise ValueError("NEO4J_PASSWORD is not set")
        self._driver: Driver | None = GraphDatabase.driver(
            NEO4J_URI,
            auth=(NEO4J_USER, NEO4J_PASSWORD),
            max_connection_lifetime=3600,
            max_connection_pool_size=50,
            connection_timeout=CONNECTION_TIMEOUT,
            connection_acquisition_timeout=ACQUISITION_TIMEOUT,
            max_transaction_retry_time=MAX_RETRY_TIME,
        )

    @property
    def driver(self) -> Driver:
        return self._driver

    def close(self):
        if self._driver:
            self._driver.close()
            self._driver = None

    def verify_connectivity(self) -> bool:
        """Check that the database answers a real (cheap) read query.

        A query, not just a handshake, so that the keep-warm ping counts as
        activity and stops Aura Free from auto-pausing.
        """
        try:
            self.execute_single("MATCH (i:Ingredient) RETURN count(i) AS n")
            return True
        except Exception:
            return False

    @contextmanager
    def get_session(self) -> Generator[Session, None, None]:
        """Get a database session with automatic cleanup."""
        session = self._driver.session(database=NEO4J_DATABASE)
        try:
            yield session
        finally:
            session.close()

    def execute_query(self, query: str, parameters: dict = None) -> list:
        """Execute a read query and return results as list of dicts.

        Uses a managed transaction so transient failures (e.g. stale pooled
        connections after the Aura instance idles) are retried automatically
        instead of surfacing as 500s.
        """
        with self.get_session() as session:
            return session.execute_read(
                lambda tx: [record.data() for record in tx.run(query, parameters or {})]
            )

    def execute_single(self, query: str, parameters: dict = None) -> dict | None:
        """Execute a read query and return single result or None."""
        def work(tx):
            record = tx.run(query, parameters or {}).single()
            return record.data() if record else None

        with self.get_session() as session:
            return session.execute_read(work)


# Re-exported so existing imports (`from services.neo4j_service import get_db`)
# keep working; the datastore decides between Neo4j and the snapshot.
def get_db():
    from services.datastore import get_datastore
    yield get_datastore()


# Query helpers
#
# Each endpoint is answered by ONE query, because every Render -> Aura round
# trip costs real latency. Queries that need to distinguish "not found" from
# "found, but empty" anchor on the ingredient with MATCH (no row = 404) and
# gather the rest with OPTIONAL MATCH + collect().

_COMPOUND_FIELDS = (
    "{.id, .name, .common_name, .odor_description, .odor_notes, .ingredient_count}"
)
_INGREDIENT_FIELDS = (
    "{.id, .name, .category, .subcategory, generic_profile: coalesce({v}.generic_profile, false)}"
)


def _ingredient_map(var: str) -> str:
    return var + " " + _INGREDIENT_FIELDS.replace("{v}", var)


class IngredientQueries:
    """Cypher queries for ingredient operations."""

    LIST_INGREDIENTS = """
        MATCH (i:Ingredient)
        WHERE $category IS NULL OR i.category = $category
        RETURN i.id as id, i.name as name,
               i.category as category, i.subcategory as subcategory,
               coalesce(i.generic_profile, false) as generic_profile
        ORDER BY i.name
        SKIP $skip
        LIMIT $limit
    """

    SEARCH_INGREDIENTS = """
        CALL db.index.fulltext.queryNodes('ingredient_search', $search + '*')
        YIELD node, score
        RETURN node.id as id, node.name as name,
               node.category as category, node.subcategory as subcategory,
               coalesce(node.generic_profile, false) as generic_profile,
               score
        ORDER BY score DESC, node.name
        LIMIT $limit
    """

    GET_INGREDIENT = """
        MATCH (i:Ingredient {id: $id})
        RETURN i.id as id, i.name as name,
               i.category as category, i.subcategory as subcategory,
               i.aliases as aliases,
               coalesce(i.generic_profile, false) as generic_profile
    """

    # Most distinctive (rarest) compounds first. FlavorDB has no
    # concentrations, so rarity is the meaningful ordering.
    GET_INGREDIENT_COMPOUNDS = f"""
        MATCH (i:Ingredient {{id: $id}})
        OPTIONAL MATCH (i)-[:CONTAINS]->(c:FlavorCompound)
        WITH i, c ORDER BY c.ingredient_count, c.name
        RETURN i.id AS ingredient_id, collect(c {_COMPOUND_FIELDS}) AS compounds
    """

    GET_PAIRINGS = """
        MATCH (i:Ingredient {id: $id})
        OPTIONAL MATCH (i)-[p:PAIRS_WITH]-(other:Ingredient)
        WHERE p.score >= $min_score
        WITH i, p, other ORDER BY p.score DESC, other.name
        WITH i, collect(CASE WHEN other IS NULL THEN null ELSE {
                 id: other.id, name: other.name, category: other.category,
                 score: p.score, shared_compounds: p.shared_compounds,
                 key_compounds: p.key_compounds, explanation: p.explanation
             } END) AS pairings
        RETURN i.id AS ingredient_id, pairings[..$limit] AS pairings
    """

    # Both ingredients, their shared compounds and their pairing, in one trip
    COMPARE_INGREDIENTS = f"""
        MATCH (a:Ingredient {{id: $id1}}), (b:Ingredient {{id: $id2}})
        OPTIONAL MATCH (a)-[p:PAIRS_WITH]-(b)
        WITH a, b, head(collect(p)) AS p
        // A predicate, not one pattern: a pattern can't use the same CONTAINS
        // edge twice, which would make comparing an ingredient with itself empty
        OPTIONAL MATCH (a)-[:CONTAINS]->(c:FlavorCompound)
        WHERE (b)-[:CONTAINS]->(c)
        WITH a, b, p, c ORDER BY c.ingredient_count, c.name
        RETURN {_ingredient_map("a")} AS ingredient_1,
               {_ingredient_map("b")} AS ingredient_2,
               p.score AS pairing_score,
               p.explanation AS explanation,
               collect(c {_COMPOUND_FIELDS}) AS shared_compounds
    """


class CompoundQueries:
    """Cypher queries for compound operations."""

    GET_COMPOUND = """
        MATCH (c:FlavorCompound {id: $id})
        RETURN c.id as id, c.name as name, c.common_name as common_name,
               c.odor_description as odor_description, c.odor_notes as odor_notes,
               c.taste_profiles as taste_profiles,
               c.ingredient_count as ingredient_count
    """

    GET_COMPOUND_INGREDIENTS = f"""
        MATCH (c:FlavorCompound {{id: $id}})
        OPTIONAL MATCH (c)<-[:CONTAINS]-(i:Ingredient)
        WITH c, i ORDER BY i.name
        WITH c, collect({_ingredient_map("i")}) AS ingredients
        RETURN c.id AS compound_id, ingredients[..$limit] AS ingredients
    """


class ExploreQueries:
    """Cypher queries for graph exploration."""

    GET_CATEGORIES = """
        MATCH (c:Category)<-[:BELONGS_TO]-(i:Ingredient)
        RETURN c.id as id, c.name as name, count(i) as count
        ORDER BY count DESC
    """

    # Candidate pool for surprise pairings: strongest cross-category edges,
    # best first. The route filters near-duplicates and samples from it.
    # Uses the pairs_score relationship index (see etl/load.py).
    SURPRISE_POOL = """
        MATCH (i1:Ingredient)-[p:PAIRS_WITH]->(i2:Ingredient)
        WHERE p.score >= $min_score AND i1.category <> i2.category
          AND NOT coalesce(i1.generic_profile, false)
          AND NOT coalesce(i2.generic_profile, false)
        RETURN i1.id as id1, i1.name as name1, i1.category as category1,
               i2.id as id2, i2.name as name2, i2.category as category2,
               p.score as score, p.key_compounds as key_compounds,
               p.explanation as explanation
        ORDER BY p.score DESC, i1.name, i2.name
        LIMIT $pool
    """

    # Flavour bridge: ingredients that pair with EVERY input. Two hops
    # (input -> compound -> candidate), scoring each candidate/input pair
    # live with the same IDF-cosine model as the ETL (etl/scoring.py), so it
    # finds bridges even where the stored top-50 edges were pruned.
    FLAVOUR_BRIDGE = """
        MATCH (i:Ingredient) WHERE i.id IN $ids
        WITH collect(i) AS inputs
        WHERE size(inputs) = size($ids)
        UNWIND inputs AS i
        MATCH (i)-[:CONTAINS]->(c:FlavorCompound)<-[:CONTAINS]-(x:Ingredient)
        WHERE NOT x.id IN $ids AND NOT coalesce(x.generic_profile, false)
        WITH x, i, count(c) AS shared, sum(c.idf * c.idf) AS dot, sum(c.idf) AS mass
        WITH x, i, shared,
             dot / (x.idf_norm * i.idf_norm) * mass / (mass + $evidence_k) AS score
        WHERE shared >= $min_shared AND score >= $min_score
        WITH x, collect({id: i.id, name: i.name, score: score, shared: shared}) AS links
        WHERE size(links) = size($ids)
        WITH x, links,
             reduce(p = 1.0, l IN links | p * l.score) ^ (1.0 / size(links)) AS bridge_score
        ORDER BY bridge_score DESC, x.name
        LIMIT $limit
        // Compounds the bridge shares with every input, most distinctive first
        OPTIONAL MATCH (x)-[:CONTAINS]->(c:FlavorCompound)
        WHERE all(id IN $ids WHERE (c)<-[:CONTAINS]-(:Ingredient {id: id}))
          AND NOT c.name STARTS WITH 'CID ' AND NOT c.name STARTS WITH 'CHEBI:'
        WITH x, links, bridge_score, c ORDER BY c.idf DESC, c.name
        RETURN x {.id, .name, .category, .subcategory,
                  generic_profile: coalesce(x.generic_profile, false)} AS ingredient,
               links, bridge_score,
               collect(c.name)[..3] AS common_compounds
        ORDER BY bridge_score DESC, ingredient.name
    """

    # Chemical path: the shortest chain of pairings between two ingredients;
    # among equally short chains, the one whose weakest link is strongest.
    CHEMICAL_PATH = """
        MATCH (a:Ingredient {id: $source}), (b:Ingredient {id: $target})
        OPTIONAL MATCH p = allShortestPaths((a)-[:PAIRS_WITH*..4]-(b))
        WITH a, b, p,
             [r IN relationships(p) | r.score] AS scores,
             reduce(k = '', n IN nodes(p) | k + n.id + '/') AS key
        WITH a, b, p, scores, key,
             reduce(m = 1.0, s IN scores | CASE WHEN s < m THEN s ELSE m END) AS weakest,
             reduce(t = 0.0, s IN scores | t + s) AS total
        ORDER BY weakest DESC, total DESC, key
        LIMIT 1
        RETURN a.id AS source, b.id AS target,
               CASE WHEN p IS NULL THEN [] ELSE
                   [n IN nodes(p) | n {.id, .name, .category}] END AS nodes,
               CASE WHEN p IS NULL THEN [] ELSE
                   [r IN relationships(p) | {score: r.score, key_compounds: r.key_compounds}] END AS links
    """

    # Centre, its top neighbours, and the links among those neighbours, in
    # one query: the neighbour ids are computed once and reused for the
    # cross-links instead of re-running the traversal.
    EXPLORE_GRAPH = """
        MATCH (center:Ingredient {id: $center})
        OPTIONAL MATCH (center)-[p:PAIRS_WITH]-(n:Ingredient)
        WHERE p.score >= $min_score
        WITH center, n, p.score AS score ORDER BY score DESC, n.name
        WITH center, collect(CASE WHEN n IS NULL THEN null ELSE
                 {id: n.id, name: n.name, category: n.category, score: score}
             END)[..$limit] AS neighbors
        WITH center, neighbors, [x IN neighbors | x.id] AS ids
        OPTIONAL MATCH (a:Ingredient)-[q:PAIRS_WITH]-(b:Ingredient)
        WHERE a.id IN ids AND b.id IN ids AND a.id < b.id
              AND q.score >= $cross_min_score
        RETURN center {.id, .name, .category} AS center,
               neighbors,
               collect(CASE WHEN q IS NULL THEN null ELSE
                   {source: a.id, target: b.id, score: q.score}
               END) AS links
    """

    GET_STATS = """
        MATCH (i:Ingredient) WITH count(i) as ingredients
        MATCH (c:FlavorCompound) WITH ingredients, count(c) as compounds
        MATCH ()-[r:CONTAINS]->() WITH ingredients, compounds, count(r) as contains
        MATCH ()-[p:PAIRS_WITH]->() WITH ingredients, compounds, contains, count(p) as pairings
        RETURN ingredients, compounds, contains, pairings
    """

    RANDOM_INGREDIENT = """
        MATCH (i:Ingredient)
        WHERE ($category IS NULL OR i.category = $category)
          AND ($include_generic OR NOT coalesce(i.generic_profile, false))
          AND ($min_pairings = 0 OR COUNT { (i)-[:PAIRS_WITH]-() } >= $min_pairings)
        WITH i, rand() as r
        ORDER BY r
        LIMIT 1
        RETURN i.id as id, i.name as name,
               i.category as category, i.subcategory as subcategory,
               coalesce(i.generic_profile, false) as generic_profile
    """
