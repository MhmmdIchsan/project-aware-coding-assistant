"""
m5_reasoning/prompt.py

Prompt construction for M5 Reasoning Engine.

Hallucination mitigation layers (RESEARCH_CONTEXT.md):
  L1 — Closed-world system prompt: LLM hanya boleh merujuk context yang dikirim
  L2 — Structured JSON output schema dengan field dependency_chain wajib diisi

L3 (post-LLM validation) dan L4 (source tagging) ada di reasoning.py.

Output schema (ImpactReport JSON):
{
  "direct":   [ImpactItem],   // hop 1
  "indirect": [ImpactItem],   // hop 2
  "potential":[ImpactItem],   // hop 3
  "reasoning_text": str,
  "summary": str
}

ImpactItem:
{
  "node_id":          str,   // FQCN or PK
  "node_type":        str,   // Route|Controller|Model|...
  "reason":           str,   // why this component is impacted
  "dependency_chain": [str], // path from changed node to this node
  "confidence":       str,   // HIGH|MEDIUM|LOW
  "source":           str    // structural|semantic|both
}
"""

from __future__ import annotations

from m4_retriever.fusion import MergedContext

# ---------------------------------------------------------------------------
# JSON output schema (L2)
# ---------------------------------------------------------------------------

IMPACT_ITEM_SCHEMA = """{
  "node_id": "<FQCN or route PK>",
  "node_type": "<Route|Controller|Model|Migration|Service|View>",
  "reason": "<one sentence explaining why this component is impacted>",
  "dependency_chain": ["<source_node_id>", "...", "<this_node_id>"],
  "confidence": "<HIGH|MEDIUM|LOW>",
  "source": "<structural|semantic|both>"
}"""

OUTPUT_SCHEMA = f"""{{
  "direct":    [ {IMPACT_ITEM_SCHEMA} ],
  "indirect":  [ {IMPACT_ITEM_SCHEMA} ],
  "potential": [ {IMPACT_ITEM_SCHEMA} ],
  "reasoning_text": "<paragraph explaining the overall impact analysis>",
  "summary": "<one sentence summary of total impact>"
}}"""


# ---------------------------------------------------------------------------
# System prompt (L1 closed-world)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = (
    "You are a Laravel code analyst. Analyze code change impact.\n"
    "OUTPUT: respond with ONLY a JSON object, no markdown, no explanation.\n"
    "START your response with { and END with }\n\n"
    "JSON schema:\n" + OUTPUT_SCHEMA + "\n\n"
    "RULES:\n"
    "1. Only use node_ids from the VALID NODE IDs list provided.\n"
    "2. dependency_chain must start with the changed node and end with the impacted node.\n"
    "3. direct = immediately affected, indirect = transitively affected, potential = possibly affected.\n"
    "4. confidence: HIGH=confirmed, MEDIUM=likely, LOW=speculative.\n"
    "5. source: structural=from graph, semantic=from code similarity, both=confirmed by both."
)


# ---------------------------------------------------------------------------
# User message builder
# ---------------------------------------------------------------------------

def build_user_message(
    query: str,
    source_node_id: str,
    context: MergedContext,
) -> str:
    """
    Build user message for LLM.
    Strategy: put ALL BFS traversal nodes explicitly so LLM
    can report them even without detailed chunk context.
    """
    t = context.traversal

    # ALL traversal nodes (no limit) — this is the KEY for high recall
    direct_str = "\n".join(f"  - {n}" for n in t.direct) or "  (none)"
    indirect_str = "\n".join(f"  - {n}" for n in t.indirect) or "  (none)"
    potential_str = "\n".join(f"  - {n}" for n in t.potential) or "  (none)"

    # Valid node IDs = all traversal nodes + source
    all_valid = set(t.direct + t.indirect + t.potential)
    all_valid.add(source_node_id)
    # Also add semantic lane nodes
    all_valid.update(context.valid_node_ids())
    valid_ids_str = "\n".join(f"  - {n}" for n in sorted(all_valid))

    # Minimal code context (just to help with reasons)
    prompt_context = context.to_prompt_context(max_chunk_chars=200)

    return (
        f"CHANGE SCENARIO: {query}\n"
        f"CHANGED COMPONENT: {source_node_id}\n\n"
        f"KNOWLEDGE GRAPH ANALYSIS (static dependency extraction):\n"
        f"Direct impact (hop 1 - definitely affected):\n{direct_str}\n\n"
        f"Indirect impact (hop 2 - likely affected):\n{indirect_str}\n\n"
        f"Potential impact (hop 3 - possibly affected):\n{potential_str}\n\n"
        f"VALID NODE IDs for your response:\n{valid_ids_str}\n\n"
        f"CODE CONTEXT (for reasoning):\n{prompt_context}\n\n"
        f"Task: For EACH node listed above, explain WHY it is impacted.\n"
        f"Include ALL direct and indirect nodes in your response.\n"
        f"Return JSON only. Start with {{."
    )


# ---------------------------------------------------------------------------
# Retry prompt (if first response is invalid JSON)
# ---------------------------------------------------------------------------

RETRY_SYSTEM_ADDENDUM = """
IMPORTANT: Your previous response was not valid JSON.
Respond ONLY with the JSON object — no text before or after, no markdown code blocks.
Start your response with { and end with }.
"""

def build_retry_message(
    original_user_message: str,
    bad_response: str,
) -> str:
    return f"""{original_user_message}

## PREVIOUS RESPONSE (INVALID — retry required)
Your previous response could not be parsed as JSON:
{bad_response[:200]}...

Respond with ONLY valid JSON. Start with {{ and end with }}."""