"""
Graph business logic — dedup, writing extraction results, stats.
Calls only GraphStore methods. No SQL or Mongo imports here.
"""
from app.storage.base import GraphStore


def process_extraction(store: GraphStore, extraction: dict, source_recap: str) -> dict:
    """
    Write one recap's extraction result (parsed JSON from extract.py) into the graph.
    Returns {"entities_added": n, "entities_updated": n, "edges_added": n}.
    """
    entities_added = 0
    entities_updated = 0
    edges_added = 0

    # Map entity name -> id so we can resolve relationship source/target.
    name_to_id: dict[str, str] = {}

    for ent in extraction.get("entities", []):
        name = ent.get("name", "").strip()
        if not name:
            continue
        existing = store.find_entity_by_name(name)
        entity_id = store.upsert_entity(
            name=name,
            type=ent.get("type", "person"),
            aliases=ent.get("aliases", []),
            description=ent.get("description", ""),
        )
        name_to_id[name] = entity_id
        if existing:
            entities_updated += 1
        else:
            entities_added += 1

    for rel in extraction.get("relationships", []):
        source_name = rel.get("source", "").strip()
        target_name = rel.get("target", "").strip()
        verb = rel.get("verb", "").strip()
        confidence = float(rel.get("confidence", 1.0))

        if not source_name or not target_name or not verb:
            continue
        # Resolve names — look up in this recap's entity map first, then the store.
        source_id = name_to_id.get(source_name) or _lookup(store, source_name)
        target_id = name_to_id.get(target_name) or _lookup(store, target_name)
        if not source_id or not target_id:
            continue  # entity not found — skip rather than create a dangling edge

        store.add_edge(
            source_id=source_id,
            target_id=target_id,
            relationship=verb,
            source_recap=source_recap,
            confidence=confidence,
            created_by="ai",
        )
        edges_added += 1

    return {
        "entities_added": entities_added,
        "entities_updated": entities_updated,
        "edges_added": edges_added,
    }


def get_stats(store: GraphStore) -> dict:
    """Return entity and edge counts, with a breakdown by entity type."""
    entities = store.list_entities()
    edges = store.list_edges()

    by_type: dict[str, int] = {}
    for e in entities:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1

    by_creator: dict[str, int] = {}
    for ed in edges:
        by_creator[ed["created_by"]] = by_creator.get(ed["created_by"], 0) + 1

    return {
        "total_entities": len(entities),
        "total_edges": len(edges),
        "entities_by_type": by_type,
        "edges_by_creator": by_creator,
    }


def _lookup(store: GraphStore, name: str) -> str | None:
    """Look up an entity id by name; return None if not found."""
    entity = store.find_entity_by_name(name)
    return entity["id"] if entity else None
