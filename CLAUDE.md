# CLAUDE.md — Olam Codex

> Drop this file in the root of the new repo. Claude Code reads it automatically and
> uses it as the source of truth for how to build this project. Edit the bracketed
> choices, then start with Phase 1 from BUILD_PLAN.md.

## What this is

A local tool for exploring a long-running Dungeons & Dragons campaign ("Dungeons &
Flagons," set in the lands of Olam). It ingests session recaps and lets the user:

1. Search recaps in plain English (semantic + keyword).
2. See a knowledge map of how people and places connect.
3. Add new connections by hand.
4. Get AI-suggested new connections.
5. Upload new recaps and have them folded into search + the graph.

The user is the DM. He is an experienced technical writer and content strategist but
**not** an experienced software developer. Favor clear, conventional code over clever
code. Explain non-obvious choices in comments. When something could break at runtime,
fail loudly with a plain-English message (see elastic-vecna's `search.py`, which prints
a helpful error when `OPENAI_API_KEY` is missing — match that style).

## Source data

Recaps live in a separate Jekyll repo: https://github.com/HiltonTod/dnd

- 84 Markdown files in `_posts/`, named `YYYY-MM-DD-chapter-N.md`.
- Each file has YAML front matter: `title`, `date`, `sessiondate`, `categories`, `tags`
  (sometimes `modified`).
- The body is narrative prose with two things to clean before indexing:
  - Markdown links to D&D Beyond, e.g. `[Charm](https://www.dndbeyond.com/spells/...)`.
    Keep the link **text**, drop the URL.
  - Hidden HTML comments containing fight choreography / initiative / step-by-step
    notes: `<!-- ... -->`. **Strip these entirely** — they are not story content.
- Entities to extract are **people** (party members, NPCs, gods) and **places**
  (towns, shops, regions, dungeons). Relationships are things like "works at,"
  "ally of," "located in," "enemy of," "owns."

Do NOT vendor the recaps into this repo. Pull them at ingest time (git clone/pull into
a gitignored `data/recaps/` directory) so the source stays canonical.

## Architecture (the important part)

One Python service layer. Three thin faces call into it. Never duplicate logic across
the faces — they all call the same service functions.

```
                 ┌───────────────────────────────┐
   CLI  ────────▶│                               │────▶ Elasticsearch  (search)
   Web UI ──────▶│   service layer (the "brain") │                ┌─ SQLite   (local dev)
   HTTP API ────▶│                               │────▶ GraphStore ┤
                 └───────────────────────────────┘    (interface)  └─ MongoDB  (hosted)
                                 │
                                 └─────────────────────▶ OpenAI    (embeddings + extraction)
```

- **Web framework: FastAPI.** This is deliberate. The user will eventually expose an API
  for a friend's web app. FastAPI means the local CLI, the local web page, AND the future
  API are all the same backend — no rewrite. Auto-generated docs at `/docs` are a bonus.
- **Search store: Elasticsearch**, reusing the elastic-vecna pattern exactly:
  - Embedding model `text-embedding-3-small` (1536 dims), kNN search, batch embedding.
  - Run ES locally in Docker, same command as elastic-vecna's README.
- **Graph store: behind a `GraphStore` interface, with two adapters.**
  - **SQLite** is the default for local dev: zero-ops, just a file, right-sized for a few
    hundred entities. [Default backend.]
  - **MongoDB** is the hosting target: the user hosts other projects on Mongo, so a hosted
    deploy should be able to use it by setting one env var — no app changes.
  - The rest of the app NEVER imports SQLite or Mongo directly. It only calls `GraphStore`
    methods. Swapping backends is selecting an adapter, not editing the app. (See the
    "Storage interface" section below.)
  - Conceptual schema both adapters implement: `entities` (id, name, type, aliases,
    description) and `edges` (id, source_id, target_id, relationship, source_recap,
    confidence, created_by). `created_by` is `"human"` or `"ai"` so manual and suggested
    edges are distinguishable. (Neo4j would be a third adapter only if traversal ever
    becomes the center of gravity — not now.)
- **Graph visualization: Cytoscape.js**, loaded from a CDN in a single static HTML page.
  No npm, no build step. The page fetches graph JSON from the FastAPI backend.
- **Embeddings + extraction: OpenAI**, reusing the user's existing key/pattern.

## Storage interface (the swap that keeps hosting easy)

`storage/base.py` defines one abstract class that both adapters implement. Everything in the
app talks to this, never to a database directly. This is what makes SQLite→MongoDB a config
change instead of a rewrite.

```python
class GraphStore(ABC):
    # entities
    def upsert_entity(self, name, type, aliases, description) -> str: ...   # returns id
    def get_entity(self, entity_id) -> dict | None: ...
    def find_entity_by_name(self, name) -> dict | None: ...                 # for dedup
    def list_entities(self) -> list[dict]: ...
    # edges
    def add_edge(self, source_id, target_id, relationship,
                 source_recap, confidence, created_by) -> str: ...
    def delete_edge(self, edge_id) -> None: ...
    def list_edges(self) -> list[dict]: ...
    def neighbors(self, entity_id) -> list[dict]: ...                       # one-hop traversal
    # whole-graph fetch for the UI
    def export_graph(self) -> dict: ...                                     # {entities, edges}
```

- A factory picks the adapter from `GRAPH_BACKEND` (`"sqlite"` or `"mongo"`); the app calls
  the factory once and passes the resulting `GraphStore` around.
- Keep the method set small and storage-agnostic. No SQL strings or Mongo queries leak above
  the adapter boundary. `graph_service.py` holds the *logic* (dedup rules, suggestion writes);
  the adapters hold only the *persistence*.
- Both adapters must behave identically from the caller's view — same inputs, same shapes out.
  Worth a tiny shared test that runs against both.
- **IDs are always plain strings above the adapter boundary.** SQLite can hand out string ids
  directly; MongoDB's native `_id` is an `ObjectId`, so the Mongo adapter MUST convert
  `ObjectId`→`str` on the way out and `str`→`ObjectId` on the way in. Nothing outside
  `mongo_store.py` should ever see an `ObjectId`. This is the one place the two backends can
  silently diverge — pin it down here so it can't.

## Repo layout (target)

```
olam-codex/
├── CLAUDE.md                 # this file
├── BUILD_PLAN.md             # phased plan; do one phase at a time
├── README.md                 # written LAST, once things work
├── .env.example              # documents required env vars (copy to .env)
├── .gitignore
├── requirements.txt
├── docker/                   # or just document the docker run command in README
├── app/
│   ├── config.py             # loads .env, constants (index name, model, paths)
│   ├── clients.py            # get_es(), get_openai() with friendly errors
│   ├── ingest.py             # pull recaps, clean text, chunk
│   ├── search_service.py     # embed + index + kNN  (port of elastic-vecna)
│   ├── graph_service.py      # graph logic; calls GraphStore — NO sqlite/mongo here
│   ├── storage/
│   │   ├── base.py           # GraphStore abstract interface (the contract)
│   │   ├── sqlite_store.py   # SQLite adapter (default, local dev)
│   │   └── mongo_store.py    # MongoDB adapter (hosting target)
│   ├── extract.py            # LLM entity + relationship extraction
│   ├── suggest.py            # co-occurrence + LLM connection suggestions
│   └── api.py                # FastAPI app; routes call the services above
├── cli.py                    # argparse/Typer CLI; calls the same services
└── web/
    └── index.html            # Cytoscape graph + search box (static)
```

## Conventions

- Python 3.10+. Use a virtualenv (`.venv`), same as elastic-vecna.
- Keep secrets in `.env`; never commit them. `.env.example` lists every required var.
- Service functions are pure-ish and importable: the CLI and API must both be able to
  call `search_service.search(query, ...)` without spinning up a web server.
- Storage stays behind `GraphStore`: no `sqlite3`/`pymongo` imports anywhere except inside
  their own adapter file. If you're tempted to write SQL in `graph_service.py`, stop — add a
  method to the interface instead.
- Match elastic-vecna's batch-embedding approach (`BATCH_SIZE = 50`) to control cost.
- Idempotent ingest: re-running ingest on the same recap must update, not duplicate.

## Deployment / setup requirements (state these to the user UP FRONT)

Before anything runs, the user needs:

- **Docker** running, with Elasticsearch started:
  `docker run -d --name elasticsearch -p 9200:9200 -e "discovery.type=single-node" -e "xpack.security.enabled=false" docker.elastic.co/elasticsearch/elasticsearch:8.13.0`
- **Python 3.10+** and a virtualenv.
- **An OpenAI API key** in `.env` (`OPENAI_API_KEY=...`).
- **Git** (the ingest step clones the recaps repo).

Required env vars (put in `.env.example`):

```
OPENAI_API_KEY=your-key-here
ES_HOST=http://localhost:9200
ES_INDEX=olam-recaps
RECAPS_REPO=https://github.com/HiltonTod/dnd.git

# Graph storage: pick the backend, configure the one you're using.
GRAPH_BACKEND=sqlite            # "sqlite" (local dev) or "mongo" (hosted)
GRAPH_DB_PATH=data/graph.sqlite # used when GRAPH_BACKEND=sqlite
MONGO_URI=                      # used when GRAPH_BACKEND=mongo, e.g. mongodb+srv://...
MONGO_DB=olam_codex             # used when GRAPH_BACKEND=mongo
```

For local development, leave `GRAPH_BACKEND=sqlite` and ignore the Mongo vars. `pymongo` is
only needed when actually using the Mongo backend — keep it as an optional/extra dependency
so local setup doesn't require it.

`.gitignore` must include at least: `.env`, `.venv/`, `data/`, `__pycache__/`, `*.sqlite`.

## Working agreement for Claude Code

- Build **one phase at a time** from BUILD_PLAN.md. Do not jump ahead.
- After each phase, give the user the exact commands to verify it works, and wait.
- Diagnose before fixing: if something fails, read the actual error and explain the
  cause before changing code.
- Verify before reporting success: actually run the thing, don't assume.
- When a step has a prerequisite (a service that must be running, a var that must be
  set), say so before the user hits the wall.
