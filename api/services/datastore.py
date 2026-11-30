"""
Datastore routing: Neo4j first, bundled snapshot as fallback.

Neo4j Aura is the primary store. But on the free tiers the demo runs on, Aura
auto-pauses after a few idle days and Render cold-starts the API, and neither
should leave a visitor staring at a spinner. So:

* The in-memory snapshot loads at startup (well under a second) and is always
  ready.
* Neo4j is probed in a background thread; requests never wait on it. Until the
  probe succeeds, requests are served from the snapshot.
* If a Neo4j call fails with a connectivity error, that request is answered
  from the snapshot, Neo4j is marked down, and it is re-probed in the
  background at most once per NEO4J_RETRY_INTERVAL seconds.
* If Neo4j is reachable but still holds data from an older ETL run (compounds
  missing `ingredient_count` / `odor_notes` / `idf`), it is treated as stale and the snapshot is
  used, so the two backends never disagree about scores.

DATA_BACKEND=auto (default) | neo4j (no fallback) | memory (snapshot only).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import OrderedDict
from typing import Any

from neo4j.exceptions import AuthError, ClientError

from services.neo4j_service import ExploreQueries, Neo4jService, neo4j_configured

logger = logging.getLogger(__name__)

DATA_BACKEND = os.getenv("DATA_BACKEND", "auto").lower()
RETRY_INTERVAL = float(os.getenv("NEO4J_RETRY_INTERVAL", "60"))
CACHE_TTL = float(os.getenv("QUERY_CACHE_TTL", "3600"))
CACHE_SIZE = int(os.getenv("QUERY_CACHE_SIZE", "2048"))

# Queries whose answer must differ per call
UNCACHEABLE = {ExploreQueries.RANDOM_INGREDIENT}


def _freeze(value: Any):
    """Make query parameters hashable for use as a cache key."""
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    return value


class QueryCache:
    """Thread-safe LRU cache whose entries expire after `ttl` seconds.

    The graph only changes when the ETL reloads it, so Neo4j answers can be
    reused; the TTL bounds how stale they get after a reload.
    """

    def __init__(self, maxsize: int = CACHE_SIZE, ttl: float = CACHE_TTL):
        self.maxsize = maxsize
        self.ttl = ttl
        self._data: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key):
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] < time.monotonic():
                self._data.pop(key, None)
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return item

    def set(self, key, value):
        if self.maxsize <= 0 or self.ttl <= 0:
            return
        with self._lock:
            self._data[key] = (time.monotonic() + self.ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def clear(self):
        with self._lock:
            self._data.clear()

    def __len__(self):
        return len(self._data)

# Cheap read that also confirms the graph was loaded by the current ETL
PROBE_QUERY = """
    MATCH (c:FlavorCompound)
    WITH count(c) AS compounds,
         count(CASE WHEN c.ingredient_count IS NOT NULL
                     AND c.odor_notes IS NOT NULL
                     AND c.idf IS NOT NULL THEN 1 END) AS annotated
    RETURN compounds, annotated
