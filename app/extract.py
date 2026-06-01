"""
LLM entity + relationship extraction.
One call per recap; results are cached to disk so re-runs during development
don't re-bill you. Delete data/extract_cache/<slug>.json to force a re-extraction.
"""
import json
import sys
from pathlib import Path

from app.clients import get_openai
from app.config import EXTRACT_CACHE_DIR, EXTRACT_MODEL, POSTS_SUBDIR, RECAPS_DIR
from app.graph_service import process_extraction
from app.ingest import parse_recap
from app.storage.factory import get_graph_store

# ---------------------------------------------------------------------------
# Prompt (from EXTRACTION_PROMPT.md)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You extract a knowledge graph from a single Dungeons & Dragons session recap set in the
lands of Olam. You return ONLY people and places and the relationships between them.

ENTITY TYPES (use exactly one per entity):
- person   — any named individual: player characters, NPCs, named monsters.
- place    — towns, regions, shops, taverns, dungeons, named geographic features.
- faction  — named groups, orders, or organizations (e.g. "the Low Elves").
- item     — named objects of story significance (e.g. "Chimera's Bane").
- deity    — named gods or worshipped powers.

RELATIONSHIP VERBS (prefer these; only invent a new one if none fits):
ally_of, enemy_of, member_of, works_at, owns, located_in, traveled_to, fought,
healed, killed, spoke_with, related_to, serves, created, seeks, guards.

RULES:
1. Extract ONLY entities and relationships that the text actually supports. Do not infer
   facts from world knowledge or from other recaps. If it isn't in this passage, omit it.
2. Every relationship MUST include a short verbatim "evidence" quote (<= 20 words) from the
   recap that supports it.
3. Resolve pronouns within this passage when the referent is unambiguous (e.g. "she" ->
   "Cindel"). If a referent is unclear, skip that relationship rather than guess.
4. Normalize each entity to its most complete name as it appears (e.g. use "Gven", not
   "the barbarian"). Record alternate names/titles in "aliases".
5. Give every entity a one-sentence "description" grounded only in this passage.
6. Assign each relationship a "confidence" from 0.0 to 1.0: 1.0 = stated outright,
   ~0.6 = strongly implied, below 0.5 = don't include it.
7. Direction matters: "source" does the verb to "target" (Cindel works_at -> Ben's farm).
8. Return ONLY a single JSON object matching the schema. No markdown, no commentary,
   no code fences.\
"""

# One-shot example so the model knows exactly what shape to return.
EXAMPLE_INPUT = """\
The group decides to swing by Scibbles & Nibs... Finally, they make it to the Buzzin Bee,
where Cindel exclaims "took ya long enough!" while chatting with Bonnie, the bartender...
Ben yells out "how could you, Cindel? Why are you stealing from me?"... Cindel is with
Preet and Grak, along with two others from the Low Elves.\
"""

EXAMPLE_OUTPUT = """\
{
  "entities": [
    {"name": "Cindel", "type": "person", "aliases": [], "description": "Caught stealing crops from Ben's farm; associated with the Low Elves."},
    {"name": "Bonnie", "type": "person", "aliases": [], "description": "The bartender at the Buzzin Bee."},
    {"name": "Ben", "type": "person", "aliases": [], "description": "A farmer who accuses Cindel of stealing his crops."},
    {"name": "Buzzin Bee", "type": "place", "aliases": [], "description": "A tavern where the group drinks; Bonnie tends bar."},
    {"name": "Low Elves", "type": "faction", "aliases": [], "description": "A group including Preet and Grak, allied with Cindel."}
  ],
  "relationships": [
    {"source": "Bonnie", "target": "Buzzin Bee", "verb": "works_at", "confidence": 1.0, "evidence": "Bonnie, the bartender"},
    {"source": "Cindel", "target": "Low Elves", "verb": "member_of", "confidence": 0.8, "evidence": "Cindel is with Preet and Grak... from the Low Elves"},
    {"source": "Cindel", "target": "Ben", "verb": "enemy_of", "confidence": 0.7, "evidence": "how could you, Cindel? Why are you stealing from me?"}
  ]
}\
"""

OUTPUT_SCHEMA = """\
{
  "entities": [
    {
      "name": "string",
      "type": "person | place | faction | item | deity",
      "aliases": ["string"],
      "description": "string"
    }
  ],
  "relationships": [
    {
      "source": "string (must match an entity name above)",
      "target": "string (must match an entity name above)",
      "verb": "string",
      "confidence": 0.0,
      "evidence": "string (verbatim, <= 20 words)"
    }
  ]
}\
"""


# ---------------------------------------------------------------------------
# LLM call + cache
# ---------------------------------------------------------------------------

def _cache_path(slug: str) -> Path:
    return Path(EXTRACT_CACHE_DIR) / f"{slug}.json"


def _load_cache(slug: str) -> dict | None:
    p = _cache_path(slug)
    if p.exists():
        return json.loads(p.read_text())
    return None


def _save_cache(slug: str, data: dict):
    p = _cache_path(slug)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2))


def extract_recap(text: str, slug: str) -> dict | None:
    """
    Call the LLM to extract entities and relationships from one recap.
    Returns the parsed JSON dict, or None if the call or parse fails.
    Caches the result so re-runs don't re-bill.
    """
    cached = _load_cache(slug)
    if cached is not None:
        return cached

    openai_client = get_openai()
    try:
        response = openai_client.chat.completions.create(
            model=EXTRACT_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                # One-shot example
                {"role": "user", "content": EXAMPLE_INPUT},
                {"role": "assistant", "content": EXAMPLE_OUTPUT},
                # The actual recap
                {"role": "user", "content": (
                    f"Extract the knowledge graph from this recap.\n\n"
                    f"OUTPUT SCHEMA:\n{OUTPUT_SCHEMA}\n\n"
                    f"RECAP:\n{text}"
                )},
            ],
        )
    except Exception as e:
        print(f"  ERROR calling OpenAI for {slug}: {e}")
        return None

    raw = response.choices[0].message.content
    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        print(f"  ERROR: model returned non-JSON for {slug}. Raw output:")
        print(raw[:500])
        return None

    _save_cache(slug, result)
    return result


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run():
    """Extract entities and relationships from all recaps and write to the graph store."""
    posts_dir = Path(RECAPS_DIR) / POSTS_SUBDIR
    md_files = sorted(posts_dir.glob("*.md"))
    if not md_files:
        print(f"No recap files found in {posts_dir}. Run 'python cli.py ingest' first.")
        sys.exit(1)

    store = get_graph_store()
    total_entities = 0
    total_edges = 0
    cached = 0

    for path in md_files:
        recap = parse_recap(path)
        slug = recap["slug"]
        is_cached = _cache_path(slug).exists()

        extraction = extract_recap(recap["body"], slug)
        if extraction is None:
            print(f"  SKIP {slug} (extraction failed)")
            continue

        counts = process_extraction(store, extraction, source_recap=slug)
        total_entities += counts["entities_added"]
        total_edges += counts["edges_added"]
        if is_cached:
            cached += 1
            print(f"  {slug}: (cached) +{counts['entities_added']} entities, +{counts['edges_added']} edges")
        else:
            print(f"  {slug}: +{counts['entities_added']} entities, +{counts['edges_added']} edges")

    print(f"\nExtraction complete.")
    print(f"  {len(md_files) - cached} recaps sent to LLM, {cached} loaded from cache.")
    print(f"  New this run: {total_entities} entities, {total_edges} edges.")
    print(f"  Run 'python cli.py graph-stats' for totals.")
