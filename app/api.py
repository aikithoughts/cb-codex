from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from app import search_service
from app.clients import get_openai
from app.config import EXTRACT_MODEL, SUMMARY_CACHE_DIR
from app.storage.factory import get_graph_store

app = FastAPI(
    title="Olam Codex API",
    description="Knowledge graph and search for the Dungeons & Flagons campaign.",
)

_WEB_DIR = Path(__file__).parent.parent / "web"


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(
        _WEB_DIR / "index.html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/graph", summary="Full graph as Cytoscape-compatible JSON")
def get_graph():
    store = get_graph_store()
    data = store.export_graph()

    nodes = [
        {
            "data": {
                "id":          e["id"],
                "label":       e["name"],
                "type":        e["type"],
                "description": e["description"],
                "aliases":     e["aliases"],
            }
        }
        for e in data["entities"]
    ]
    edges = [
        {
            "data": {
                "id":           ed["id"],
                "source":       ed["source_id"],
                "target":       ed["target_id"],
                "label":        ed["relationship"],
                "relationship": ed["relationship"],
                "confidence":   ed["confidence"],
                "created_by":   ed["created_by"],
                "source_recap": ed["source_recap"],
            }
        }
        for ed in data["edges"]
    ]
    return {"elements": {"nodes": nodes, "edges": edges}}


@app.get("/summary/{entity_id}", summary="Generate (and cache) a short paragraph summary for an entity")
def get_summary(entity_id: str):
    cache_path = Path(SUMMARY_CACHE_DIR) / f"{entity_id}.txt"
    if cache_path.exists():
        return {"summary": cache_path.read_text(), "cached": True}

    store = get_graph_store()
    entity = store.get_entity(entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")

    # Search for the most relevant recap passages about this entity
    name = entity["name"]
    results = search_service.search(name, k=8)
    if not results:
        return {"summary": f"No recap passages found mentioning {name}.", "cached": False}

    passages = "\n\n---\n\n".join(r["text"] for r in results[:6])

    openai_client = get_openai()
    response = openai_client.chat.completions.create(
        model=EXTRACT_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    'You are a knowledgeable narrator for a D&D campaign called '
                    '"Dungeons & Flagons" set in the lands of Olam. '
                    "Based only on the session recap passages provided, write a clear "
                    "2–3 sentence summary of who or what the named entity is. "
                    "Cover their role in the story, key relationships, and what makes "
                    "them notable. Write in present tense. Be specific and factual — "
                    "do not invent anything not supported by the passages."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Entity: {name} (type: {entity['type']})\n\n"
                    f"Recap passages:\n{passages}"
                ),
            },
        ],
        max_tokens=220,
    )

    summary = response.choices[0].message.content.strip()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(summary)
    return {"summary": summary, "cached": False}


@app.get("/search", summary="Hybrid semantic + keyword search over recap passages")
def search(
    q: str = Query(..., description="Natural language search query"),
    k: int = Query(5, description="Number of results to return"),
):
    try:
        results = search_service.search(q, k=k)
        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