"""

# Neo4j states
CHECKING = "checking"
CONNECTED = "connected"
UNREACHABLE = "unreachable"
STALE = "stale"
NOT_CONFIGURED = "not configured"
DISABLED = "disabled"


class DataUnavailable(Exception):
    """Neither Neo4j nor the snapshot can serve the request."""


class Datastore:
    """Routes named queries to Neo4j when it is healthy, else to the snapshot."""

    def __init__(self, backend: str = DATA_BACKEND):
        self.backend = backend
        self.cache = QueryCache()
        self._lock = threading.Lock()
        self._probing = False
        self._last_probe = 0.0

        self.memory = None
        if backend != "neo4j":
            try:
                from services.memory_store import InMemoryStore
                self.memory = InMemoryStore()
            except Exception:
                logger.exception("Could not load graph snapshot")

        self.neo4j: Neo4jService | None = None
        if backend == "memory":
            self.neo4j_state = DISABLED
        elif not neo4j_configured():
            self.neo4j_state = NOT_CONFIGURED
        else:
            self.neo4j = Neo4jService()
            self.neo4j_state = CHECKING
            self.probe_in_background()

    # --- Health -------------------------------------------------------------

    def probe(self, min_interval: float = 0) -> str:
        """Synchronously check Neo4j (bounded by the driver timeouts).

        With min_interval, a probe made within that many seconds of the last
        one returns the cached state instead, so a public endpoint can't be
        used to tie up worker threads.
        """
        if self.neo4j is None:
            return self.neo4j_state
        if min_interval and time.monotonic() - self._last_probe < min_interval:
            return self.neo4j_state
        try:
            row = self.neo4j.execute_single(PROBE_QUERY) or {}
            compounds, annotated = row.get("compounds", 0), row.get("annotated", 0)
            if compounds and annotated == compounds:
                state = CONNECTED
            else:
                state = STALE
                logger.warning(
                    "Neo4j holds data from an older ETL run; serving the snapshot. "
                    "Reload it with `python etl/load.py`."
                )
        except Exception as e:
            state = UNREACHABLE
            logger.warning(f"Neo4j unreachable: {type(e).__name__}: {e}")

        with self._lock:
            previous, self.neo4j_state = self.neo4j_state, state
            self._last_probe = time.monotonic()
        if state != previous:
            logger.info(f"Neo4j state: {previous} -> {state}")
            self.cache.clear()
        return state

    def probe_in_background(self):
        with self._lock:
            if self._probing:
                return
            self._probing = True
            self._last_probe = time.monotonic()

        def run():
            try:
                self.probe()
            finally:
                with self._lock:
                    self._probing = False

        threading.Thread(target=run, name="neo4j-probe", daemon=True).start()

    @property
    def active_backend(self) -> str | None:
        if self.neo4j_state == CONNECTED:
            return "neo4j"
        if self.memory is not None:
            return "snapshot"
        return None

    def status(self) -> dict:
        return {"backend": self.active_backend, "neo4j": self.neo4j_state}

    def verify_connectivity(self) -> bool:
        return self.active_backend is not None

    def close(self):
        if self.neo4j:
            self.neo4j.close()

    # --- Query routing ------------------------------------------------------

    def _maybe_reprobe(self):
        if (
            self.neo4j is not None
            and self.neo4j_state in (UNREACHABLE, STALE)
            and time.monotonic() - self._last_probe >= RETRY_INTERVAL
        ):
            self.probe_in_background()

    def _run(self, method: str, query: str, parameters: dict | None):
        if self.neo4j_state == CONNECTED:
            cacheable = query not in UNCACHEABLE
            key = (method, query, _freeze(parameters or {}))
            if cacheable and (hit := self.cache.get(key)) is not None:
                return hit[1]
            try:
                result = getattr(self.neo4j, method)(query, parameters)
                if cacheable:
                    self.cache.set(key, result)
                return result
            except ClientError as e:
                if not isinstance(e, AuthError):
                    raise  # a bug in the query, not an outage
                self._mark_down(e)
            except Exception as e:
                self._mark_down(e)
        else:
            self._maybe_reprobe()

        if self.memory is None:
            raise DataUnavailable("Neo4j is unavailable and no snapshot is loaded")
        return getattr(self.memory, method)(query, parameters)

    def _mark_down(self, error: Exception):
        logger.warning(f"Neo4j query failed ({type(error).__name__}); serving from snapshot")
        with self._lock:
            self.neo4j_state = UNREACHABLE
            self._last_probe = time.monotonic()
        self.cache.clear()

    def execute_query(self, query: str, parameters: dict | None = None) -> list:
        return self._run("execute_query", query, parameters)

    def execute_single(self, query: str, parameters: dict | None = None) -> dict | None:
        return self._run("execute_single", query, parameters)


_datastore: Datastore | None = None
_init_lock = threading.Lock()


def get_datastore() -> Datastore:
    global _datastore
    if _datastore is None:
        with _init_lock:
            if _datastore is None:
                _datastore = Datastore()
    return _datastore


def close_datastore():
    global _datastore
    if _datastore is not None:
        _datastore.close()
        _datastore = None
