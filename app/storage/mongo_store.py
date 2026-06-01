from app.storage.base import GraphStore


class MongoStore(GraphStore):
    """
    MongoDB adapter — for hosted deployment.
    All ObjectIds are converted to plain strings at the adapter boundary;
    nothing outside this file ever sees a raw ObjectId.
    Implemented in Phase 7.
    """

    def __init__(self, uri: str, db_name: str):
        self.uri = uri
        self.db_name = db_name

    def upsert_entity(self, name, type, aliases, description) -> str:
        raise NotImplementedError("MongoStore will be implemented in Phase 7")

    def get_entity(self, entity_id) -> dict | None:
        raise NotImplementedError

    def find_entity_by_name(self, name) -> dict | None:
        raise NotImplementedError

    def list_entities(self) -> list[dict]:
        raise NotImplementedError

    def add_edge(self, source_id, target_id, relationship, source_recap, confidence, created_by) -> str:
        raise NotImplementedError

    def delete_edge(self, edge_id) -> None:
        raise NotImplementedError

    def list_edges(self) -> list[dict]:
        raise NotImplementedError

    def neighbors(self, entity_id) -> list[dict]:
        raise NotImplementedError

    def export_graph(self) -> dict:
        raise NotImplementedError
