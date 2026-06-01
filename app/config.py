import os
from dotenv import load_dotenv

load_dotenv()

# Elasticsearch
ES_HOST = os.environ.get("ES_HOST", "http://localhost:9200")
ES_INDEX = os.environ.get("ES_INDEX", "olam-recaps")

# OpenAI
EMBED_MODEL = "text-embedding-3-small"
EMBED_DIMS = 1536
BATCH_SIZE = 50  # match elastic-vecna's batch approach to control cost
EXTRACT_MODEL = "gpt-4o-mini"  # used for entity/relationship extraction
EXTRACT_CACHE_DIR = "data/extract_cache"  # cache LLM responses to avoid re-billing on re-runs
SUMMARY_CACHE_DIR = "data/summary_cache"  # cache per-entity summaries

# Recaps source
RECAPS_REPO = os.environ.get("RECAPS_REPO", "https://github.com/HiltonTod/dnd.git")
RECAPS_DIR = "data/recaps"
POSTS_SUBDIR = "_posts"

# Graph storage
GRAPH_BACKEND = os.environ.get("GRAPH_BACKEND", "sqlite")
GRAPH_DB_PATH = os.environ.get("GRAPH_DB_PATH", "data/graph.sqlite")
MONGO_URI = os.environ.get("MONGO_URI", "")
MONGO_DB = os.environ.get("MONGO_DB", "olam_codex")
