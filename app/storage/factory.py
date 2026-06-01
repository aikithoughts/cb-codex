import sys

from app.config import GRAPH_BACKEND, GRAPH_DB_PATH, MONGO_URI, MONGO_DB
from app.storage.base import GraphStore


def get_graph_store() -> GraphStore:
    """Return the configured GraphStore adapter. Selected by GRAPH_BACKEND env var."""
    if GRAPH_BACKEND == "sqlite":
        from app.storage.sqlite_store import SQLiteStore
        return SQLiteStore(db_path=GRAPH_DB_PATH)
    elif GRAPH_BACKEND == "mongo":
        if not MONGO_URI:
            print("Error: GRAPH_BACKEND=mongo but MONGO_URI is not set in .env.")
            sys.exit(1)
        from app.storage.mongo_store import MongoStore
        return MongoStore(uri=MONGO_URI, db_name=MONGO_DB)
    else:
        print(f"Error: Unknown GRAPH_BACKEND={GRAPH_BACKEND!r}. Must be 'sqlite' or 'mongo'.")
        sys.exit(1)
