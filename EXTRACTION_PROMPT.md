# Extraction prompt — Olam Codex (Phase 2)

This is the prompt that turns a narrative recap into graph data. Put the system prompt in
`extract.py`, send one cleaned recap per call as the user message, and parse the JSON back.

## Why this prompt is shaped the way it is

Narrative prose is the hard case for extraction: the model wants to be helpful and will
*invent* plausible relationships if you let it. The three defenses baked in below are
(1) demand evidence — every edge must cite a sentence from the text, (2) constrain the
relationship vocabulary so the graph stays queryable, and (3) force strict JSON so parsing
never depends on the model's prose. Review the first few outputs by hand; tune the verb list
and the rules to match what you see.

---

## System prompt

```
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
   no code fences.

OUTPUT SCHEMA:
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
}
```

## Worked example (give the model this as a one-shot, optional but recommended)

INPUT (excerpt):
> The group decides to swing by Scibbles & Nibs... Finally, they make it to the Buzzin Bee,
> where Cindel exclaims "took ya long enough!" while chatting with Bonnie, the bartender...
> Ben yells out "how could you, Cindel? Why are you stealing from me?"... Cindel is with
> Preet and Grak, along with two others from the Low Elves.

EXPECTED OUTPUT:
```json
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
}
```

## Integration notes for extract.py

- Send the system prompt once per call; the recap (cleaned, comments stripped) is the user
  message. Pass `response_format={"type": "json_object"}` so the API enforces JSON.
- Parse defensively: wrap `json.loads` in try/except and log the raw output on failure so
  you can see what the model actually returned.
- Merge into SQLite by normalized name: if an entity already exists, keep the longer
  description and union the aliases; never create a duplicate node for the same name.
- Carry `source_recap` (the chapter filename) onto every edge you write, and stamp
  `created_by="ai"`. That lets the UI show provenance and lets you re-extract one chapter
  without nuking human edits.
- Cost control: this is one call per recap (~84 calls). Cheap. But cache results to disk
  keyed by recap so re-runs during development don't re-bill you.
```
