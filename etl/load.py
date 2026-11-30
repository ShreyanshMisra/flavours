"""
Neo4j Data Loading Script

Loads data/neo4j/*.csv into any Neo4j 5 database: Neo4j Aura or a local
Docker container. CSVs are read locally and batch-inserted with UNWIND, so
there is no LOAD CSV, no /import volume and no server-side file access.

Usage:
    python etl/load.py            # clears the database first
    python etl/load.py --no-clear

Connection settings come from NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD /
NEO4J_DATABASE (a .env file in the repo root works). For the local Docker
container: NEO4J_URI=bolt://localhost:7687, NEO4J_USER=neo4j.
"""

import csv
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Neo4j connection settings
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", None)
if not NEO4J_PASSWORD:
    raise ValueError("NEO4J_PASSWORD environment variable is required")

# CSV directory
NEO4J_DIR = Path(__file__).parent.parent / "data" / "neo4j"

# Batch size for inserts
BATCH_SIZE = 500


class Neo4jLoader:
    """Batch-loads the graph CSVs into Neo4j."""

    def __init__(self, uri: str, user: str, password: str):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        logger.info(f"Connected to Neo4j at {uri}")

    def close(self):
        self.driver.close()

    def execute_query(self, query: str, parameters: dict = None) -> list:
        """Execute a Cypher query and return results."""
        with self.driver.session(database=NEO4J_DATABASE) as session:
            result = session.run(query, parameters or {})
            return [record.data() for record in result]

    def clear_database(self):
        """Clear all nodes and relationships from the database."""
        logger.warning("Clearing all data from database...")
        # Delete in batches to avoid memory issues
        while True:
            result = self.execute_query("""
                MATCH (n)
                WITH n LIMIT 10000
                DETACH DELETE n
                RETURN count(*) as deleted
            """)
            deleted = result[0]['deleted'] if result else 0
            if deleted == 0:
                break
            logger.info(f"Deleted {deleted} nodes...")
        logger.info("Database cleared")

    def create_constraints_and_indexes(self):
        """Create constraints and indexes for performance."""
        logger.info("Creating constraints and indexes...")

        constraints = [
            "CREATE CONSTRAINT ingredient_id IF NOT EXISTS FOR (i:Ingredient) REQUIRE i.id IS UNIQUE",
            "CREATE CONSTRAINT compound_id IF NOT EXISTS FOR (c:FlavorCompound) REQUIRE c.id IS UNIQUE",
            "CREATE CONSTRAINT category_id IF NOT EXISTS FOR (c:Category) REQUIRE c.id IS UNIQUE",
            "CREATE CONSTRAINT taste_profile_id IF NOT EXISTS FOR (t:TasteProfile) REQUIRE t.id IS UNIQUE",
        ]

        indexes = [
            "CREATE INDEX ingredient_name IF NOT EXISTS FOR (i:Ingredient) ON (i.name)",
            "CREATE INDEX ingredient_category IF NOT EXISTS FOR (i:Ingredient) ON (i.category)",
            "CREATE INDEX compound_name IF NOT EXISTS FOR (c:FlavorCompound) ON (c.name)",
            # Lets "best pairings overall" (surprise pairings) read edges in
            # score order instead of scanning every PAIRS_WITH relationship
            "CREATE INDEX pairs_score IF NOT EXISTS FOR ()-[p:PAIRS_WITH]-() ON (p.score)",
        ]

        for constraint in constraints:
            try:
                self.execute_query(constraint)
                logger.info(f"Created: {constraint.split('FOR')[0].strip()}")
            except Exception as e:
                logger.debug(f"Constraint may already exist: {e}")

        for index in indexes:
            try:
                self.execute_query(index)
                logger.info(f"Created: {index.split('FOR')[0].strip()}")
            except Exception as e:
                logger.debug(f"Index may already exist: {e}")

        # Create fulltext index for search
        try:
            self.execute_query("""
                CREATE FULLTEXT INDEX ingredient_search IF NOT EXISTS
                FOR (i:Ingredient) ON EACH [i.name, i.aliases]
            """)
            logger.info("Created fulltext index for ingredient search")
        except Exception as e:
            logger.debug(f"Fulltext index may already exist: {e}")

    def read_csv(self, filename: str) -> list:
        """Read a CSV file and return list of dictionaries."""
        filepath = NEO4J_DIR / filename
        with open(filepath, encoding='utf-8') as f:
            reader = csv.DictReader(f)
            return list(reader)

    def batch_insert(self, data: list, query: str, batch_size: int = BATCH_SIZE) -> int:
        """Insert data in batches using UNWIND."""
        total = 0
        for i in range(0, len(data), batch_size):
            batch = data[i:i + batch_size]
            result = self.execute_query(query, {"batch": batch})
            count = result[0]['count'] if result else 0
            total += count
        return total

    def load_ingredients(self):
        """Load ingredients."""
        logger.info("Loading ingredients...")
        data = self.read_csv("ingredients.csv")

        query = """
        UNWIND $batch AS row
        CREATE (i:Ingredient {
            id: row.id,
            name: row.name,
            category: row.category,
            subcategory: COALESCE(row.subcategory, ''),
            aliases: CASE WHEN row.aliases IS NOT NULL AND row.aliases <> ''
                         THEN split(row.aliases, ';')
                         ELSE [] END,
            generic_profile: toLower(COALESCE(row.generic_profile, 'false')) = 'true',
            idf_norm: toFloat(COALESCE(row.idf_norm, '0'))
        })
        RETURN count(i) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} ingredients")
        return count

    def load_compounds(self):
        """Load flavour compounds."""
        logger.info("Loading compounds...")
        data = self.read_csv("compounds.csv")

        query = """
        UNWIND $batch AS row
        CREATE (c:FlavorCompound {
            id: row.id,
            name: row.name,
            common_name: COALESCE(row.common_name, ''),
            odor_description: COALESCE(row.odor_description, ''),
            odor_notes: CASE WHEN row.odor_notes IS NOT NULL AND row.odor_notes <> ''
                             THEN split(row.odor_notes, ';')
                             ELSE [] END,
            taste_profiles: CASE WHEN row.taste_profiles IS NOT NULL AND row.taste_profiles <> ''
                                THEN split(row.taste_profiles, ';')
                                ELSE [] END,
            ingredient_count: toInteger(COALESCE(row.ingredient_count, '0')),
            idf: toFloat(COALESCE(row.idf, '0'))
        })
        RETURN count(c) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} compounds")
        return count

    def load_categories(self):
        """Load categories."""
        logger.info("Loading categories...")
        data = self.read_csv("categories.csv")

        query = """
        UNWIND $batch AS row
        CREATE (c:Category {
            id: row.id,
            name: row.name,
            parent_id: COALESCE(row.parent_id, '')
        })
        RETURN count(c) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} categories")
        return count

    def load_taste_profiles(self):
        """Load taste profiles."""
        logger.info("Loading taste profiles...")
        data = self.read_csv("taste_profiles.csv")

        query = """
        UNWIND $batch AS row
        CREATE (t:TasteProfile {
            id: row.id,
            name: row.name,
            description: COALESCE(row.description, '')
        })
        RETURN count(t) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} taste profiles")
        return count

    def load_contains_relationships(self):
        """Load CONTAINS relationships (ingredient -> compound)."""
        logger.info("Loading CONTAINS relationships...")
        data = self.read_csv("contains.csv")

        query = """
        UNWIND $batch AS row
        MATCH (i:Ingredient {id: row.ingredient_id})
        MATCH (c:FlavorCompound {id: row.compound_id})
        CREATE (i)-[:CONTAINS {
            source: COALESCE(row.source, 'flavordb')
        }]->(c)
        RETURN count(*) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} CONTAINS relationships")
        return count

    def load_belongs_to_relationships(self):
        """Load BELONGS_TO relationships (ingredient -> category)."""
        logger.info("Loading BELONGS_TO relationships...")
        data = self.read_csv("belongs_to.csv")

        query = """
        UNWIND $batch AS row
        MATCH (i:Ingredient {id: row.ingredient_id})
        MATCH (c:Category {id: row.category_id})
        CREATE (i)-[:BELONGS_TO]->(c)
        RETURN count(*) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} BELONGS_TO relationships")
        return count

    def load_has_profile_relationships(self):
        """Load HAS_PROFILE relationships (compound -> taste profile)."""
        logger.info("Loading HAS_PROFILE relationships...")
        data = self.read_csv("has_profile.csv")

        query = """
        UNWIND $batch AS row
        MATCH (c:FlavorCompound {id: row.compound_id})
        MATCH (t:TasteProfile {id: row.taste_profile_id})
        CREATE (c)-[:HAS_PROFILE {
            intensity: toFloat(row.intensity)
        }]->(t)
        RETURN count(*) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} HAS_PROFILE relationships")
        return count

    def load_pairs_with_relationships(self):
        """Load PAIRS_WITH relationships (ingredient -> ingredient)."""
        logger.info("Loading PAIRS_WITH relationships...")
        data = self.read_csv("pairs_with.csv")

        query = """
        UNWIND $batch AS row
        MATCH (a:Ingredient {id: row.ingredient_a})
        MATCH (b:Ingredient {id: row.ingredient_b})
        CREATE (a)-[:PAIRS_WITH {
            score: toFloat(row.score),
            shared_compounds: toInteger(row.shared_compounds),
            key_compounds: CASE WHEN row.key_compounds IS NOT NULL AND row.key_compounds <> ''
                               THEN split(row.key_compounds, ';')
                               ELSE [] END,
            explanation: COALESCE(row.explanation, '')
        }]->(b)
        RETURN count(*) as count
        """

        count = self.batch_insert(data, query)
        logger.info(f"Loaded {count} PAIRS_WITH relationships")
        return count

    def verify_load(self):
        """Verify data was loaded correctly."""
        logger.info("Verifying loaded data...")

        counts = {}

        # Count nodes
        for label in ['Ingredient', 'FlavorCompound', 'Category', 'TasteProfile']:
            result = self.execute_query(f"MATCH (n:{label}) RETURN count(n) as count")
            counts[label] = result[0]['count'] if result else 0

        # Count relationships
        for rel_type in ['CONTAINS', 'BELONGS_TO', 'HAS_PROFILE', 'PAIRS_WITH']:
            result = self.execute_query(f"MATCH ()-[r:{rel_type}]->() RETURN count(r) as count")
            counts[rel_type] = result[0]['count'] if result else 0

        return counts


def load_all(clear_first: bool = True):
    """Load all data into Neo4j."""

    loader = Neo4jLoader(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)

    try:
        # Optionally clear existing data
        if clear_first:
            loader.clear_database()

        # Create constraints and indexes
        loader.create_constraints_and_indexes()

        # Load nodes
        loader.load_ingredients()
        loader.load_compounds()
        loader.load_categories()
        loader.load_taste_profiles()

        # Load relationships
        loader.load_contains_relationships()
        loader.load_belongs_to_relationships()
        loader.load_has_profile_relationships()
        loader.load_pairs_with_relationships()

        # PAIRS_WITH is stored once per pair; the API matches it undirected,
        # so there are no reverse edges to create

        # Verify
        counts = loader.verify_load()

        print("\n=== Load Summary ===")
        print("Nodes:")
        for label in ['Ingredient', 'FlavorCompound', 'Category', 'TasteProfile']:
            print(f"  {label}: {counts.get(label, 0)}")
        print("\nRelationships:")
        for rel_type in ['CONTAINS', 'BELONGS_TO', 'HAS_PROFILE', 'PAIRS_WITH']:
            print(f"  {rel_type}: {counts.get(rel_type, 0)}")

        logger.info("Data loading complete!")

    finally:
        loader.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Load data/neo4j/*.csv into Neo4j")
    parser.add_argument(
        "--no-clear",
        action="store_true",
        help="Don't clear existing data before loading"
    )

    args = parser.parse_args()
    load_all(clear_first=not args.no_clear)
