#!/usr/bin/env python3
"""
Olam Codex CLI — thin wrapper over the service layer.
All real logic lives in app/; this file only parses arguments and calls services.
Commands are added phase by phase; stubs are here to show the planned shape.
"""
import typer

app = typer.Typer(help="Olam Codex: search and graph your D&D campaign.")


@app.command()
def ingest():
    """Pull recaps repo, clean text, chunk, and index in Elasticsearch."""
    from app import ingest as ingest_module
    ingest_module.run()


@app.command()
def search(query: str, results: int = typer.Option(5, help="Number of results to return")):
    """Semantic search over recap passages."""
    from app import search_service
    hits = search_service.search(query, k=results)
    search_service.print_results(hits)


@app.command()
def extract():
    """Extract entities and relationships from recaps into the graph."""
    from app import extract as extract_module
    extract_module.run()


@app.command()
def graph_stats():
    """Print entity and edge counts."""
    from app import graph_service
    from app.storage.factory import get_graph_store
    stats = graph_service.get_stats(get_graph_store())
    print(f"Entities : {stats['total_entities']}")
    for t, n in sorted(stats["entities_by_type"].items()):
        print(f"  {t:<10} {n}")
    print(f"Edges    : {stats['total_edges']}")
    for c, n in sorted(stats["edges_by_creator"].items()):
        print(f"  {c:<10} {n}")


@app.command()
def suggest():
    """(Phase 5) Print suggested new connections."""
    typer.echo("suggest: not yet implemented — coming in Phase 5.")


@app.command()
def serve():
    """(Phase 3) Start the FastAPI server with uvicorn."""
    import uvicorn
    uvicorn.run("app.api:app", host="0.0.0.0", port=8000, reload=True)


@app.command()
def add_recap(file: str):
    """(Phase 6) Ingest a single new recap file incrementally."""
    typer.echo(f"add-recap: not yet implemented — coming in Phase 6. File: {file!r}")


if __name__ == "__main__":
    app()
