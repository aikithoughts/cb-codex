from abc import ABC, abstractmethod


class GraphStore(ABC):
    """
    Abstract interface for graph persistence.
    All app code talks to this; never to SQLite or Mongo directly.
    Swap backends by changing GRAPH_BACKEND in .env — no app code changes.
    """

    # --- entities ---

    @abstractmethod
    def upsert_entity(self, name: str, type: str, aliases: list[str], description: str) -> str:
        """Insert or update an entity; return its string id."""

    @abstractmethod
    def get_entity(self, entity_id: str) -> dict | None:
        """Return entity dict or None if not found."""

    @abstractmethod
    def find_entity_by_name(self, name: str) -> dict | None:
        """Look up an entity by normalized name (for dedup)."""

    @abstractmethod
    def list_entities(self) -> list[dict]:
        """Return all entities."""

    # --- edges ---

    @abstractmethod
    def add_edge(
        self,
        source_id: str,
        target_id: str,
        relationship: str,
        source_recap: str,
        confidence: float,
        created_by: str,  # "human" or "ai"
    ) -> str:
        """Add an edge; return its string id."""

    @abstractmethod
    def delete_edge(self, edge_id: str) -> None:
        """Delete an edge by id."""

    @abstractmethod
    def list_edges(self) -> list[dict]:
        """Return all edges."""

    @abstractmethod
    def neighbors(self, entity_id: str) -> list[dict]:
        """Return one-hop neighbors of an entity."""

    # --- whole-graph fetch ---

    @abstractmethod
    def export_graph(self) -> dict:
        """Return {entities: [...], edges: [...]} for the UI."""
