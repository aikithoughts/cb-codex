import json
import sqlite3
import uuid
from pathlib import Path

from app.storage.base import GraphStore


def _normalize(name: str) -> str:
    """Canonical form used for dedup lookups — case-insensitive, stripped."""
    return name.lower().strip()


class SQLiteStore(GraphStore):
    """
    SQLite adapter — default for local development.
    Schema lives entirely in _migrate(); adding a column means adding it there.
    IDs are UUID strings; nothing outside this file ever sees raw SQLite rowids.
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    def _migrate(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS entities (
                id               TEXT PRIMARY KEY,
                name             TEXT NOT NULL,
                name_normalized  TEXT NOT NULL UNIQUE,
                type             TEXT NOT NULL,
                aliases          TEXT NOT NULL DEFAULT '[]',
                description      TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS edges (
                id           TEXT PRIMARY KEY,
                source_id    TEXT NOT NULL REFERENCES entities(id),
                target_id    TEXT NOT NULL REFERENCES entities(id),
                relationship TEXT NOT NULL,
                source_recap TEXT NOT NULL DEFAULT '',
                confidence   REAL NOT NULL DEFAULT 1.0,
                created_by   TEXT NOT NULL DEFAULT 'ai'
            );
        """)
        self._conn.commit()

    # --- internal helpers ---

    def _entity(self, row) -> dict:
        d = dict(row)
        d["aliases"] = json.loads(d["aliases"])
        return d

    # --- entities ---

    def upsert_entity(self, name: str, type: str, aliases: list[str], description: str) -> str:
        existing = self.find_entity_by_name(name)
        if existing:
            entity_id = existing["id"]
            # Keep the longer description; union alias lists.
            new_desc = description if len(description) > len(existing["description"]) else existing["description"]
            new_aliases = sorted(set(existing["aliases"]) | set(aliases))
            self._conn.execute(
                "UPDATE entities SET description=?, aliases=? WHERE id=?",
                (new_desc, json.dumps(new_aliases), entity_id),
            )
            self._conn.commit()
            return entity_id

        entity_id = str(uuid.uuid4())
        self._conn.execute(
            "INSERT INTO entities (id, name, name_normalized, type, aliases, description) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (entity_id, name, _normalize(name), type, json.dumps(aliases), description),
        )
        self._conn.commit()
        return entity_id

    def get_entity(self, entity_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM entities WHERE id=?", (entity_id,)
        ).fetchone()
        return self._entity(row) if row else None

    def find_entity_by_name(self, name: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM entities WHERE name_normalized=?", (_normalize(name),)
        ).fetchone()
        return self._entity(row) if row else None

    def list_entities(self) -> list[dict]:
        rows = self._conn.execute("SELECT * FROM entities ORDER BY name").fetchall()
        return [self._entity(r) for r in rows]

    # --- edges ---

    def add_edge(
        self, source_id: str, target_id: str, relationship: str,
        source_recap: str, confidence: float, created_by: str,
    ) -> str:
        edge_id = str(uuid.uuid4())
        self._conn.execute(
            "INSERT INTO edges (id, source_id, target_id, relationship, source_recap, confidence, created_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (edge_id, source_id, target_id, relationship, source_recap, confidence, created_by),
        )
        self._conn.commit()
        return edge_id

    def delete_edge(self, edge_id: str) -> None:
        self._conn.execute("DELETE FROM edges WHERE id=?", (edge_id,))
        self._conn.commit()

    def list_edges(self) -> list[dict]:
        rows = self._conn.execute("SELECT * FROM edges").fetchall()
        return [dict(r) for r in rows]

    def neighbors(self, entity_id: str) -> list[dict]:
        """Return one-hop neighbors with edge metadata."""
        # outgoing: this entity is the source
        out_rows = self._conn.execute("""
            SELECT e.*, ed.id AS edge_id, ed.relationship, ed.confidence,
                   ed.created_by, ed.source_recap, 'out' AS direction
            FROM edges ed JOIN entities e ON ed.target_id = e.id
            WHERE ed.source_id = ?
        """, (entity_id,)).fetchall()
        # incoming: this entity is the target
        in_rows = self._conn.execute("""
            SELECT e.*, ed.id AS edge_id, ed.relationship, ed.confidence,
                   ed.created_by, ed.source_recap, 'in' AS direction
            FROM edges ed JOIN entities e ON ed.source_id = e.id
            WHERE ed.target_id = ?
        """, (entity_id,)).fetchall()
        results = []
        for row in list(out_rows) + list(in_rows):
            d = dict(row)
            # aliases is stored as JSON in the entities table
            if "aliases" in d and isinstance(d["aliases"], str):
                d["aliases"] = json.loads(d["aliases"])
            results.append(d)
        return results

    # --- whole-graph fetch ---

    def export_graph(self) -> dict:
        return {"entities": self.list_entities(), "edges": self.list_edges()}
