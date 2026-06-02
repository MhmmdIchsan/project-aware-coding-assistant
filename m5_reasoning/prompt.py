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

SYSTEM_PROMPT = """You are an expert Laravel code analyst performing change impact analysis.

## YOUR TASK
Given a code change scenario and relevant context extracted from the codebase,
identify which components are impacted by the change.

## STRICT RULES — READ CAREFULLY
1. ONLY refer to components that appear in the CONTEXT BELOW.
   Do NOT invent, assume, or hallucinate component names or relationships.
2. Every node_id you mention MUST appear verbatim in the context.
3. Every dependency_chain MUST start with the changed component and end with the impacted component.
4. Use ONLY the node_ids exactly as they appear in the context (case-sensitive, including backslashes).

## OUTPUT FORMAT
Respond with ONLY valid JSON matching this schema — no markdown, no explanation outside JSON:

""" + OUTPUT_SCHEMA + """

## IMPACT CATEGORIES
- direct   (hop 1): Components that DIRECTLY use or depend on the changed component.
- indirect (hop 2): Components that depend on direct-impact components.
- potential(hop 3): Components that may be affected — flag as "needs verification".

## CONFIDENCE LEVELS
- HIGH   : Dependency confirmed via static analysis (structural lane)
- MEDIUM : Dependency inferred via semantic similarity
- LOW    : Speculative — mention only if clearly relevant"""


# ---------------------------------------------------------------------------
# User message builder
# ---------------------------------------------------------------------------

def build_user_message(
    query: str,
    source_node_id: str,
    context: MergedContext,
) -> str:
    """
    Build the user message with:
      - Change scenario description
      - Valid node IDs (for L3 validation reference)
      - Traversal summary (hop categories)
      - Retrieved context chunks
    """
    # Traversal summary
    t = context.traversal
    direct_ids   = "\n".join(f"  - {nid}" for nid in t.direct)   or "  (none)"
    indirect_ids = "\n".join(f"  - {nid}" for nid in t.indirect) or "  (none)"
    potential_ids= "\n".join(f"  - {nid}" for nid in t.potential)or "  (none)"

    # Valid node IDs hint: only node_ids from context chunks + dependency chains
    # (not the entire KG) to avoid bloating the prompt for large projects like invoiceninja
    context_node_ids = context.valid_node_ids()
    kg_node_ids = set(t.direct) | set(t.indirect) | set(t.potential)
    valid_ids = sorted(context_node_ids | kg_node_ids)
    valid_ids_str = "\n".join(f"  - {nid}" for nid in valid_ids)

    # Context chunks
    prompt_context = context.to_prompt_context()

    return f"""## CHANGE SCENARIO
{query}

## CHANGED COMPONENT
{source_node_id}

## STRUCTURAL DEPENDENCY ANALYSIS (from Knowledge Graph BFS)
Direct dependents (hop 1 — pasti terdampak):
{direct_ids}

Indirect dependents (hop 2 — sangat mungkin terdampak):
{indirect_ids}

Potential dependents (hop 3 — perlu dikonfirmasi):
{potential_ids}

## VALID NODE IDs (you may ONLY use these in your response)
{valid_ids_str}

## RETRIEVED CODE CONTEXT
{prompt_context}

## INSTRUCTION
Analyze the change scenario above.
For each impacted component, provide node_id, reason, dependency_chain, confidence, and source.
Only include components from the VALID NODE IDs list above.
Respond with valid JSON only."""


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