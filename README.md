# Flavour Pairing Knowledge Graph

A Neo4j knowledge graph of 935 ingredients and the 1,788 aroma compounds they
contain, built from [FlavorDB](https://cosylab.iiitd.edu.in/flavordb/). It
scores how well ingredients pair from the distinctive chemistry they share,
then lets you walk the graph: from an ingredient to its compounds, from a
compound to every other ingredient that contains it, and across chains of
pairings between ingredients that seem unrelated.

![Flavour Pairing Knowledge Graph: Basil's pairing network](docs/screenshot.png)

## What you can do

- **Search and graph** (Home): search any ingredient, or pick Basil,
  Strawberry, Garlic, Cinnamon or Lemon, and see its pairing network.
- **Ingredient pages**: best pairings with the compounds behind each one, and
  the ingredient's compounds ranked by how distinctive they are.
- **Compound pages**: click any compound to see its aroma notes, taste
  profile and every ingredient that contains it. Linalool on Basil leads to
  all 130 ingredients that contain it, from cardamom to Camembert.
- **Compare**: two ingredients side by side, as a list of shared compounds or
  as a graph (Ingredient A ──▶ Compound ◀── Ingredient B).
- **Explore**: a full-screen pairing graph with adjustable thresholds; select
  a neighbour and toggle *Show shared compounds* to see why the edge exists.
- **Discover**:
  - *Flavour Bridge*: pick 2–3 ingredients and find ingredients that pair
    with all of them. Basil + Strawberry are bridged by Orange and Guava;
    Coffee + Strawberry by Beer, Rum and Cocoa.
  - *Chemical Path*: the shortest chain of pairings between two ingredients
    (Basil → Orange → Mango → Strawberry; Coffee → Shrimp → Oyster).
  - *Surprise Pairings*: strong pairings across unrelated categories (Lime +
    Cardamom, Miso + Soy Milk), with a Shuffle button.
- **Browse**: every ingredient by category.

## Tech stack

- **Graph database**: Neo4j 5 (Aura Free in production)
- **API**: FastAPI (Python 3.11+) on Render, with a bundled in-memory snapshot
- **Frontend**: React 18, Vite, D3 force layouts, deployed on Vercel
- **ETL**: Python (FlavorDB scrape → normalisation → IDF scoring → CSVs)
- **Quality**: pytest (unit, end-to-end ETL, data integrity, Neo4j parity),
  Vitest, ruff, ESLint, all run in GitHub Actions

### Graph schema

```
(:Ingredient {generic_profile, idf_norm})-[:CONTAINS]->(:FlavorCompound {ingredient_count, idf, odor_notes})
(:Ingredient)-[:BELONGS_TO]->(:Category)
(:FlavorCompound)-[:HAS_PROFILE]->(:TasteProfile)
(:Ingredient)-[:PAIRS_WITH {score, shared_compounds, key_compounds, explanation}]-(:Ingredient)
```

`CONTAINS` records presence only: FlavorDB lists which compounds occur in an
ingredient, not how much. `PAIRS_WITH` is stored once per pair and queried
undirected.

## Engineering decisions

### IDF-weighted similarity instead of Jaccard on fake concentrations

The original pipeline scored pairs with a "weighted Jaccard" over
concentrations, but FlavorDB has no concentrations, so every one of the 60,208
ingredient–compound links had the same placeholder value of 0.5. A saturating
transform plus a bonus for shared-compound count then pushed 38.9% of all
pairings (93,967) to exactly 1.0, and thiamine (vitamin B1, in 624 of 935
ingredients) was routinely listed as the "key flavour compound".

The model in `etl/scoring.py` treats compounds like words in documents:

- **IDF weights**: `idf(c) = ln(935 / ingredients containing c)`. Ubiquitous
  background molecules get almost no weight; rare aroma compounds get a lot.
- **Cosine similarity** of the two ingredients' IDF-weighted compound vectors.
- **Evidence shrinkage**: the score is multiplied by `W / (W + 15)`, where `W`
  is the shared IDF mass. Cosine alone is scale-free: Marshmallow's entire
  profile is three background molecules, which made it look 33% similar to
  whey and vodka. Three background compounds have `W ≈ 1.8` and now score near
  zero; 30 distinctive shared compounds (`W ≈ 60`) count fully.
- **Key compounds** are the shared compounds with the highest IDF, readable
  names first.

Scores now range from 0.10 to 0.95 with no saturation, and the largest exact
tie is about 150 pairs (copies of one placeholder profile, below). Basil's top
pairings are oregano, winter savory, rosemary and marjoram; garlic's include
onion, chive and leek. The data tests check this on every push.

### Treating FlavorDB's placeholder profiles as data artifacts

Profiling the data showed FlavorDB copies some compound sets verbatim onto
unrelated foods: 72 ingredients (abalone, acorn, agar…) share one identical
93-compound set, 52 fish share one 4-compound set, and wheat, green zucchini
and cashew are 85–90% copies of the 93-compound template. Ingredients within
0.8 Jaccard similarity of a set copied onto at least 5 ingredients (543 of
935) are flagged `generic_profile`. Two flagged ingredients are never paired
with each other, their pages carry a note, and they are left out of random
picks, surprise pairings and bridges.

### Undirected edges and top-50 pruning for Aura Free

The UI never shows more than 50 neighbours, so each ingredient keeps its 50
strongest pairings; a pairing survives if it is in the top 50 of *either*
ingredient, so lists stay symmetric. That took the graph from 241,277 edges
(36 MB of CSV) to 19,300 (4.4 MB), which loads into Aura in seconds and leaves
plenty of headroom under the free tier's limits. Edges are stored once and
matched undirected rather than duplicated as A→B and B→A.

### Scoring live for multi-hop queries

Pruning means two unrelated ingredients rarely share a stored neighbour, so
the Flavour Bridge can't just intersect `PAIRS_WITH` edges. The ETL stores
`idf` on each compound and the vector norm on each ingredient; the bridge
query walks input → compound → candidate and computes the exact same score
as `etl/scoring.py` in Cypher, for every candidate against every input, then
ranks by the geometric mean so bridges must suit all inputs. The Chemical
Path uses `allShortestPaths` over `PAIRS_WITH` and, among equally short
chains, picks the one whose weakest link is strongest.

### One query per endpoint, then caching

Every Render → Aura request is a WAN round trip. Compare used 4 sequential
queries and the graph view 3 (re-running the same neighbour traversal twice);
each endpoint is now a single Cypher query that anchors on the ingredient
(no row means 404) and gathers the rest with `OPTIONAL MATCH` + `collect()`.
Neo4j answers are kept in an in-process TTL/LRU cache, and successful reads
carry `Cache-Control: public, max-age=3600`, since the graph only changes
when the ETL reloads it. Locally, a repeated compare dropped from 517 ms to
10 ms. A relationship index on `PAIRS_WITH.score` serves the
best-pairings-overall query.

### Staying up on free tiers

Render sleeps after 15 idle minutes and Aura Free pauses after 3 idle days.
The dataset is static, so the API bundles a 0.5 MB compressed snapshot of the
whole graph, built from the same CSVs that are loaded into Neo4j:

- Startup loads the snapshot in under a second and probes Neo4j in a
  background thread; `/health` answers immediately.
- Neo4j timeouts are tight (5 s connect, 10 s pool). A connectivity error
  serves that request from the snapshot and re-probes Neo4j in the background
  at most once a minute. If Neo4j holds data from an older ETL run, the
  snapshot is used, so the two backends never disagree.
- The two backends answer the same named queries. A CI job loads the CSVs
  into a real Neo4j 5 service container and asserts that 33 endpoint/parameter
  combinations return identical JSON from both.
- A scheduled GitHub Action pings `/health?probe=true` every 10 minutes,
  keeping Render warm and running a read query so Aura never idles out.
- In the browser, every API call waits on one shared "backend is awake"
  promise, so deep links opened during a cold start fill in by themselves
  instead of failing.

### Smaller things that matter

- **Search input** goes to a Neo4j fulltext (Lucene) index, so special
  characters are escaped; `rosemary (fresh)` would otherwise be a syntax error.
- **Rate limiting** is per client IP; behind Render's proxy, uvicorn runs with
  `--proxy-headers` so every visitor doesn't share the proxy's bucket.
- **Security headers**: JSON responses get `default-src 'none'`; `/docs`
  gets a CSP that allows only Swagger UI's assets.
- **The D3 graph** is styled with CSS variables, so switching light/dark
  restyles it without restarting the force simulation, and it sizes itself
  with a ResizeObserver.

## Running locally

Python 3.11+ and Node.js 18+. Neo4j is optional: without it the API serves
the bundled snapshot.

```bash
# API
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # optional: add Neo4j credentials
uvicorn main:app --app-dir api --reload --port 8000    # docs at :8000/docs

# Frontend
cd frontend
cp .env.example .env.local        # optional: VITE_API_URL if the API isn't on :8000
npm install
npm run dev                       # http://localhost:3000
```

With a local Neo4j in Docker:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
NEO4J_URI=bolt://localhost:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=flavourpairing123 \
  python etl/load.py
```

### Rebuilding the dataset

The Neo4j-ready CSVs are committed under `data/neo4j/`. To re-run cleaning and
scoring on them (a few seconds; also rebuilds the API snapshot), then load:

```bash
python etl/transform.py --from-neo4j-csv
python etl/load.py                # Aura or local, from NEO4J_* in .env
```

From scratch: `python etl/fetch.py` (scrape FlavorDB) → `etl/clean.py` →
`etl/transform.py` → `etl/load.py`.

`etl/normalize.py` cleans FlavorDB's raw fields on the way: its 34 category
strings (`fishseafood-fish`, `nutseed-legume`…) become 15 display categories
with subcategories, `"sour@cheesy@sweat"` odor strings become note lists,
slug aliases (`bread-rye` for Rye Bread) are dropped, and the empty formula
column is gone.

### Tests

```bash
pytest            # API routes, fallback + caching, bridge/path/surprise, the ETL
                  # end to end on a fake FlavorDB scrape, committed-data integrity
ruff check .

# Against a real Neo4j loaded with etl/load.py:
NEO4J_TEST_URI=bolt://localhost:7687 NEO4J_TEST_PASSWORD=... pytest tests/test_neo4j_parity.py

cd frontend
npm test          # Vitest: helpers, API client cold-start handling, page tests
npm run lint      # ESLint, zero warnings
```

CI runs all of it, including the Neo4j parity job, on every push.

## Data and references

- **FlavorDB** (Garg et al., *Nucleic Acids Research*, 2018):
  https://cosylab.iiitd.edu.in/flavordb/ is the only data source. All
  ingredient–compound links, odor descriptors and categories come from it.
- **Food pairing hypothesis**: Ahn et al., "Flavor network and the principles
  of food pairing", *Scientific Reports* 1, 196 (2011):
  https://www.nature.com/articles/srep00196

## License

[MIT](LICENSE)