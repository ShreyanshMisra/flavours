# Flavour Pairing Knowledge Graph

ETL in `etl/`, FastAPI in `api/`, React in `frontend/`.

## Checks

- `ruff check .` and `pytest -q` from the root. No Neo4j is needed: tests use the committed data, and the parity tests skip unless `NEO4J_TEST_URI` is set.
- Frontend, from `frontend/`: `npm run lint`, `npm test`, `npm run build`.
- Run the API from the root with `uvicorn main:app --app-dir api`. With no Neo4j settings it serves the bundled snapshot.

## What the code doesn't show

- After changing scoring, run `python etl/transform.py --from-neo4j-csv`, then reload Aura with `python etl/load.py`. `load.py` replaces the graph in whatever database `.env` names, so ask first.
- FlavorDB has no concentrations, only which compounds are present. Don't add scoring that implies amounts.
- Keep Neo4j and the snapshot returning the same results. `tests/test_neo4j_parity.py` checks this.
