"""
Hybrid search: kNN semantic + BM25 keyword, fused with Reciprocal Rank Fusion (RRF).
Pure semantic search misses named entities (e.g. "Lower Jaw mountain range") that appear
briefly in a long chunk; keyword search catches them. RRF combines both rank lists without
needing to tune score weights. We implement RRF in Python rather than using the ES
retriever API, which requires ES 8.14+.
"""
from app.clients import get_es, get_openai
from app.config import EMBED_MODEL, ES_INDEX

# How many candidates to fetch from each retriever before fusing.
# Larger pool = better recall; 50 is plenty for this corpus size.
_CANDIDATES = 50

# RRF rank constant. 60 is the standard default from the original RRF paper.
_RRF_K = 60

SOURCE_FIELDS = ["text", "recap_slug", "chapter_num", "chapter_title",
                 "session_date", "tags", "chunk_index"]


def _rrf_merge(knn_hits: list, bm25_hits: list, top_k: int) -> list[dict]:
    """
    Reciprocal Rank Fusion: score(doc) = sum over rank lists of 1 / (RRF_K + rank).
    Each hit from ES looks like {"_id": ..., "_source": {...}}.
    """
    scores: dict[str, float] = {}
    sources: dict[str, dict] = {}

    for rank, hit in enumerate(knn_hits):
        doc_id = hit["_id"]
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (_RRF_K + rank + 1)
        sources[doc_id] = hit["_source"]

    for rank, hit in enumerate(bm25_hits):
        doc_id = hit["_id"]
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (_RRF_K + rank + 1)
        if doc_id not in sources:
            sources[doc_id] = hit["_source"]

    ranked = sorted(scores, key=lambda d: scores[d], reverse=True)
    return [{"score": scores[doc_id], **sources[doc_id]} for doc_id in ranked[:top_k]]


def search(query: str, k: int = 5) -> list[dict]:
    """
    Hybrid search: embed *query* for kNN, and also run a BM25 keyword match.
    Returns the top-k results after RRF fusion, so both semantically-similar
    passages and exact-name matches surface.
    Each result dict has: score, text, recap_slug, chapter_num, chapter_title,
    session_date, tags, chunk_index.
    """
    es = get_es()
    openai_client = get_openai()

    resp = openai_client.embeddings.create(input=[query], model=EMBED_MODEL)
    query_vector = resp.data[0].embedding

    knn_resp = es.search(
        index=ES_INDEX,
        body={
            "knn": {
                "field":          "embedding",
                "query_vector":   query_vector,
                "k":              _CANDIDATES,
                "num_candidates": _CANDIDATES * 4,
            },
            "size":    _CANDIDATES,
            "_source": SOURCE_FIELDS,
        },
    )

    bm25_resp = es.search(
        index=ES_INDEX,
        body={
            "query":   {"match": {"text": {"query": query}}},
            "size":    _CANDIDATES,
            "_source": SOURCE_FIELDS,
        },
    )

    return _rrf_merge(
        knn_resp["hits"]["hits"],
        bm25_resp["hits"]["hits"],
        top_k=k,
    )


def print_results(results: list[dict]):
    """Human-readable output for CLI use."""
    if not results:
        print("No results found.")
        return
    for r in results:
        chapter = f"Chapter {r.get('chapter_num', '?')}" if r.get("chapter_num") else r.get("recap_slug", "")
        date = r.get("session_date", "")
        print(f"\n[{r['score']:.4f}] {chapter}  ({date})")
        if r.get("chapter_title"):
            print(f"  Title  : {r['chapter_title']}")
        snippet = r.get("text", "")[:600].replace("\n", " ")
        print(f"  Excerpt: {snippet}...")
