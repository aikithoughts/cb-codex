# Olam Codex

A local tool for exploring the *Dungeons & Flagons* D&D campaign, set in the lands of Olam.

It ingests session recaps and lets you:

1. **Search** recaps in plain English — semantic + keyword search
2. **See a knowledge map** of how people and places connect
3. **Browse entity details** — click any node to see who they are, their connections, and an AI-generated summary drawn from the recaps
4. **Add new connections** by hand *(Phase 4 — coming soon)*
5. **Upload new recaps** and fold them into search + the graph *(Phase 6 — coming soon)*

---

## Prerequisites

You need four things installed before anything will run:

- **Python 3.10+**
- **Docker** (to run Elasticsearch locally)
- **Git** (to pull the recaps)
- **An OpenAI API key** — the app uses it for embeddings and entity extraction

---

## Setup

### 1. Clone this repo

```bash
git clone https://github.com/YOUR_USERNAME/olam-codex.git
cd olam-codex
```

### 2. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Add your OpenAI API key

```bash
cp .env.example .env
```

Open `.env` and fill in your key:

```
OPENAI_API_KEY=sk-...
```

Leave everything else as-is for local use.

### 4. Start Elasticsearch

```bash
docker run -d --name elasticsearch -p 9200:9200 \
  -e "discovery.type=single-node" \
  -e "xpack.security.enabled=false" \
  docker.elastic.co/elasticsearch/elasticsearch:8.13.0
```

You only need to do this once. After that, `docker start elasticsearch` is enough.

---

## First run

Run these three commands in order. Each one takes a few minutes.

```bash
# Pull the recaps and index them for search (~2 min)
python cli.py ingest

# Extract people, places, and relationships into the knowledge graph (~5 min, calls OpenAI)
python cli.py extract

# Start the web UI
python cli.py serve
```

Then open **http://localhost:8000** in your browser.

> **Note:** `extract` makes ~84 OpenAI API calls on first run. Results are cached to
> `data/extract_cache/` so re-running is free and instant.

---

## Usage

### Web UI

Open **http://localhost:8000** after running `python cli.py serve`.

- **Filter bar** — narrow the graph by number of connections or entity type
- **Click any node** — see its description, aliases, and all connections
- **✦ Summarize from recaps** — generates a short paragraph about that entity from the campaign text (cached after first use)
- **Search bar** — finds relevant passages from any recap in plain English
- **Zoom controls** — `+` / `−` / `fit` buttons, or scroll wheel; click any node to zoom into its neighborhood
- **Click the background** to reset the view

### CLI

```bash
python cli.py ingest          # pull latest recaps and re-index
python cli.py search "query"  # search from the terminal
python cli.py extract         # re-run entity extraction (uses cache)
python cli.py graph-stats     # print entity and edge counts
python cli.py serve           # start the web server
```

---

## How it works

```
CLI / Web UI → service layer → Elasticsearch  (search)
                             → SQLite          (knowledge graph)
                             → OpenAI          (embeddings + extraction)
```

- **Search** uses hybrid retrieval: semantic kNN + BM25 keyword, fused with Reciprocal Rank Fusion (RRF). This means exact name matches ("Lower Jaw mountain range") surface alongside conceptually-similar results.
- **Extraction** sends each recap to `gpt-4o-mini` with a structured prompt that pulls out named entities and relationships as JSON. Every edge records which recap it came from and a confidence score.
- **Summaries** are generated on demand: the app searches for the most relevant passages about an entity, then asks the model to write a short paragraph. Each summary is cached to disk.

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | *(required)* | Your OpenAI key |
| `ES_HOST` | `http://localhost:9200` | Elasticsearch URL |
| `ES_INDEX` | `olam-recaps` | Index name |
| `RECAPS_REPO` | *(set in .env.example)* | Git URL for the recaps |
| `GRAPH_BACKEND` | `sqlite` | `sqlite` (local) or `mongo` (hosted) |
| `GRAPH_DB_PATH` | `data/graph.sqlite` | SQLite file path |

See `.env.example` for the full list.

---

## Project layout

```
olam-codex/
├── cli.py              # command-line interface
├── requirements.txt
├── .env.example        # copy to .env and fill in your key
├── app/
│   ├── config.py       # all settings in one place
│   ├── clients.py      # Elasticsearch + OpenAI connections
│   ├── ingest.py       # pull recaps, clean, chunk, index
│   ├── search_service.py  # hybrid search
│   ├── extract.py      # LLM entity extraction
│   ├── graph_service.py   # graph logic
│   ├── api.py          # FastAPI backend
│   └── storage/        # SQLite adapter (MongoDB adapter stubbed for later)
└── web/
    └── index.html      # Cytoscape.js knowledge map (no build step)
```
