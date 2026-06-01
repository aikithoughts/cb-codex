# BUILD_PLAN.md — Olam Codex

Build in phases. Each phase produces something you can *use and verify* before moving on.
This is the single biggest thing that makes Claude Code reliable: small, checkable steps.

Paste the **prompt** for one phase, let Claude Code finish it, run the **verify** commands
yourself, and only then move to the next phase. If a phase goes sideways, you can stop and
fix it without a half-built mess everywhere.

---

## Phase 0 — Scaffold (15 min)

**Prompt:**
> Read CLAUDE.md. Set up the repo skeleton exactly as described under "Repo layout":
> create the folders and empty module files, `requirements.txt` (fastapi, uvicorn,
> elasticsearch, openai, python-dotenv, and a CLI lib — use Typer), `.env.example`,
> `.gitignore`, and a stub `config.py` and `clients.py` (port `get_clients()` from
> elastic-vecna's search.py, splitting it into `get_es()` and `get_openai()` with the
> same friendly missing-key error). Don't build features yet. Then tell me how to create
> the virtualenv and install requirements.

**Verify:** virtualenv installs cleanly; `python -c "import app.clients"` runs without error.

---

## Phase 1 — Ingest + search (the high-value core; reuses what you know)

**Prompt:**
> Implement `ingest.py` and `search_service.py`. Ingest should: clone/pull RECAPS_REPO
> into `data/recaps/`, read every `_posts/*.md`, parse the front matter, strip `<!-- -->`
> HTML comments, and convert `[text](url)` links to just `text`. Chunk each recap into
> passages (a few paragraphs each) carrying metadata: chapter number, session date, tags.
> Index the chunks in Elasticsearch using the elastic-vecna pattern (create the index with
> a mapping that includes a 1536-dim dense_vector `embedding` field; batch-embed with
> text-embedding-3-small, BATCH_SIZE 50; kNN search). Add CLI commands `ingest` and
> `search "<query>"`. Make ingest idempotent (re-running updates, never duplicates).

**Verify:**
```
# Elasticsearch must be running in Docker first (see CLAUDE.md)
python cli.py ingest
python cli.py search "who runs the map store in Elsemar?"
python cli.py search "the mountain range to the north"
```
You should get relevant recap passages back. This already satisfies goal #1.

---

## Phase 2 — Extract entities + relationships into the graph

**Prompt:**
> Implement the storage layer per CLAUDE.md's "Storage interface" section: `storage/base.py`
> (the `GraphStore` abstract class), `storage/sqlite_store.py` (the SQLite adapter, our local
> default), and a factory that selects the adapter from `GRAPH_BACKEND`. Leave a stub
> `storage/mongo_store.py` with the same methods raising NotImplementedError for now — we'll
> fill it in when we host. Then implement `graph_service.py` (dedup logic, writes — calling
> only `GraphStore`, no SQL) and `extract.py`. Extraction sends each cleaned recap to the LLM
> and asks for people and places plus relationships, returned as strict JSON (give the model
> an explicit schema and tell it to return ONLY JSON). Deduplicate entities by normalized
> name, tag every edge `created_by="ai"`, and record which recap it came from. Add CLI
> commands `extract` and `graph-stats`.

**Verify:**
```
python cli.py extract
python cli.py graph-stats     # prints counts of entities + edges
```
Spot-check: do Gven, Dolor, Cindel, Ben, Wayside show up with sensible links? Eyeball ~10
edges for accuracy. This is the phase most worth reviewing by hand.

---

## Phase 3 — Web UI: the knowledge map (goal #2)

**Prompt:**
> Implement `api.py` (FastAPI) with endpoints: `GET /graph` (returns entities+edges as
> Cytoscape JSON), `GET /search?q=` (calls search_service). Build `web/index.html`: load
> Cytoscape.js from a CDN, fetch `/graph`, render an interactive node-link diagram (color
> nodes by type: person vs place), with a search box that hits `/search` and lists results.
> Add a CLI command `serve` that runs uvicorn. Keep the HTML in one file, no build step.

**Verify:**
```
python cli.py serve
# open http://localhost:8000 — graph renders, you can drag nodes, search works
# open http://localhost:8000/docs — FastAPI's auto API docs
```

---

## Phase 4 — Make new connections by hand (goal #3)

**Prompt:**
> Add `POST /edges` (create an edge, `created_by="human"`) and `DELETE /edges/{id}` to the
> API and matching `graph_service` functions. In the web UI, let me select two nodes and
> add a relationship between them, and delete edges I select. Human edges should look
> visually distinct from AI ones (e.g. solid vs dashed lines).

**Verify:** add an edge in the UI, refresh, confirm it persists in SQLite.

---

## Phase 5 — Suggest new connections (goal #4)

**Prompt:**
> Implement `suggest.py` with two strategies. (a) Co-occurrence: find entity pairs that
> appear together in many recaps but have no edge yet — cheap, no LLM. (b) LLM: for top
> co-occurring pairs, send the relevant recap passages and ask the model to propose a
> relationship with a one-sentence justification and a confidence score. Expose
> `GET /suggestions`; in the UI show suggestions as a review list where I can Accept (writes
> a human edge) or Dismiss each one.

**Verify:**
```
python cli.py suggest        # prints proposed connections
# in UI: accept one, confirm it becomes a real edge
```

---

## Phase 6 — Upload new recaps (goal #5)

**Prompt:**
> Add `POST /recaps` (accept pasted text or an uploaded .md) that runs the same clean →
> chunk → embed → index → extract pipeline for a single new recap incrementally, and a CLI
> `add-recap <file>`. Don't re-process everything; just the new one.

**Verify:** add a short fake recap, then search for a detail in it and confirm new graph
entities appear.

---

## Phase 7 (later) — Harden as an API for your friend's app

Not needed for local use. When you get there: fill in `storage/mongo_store.py` and set
`GRAPH_BACKEND=mongo` (the rest of the app won't change — that's the whole point of the
interface), then add CORS config, simple API-key auth, request validation, and rate limiting.
Because everything already runs through FastAPI and `GraphStore`, this is configuration and a
new adapter — not a rewrite. Tell Claude Code "prepare api.py for external consumption" and
it'll know what you mean.

---

### Tips for steering Claude Code well
- If a response starts sprawling, say "just Phase N, nothing else."
- After any failure, paste the **full error** and say "diagnose before changing anything."
- Ask it to run the verify commands itself and show you the output before declaring success.
- Commit to git after each green phase, so you always have a working checkpoint.
