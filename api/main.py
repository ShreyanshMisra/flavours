"""
Flavour Pairing Knowledge Graph API

FastAPI application for querying the flavour pairing knowledge graph.

Run from the repo root:   uvicorn main:app --app-dir api --reload
or from inside api/:      uvicorn main:app --reload
"""

import inspect
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from models.schemas import HealthResponse
from rate_limit import DEFAULT_LIMIT, limiter
from routes import compounds, explore, ingredients
from services.datastore import DataUnavailable, close_datastore, get_datastore

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000,http://localhost:5173,"
    "https://flavours-neo4j.vercel.app"
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
    if origin.strip()
]

# Interactive docs load Swagger UI / ReDoc assets from jsDelivr and run
# inline scripts, so they get a CSP that allows exactly that. Every other
# response is JSON and gets a CSP that allows nothing.
DOCS_PATHS = ("/docs", "/redoc")
API_CSP = "default-src 'none'; frame-ancestors 'none'"
DOCS_CSP = (
    "default-src 'none'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.redoc.ly; "
    "connect-src 'self'; "
    "worker-src blob:; "
    "frame-ancestors 'none'"
)


# The graph is static between ETL runs, so successful reads are cacheable by
# browsers and CDNs. Random picks and health must always be fresh.
CACHE_CONTROL = "public, max-age=3600"
NO_STORE_PATHS = ("/health", "/explore/random")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security and caching headers to all responses."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

        path = request.url.path
        is_docs = path.startswith(DOCS_PATHS)
        response.headers["Content-Security-Policy"] = DOCS_CSP if is_docs else API_CSP

        if request.method == "GET" and "cache-control" not in response.headers:
            if path.startswith(NO_STORE_PATHS) or response.status_code != 200:
                response.headers["Cache-Control"] = "no-store"
            else:
                response.headers["Cache-Control"] = CACHE_CONTROL

        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle startup and shutdown events.

    Startup never waits on Neo4j: the datastore loads the bundled snapshot
    (sub-second) and probes Neo4j in a background thread, so / and /health
    answer immediately even when Aura is paused.
    """
    datastore = get_datastore()
    logger.info(f"Datastore ready: {datastore.status()}")
    logger.info(f"CORS origins: {CORS_ORIGINS}")

    yield

    close_datastore()
    logger.info("Closed datastore")


app = FastAPI(
    title="Flavour Pairing API",
    description=inspect.cleandoc("""
    Read-only API for exploring flavour pairings based on shared chemical compounds.

    ## Features

    - **Search Ingredients**: Find ingredients by name or category
    - **Get Pairings**: Discover ingredients that pair well together
    - **Compare Ingredients**: See shared compounds between two ingredients
    - **Explore Graph**: Get data for visualizing ingredient relationships
    - **Surprise Me**: Find unexpected but scientifically-backed pairings

    The API is public and read-only, so it needs no authentication.

    ## Rate Limiting

    Each IP address is limited to 120 requests per minute per endpoint.

    ## Data Source

    Based on FlavorDB molecular gastronomy data mapping flavour compounds
    to ingredients.
    """),
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(DataUnavailable)
async def data_unavailable_handler(request: Request, exc: DataUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS"],  # read-only API
    allow_headers=["Content-Type"],
)

app.include_router(ingredients.router)
app.include_router(compounds.router)
app.include_router(explore.router)


@app.get("/", tags=["root"])
@limiter.limit(DEFAULT_LIMIT)
def root(request: Request):
    """API root endpoint."""
    return {
        "name": "Flavour Pairing API",
        "version": "1.0.0",
        "documentation": "/docs",
        "endpoints": {
            "ingredients": "/ingredients",
            "compounds": "/compounds",
            "explore": "/explore",
            "health": "/health",
        }
    }


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health_check(
    probe: bool = Query(
        False,
        description="Re-check Neo4j with a cheap read query (at most once every "
                    "30 seconds). Used by the keep-warm workflow so Aura Free "
                    "never sees 3 idle days."
    ),
):
    """
    Health check endpoint.

    Answers immediately with which backend is serving data. Returns 503 only
    when neither Neo4j nor the bundled snapshot is available.
    Not rate limited, so platform health checks never get throttled.
    """
    datastore = get_datastore()
    if probe:
        datastore.probe(min_interval=30)

    status = datastore.status()
    if status["backend"] is None:
        raise HTTPException(
            status_code=503,
            detail=HealthResponse(
                status="unhealthy",
                database="unavailable",
                neo4j=status["neo4j"],
                message="Neo4j is unreachable and no snapshot is loaded",
            ).model_dump(),
        )

    if status["backend"] == "neo4j":
        message = "Serving from Neo4j"
    else:
        message = f"Serving from bundled snapshot (Neo4j {status['neo4j']})"

    return HealthResponse(
        status="healthy",
        database=status["backend"],
        neo4j=status["neo4j"],
        message=message,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
