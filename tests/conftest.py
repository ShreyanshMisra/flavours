"""
Pytest configuration.

api/ and etl/ are on the import path via pyproject.toml. The tests never
talk to a real database: DATA_BACKEND=memory keeps the datastore on the
bundled snapshot, and the route tests swap in a fake service on top of that.
"""

import os

os.environ["DATA_BACKEND"] = "memory"
os.environ.pop("NEO4J_PASSWORD", None)
