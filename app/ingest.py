"""
Ingest pipeline: clone/pull recaps repo, clean text, chunk, embed, index in ES.
Idempotent: each chunk gets a stable _id (slug + chunk index), so re-running
updates existing documents rather than creating duplicates.
"""
import os
import re
import subprocess
from pathlib import Path

import frontmatter

from app.clients import get_es, get_openai
from app.config import (
    BATCH_SIZE,
    EMBED_DIMS,
    EMBED_MODEL,
    ES_INDEX,
    POSTS_SUBDIR,
    RECAPS_DIR,
    RECAPS_REPO,
)

PARAGRAPHS_PER_CHUNK = 4
MIN_CHUNK_WORDS = 30

INDEX_MAPPING = {
    "mappings": {
        "properties": {
            "text":          {"type": "text"},
            "recap_slug":    {"type": "keyword"},
            "chapter_num":   {"type": "integer"},
            "chapter_title": {"type": "keyword"},
            "session_date":  {"type": "keyword"},
            "tags":          {"type": "keyword"},
            "chunk_index":   {"type": "integer"},
            "embedding": {
                "type":       "dense_vector",
                "dims":       EMBED_DIMS,
                "index":      True,
                "similarity": "cosine",
            },
        }
    }
}


# ---------------------------------------------------------------------------
# Repo management
# ---------------------------------------------------------------------------

def pull_recaps():
    """Clone RECAPS_REPO into data/recaps/, or pull if it already exists."""
    recaps_path = Path(RECAPS_DIR)
    if (recaps_path / ".git").exists():
        print(f"Updating recaps repo in {RECAPS_DIR} ...")
        subprocess.run(["git", "-C", str(recaps_path), "pull", "--ff-only"],
                       check=True)
    else:
        print(f"Cloning {RECAPS_REPO} into {RECAPS_DIR} ...")
        recaps_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", RECAPS_REPO, str(recaps_path)], check=True)
    print("Recaps repo is up to date.")


# ---------------------------------------------------------------------------
# Text cleaning
# ---------------------------------------------------------------------------

def clean_text(text: str) -> str:
    """Strip HTML comments and collapse Markdown links to their link text."""
    # Remove <!-- ... --> comments (may span multiple lines)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    # [link text](url) → link text
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return text


# ---------------------------------------------------------------------------
# Parsing + chunking
# ---------------------------------------------------------------------------

def _chapter_num_from_slug(slug: str) -> int | None:
    """Extract chapter number from filename like '2023-04-01-chapter-12'."""
    m = re.search(r"chapter-(\d+)", slug)
    return int(m.group(1)) if m else None


def parse_recap(path: Path) -> dict:
    """Return cleaned text and metadata for one recap file."""
    post = frontmatter.load(str(path))
    slug = path.stem  # e.g. "2023-04-01-chapter-12"
    raw_body = post.content
    body = clean_text(raw_body)

    tags = post.metadata.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",")]

    return {
        "slug": slug,
        "chapter_num": _chapter_num_from_slug(slug),
        "chapter_title": str(post.metadata.get("title", slug)),
        "session_date": str(post.metadata.get("sessiondate", post.metadata.get("date", ""))),
        "tags": tags,
        "body": body,
    }


def chunk_recap(recap: dict) -> list[dict]:
    """Split a recap's body into passage chunks, each carrying recap metadata."""
    paragraphs = [p.strip() for p in recap["body"].split("\n\n") if p.strip()]
    chunks = []
    for i in range(0, len(paragraphs), PARAGRAPHS_PER_CHUNK):
        group = paragraphs[i: i + PARAGRAPHS_PER_CHUNK]
        text = "\n\n".join(group)
        if len(text.split()) < MIN_CHUNK_WORDS:
            continue
        chunks.append({
            "doc_id":        f"{recap['slug']}-{len(chunks)}",
            "text":          text,
            "recap_slug":    recap["slug"],
            "chapter_num":   recap["chapter_num"],
            "chapter_title": recap["chapter_title"],
            "session_date":  recap["session_date"],
            "tags":          recap["tags"],
            "chunk_index":   len(chunks),
        })
    return chunks


# ---------------------------------------------------------------------------
# Elasticsearch helpers
# ---------------------------------------------------------------------------

def ensure_index(es):
    """Create the ES index with mapping if it doesn't already exist."""
    if not es.indices.exists(index=ES_INDEX):
        es.indices.create(index=ES_INDEX, body=INDEX_MAPPING)
        print(f"Created index '{ES_INDEX}'.")
    else:
        print(f"Index '{ES_INDEX}' already exists.")


def _embed_batch(openai_client, texts: list[str]) -> list[list[float]]:
    resp = openai_client.embeddings.create(input=texts, model=EMBED_MODEL)
    return [item.embedding for item in resp.data]


def index_chunks(es, openai_client, chunks: list[dict]):
    """Embed and bulk-index a list of chunks. Uses stable _id for idempotency."""
    for batch_start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[batch_start: batch_start + BATCH_SIZE]
        texts = [c["text"] for c in batch]
        embeddings = _embed_batch(openai_client, texts)

        operations = []
        for chunk, embedding in zip(batch, embeddings):
            operations.append({"index": {"_index": ES_INDEX, "_id": chunk["doc_id"]}})
            doc = {k: v for k, v in chunk.items() if k != "doc_id"}
            doc["embedding"] = embedding
            operations.append(doc)

        es.bulk(operations=operations)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run():
    """Full ingest pipeline: pull → parse → chunk → embed → index."""
    pull_recaps()

    posts_dir = Path(RECAPS_DIR) / POSTS_SUBDIR
    md_files = sorted(posts_dir.glob("*.md"))
    if not md_files:
        print(f"No .md files found in {posts_dir}. Check RECAPS_DIR config.")
        return

    print(f"Found {len(md_files)} recap files.")

    es = get_es()
    openai_client = get_openai()
    ensure_index(es)

    total_chunks = 0
    for path in md_files:
        recap = parse_recap(path)
        chunks = chunk_recap(recap)
        if not chunks:
            continue
        index_chunks(es, openai_client, chunks)
        total_chunks += len(chunks)
        print(f"  {recap['slug']}: {len(chunks)} chunks")

    # Flush so results are immediately searchable
    es.indices.refresh(index=ES_INDEX)
    print(f"\nIngest complete. {len(md_files)} recaps, {total_chunks} chunks indexed.")
