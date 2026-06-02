#!/usr/bin/env python3
"""
Debug script to check raw Ollama response for SC-01 scenario.
Capture what Ollama actually returns and why parsing might fail.
"""

import json
import pickle
import sys
from pathlib import Path

# Load scenario
sc_file = Path("evaluation/scenarios/SC-01.json")
with open(sc_file) as f:
    scenario = json.load(f)

query = scenario["query"]
source_node_id = scenario["source_node_id"]
print(f"Query: {query}")
print(f"Source: {source_node_id}")
print()

# Load KG and vector store
import os
# Navigate from workspace to invoiceninja
# e:\Ichsan\tesis\project-aware-asisstant -> e:\Ichsan\tesis\invoiceninja\.paassist
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_tesis = os.path.dirname(current_dir)  # e:\Ichsan\tesis
db_dir = os.path.join(parent_tesis, "invoiceninja", ".paassist")
print(f"Database directory: {db_dir}")
if not os.path.exists(db_dir):
    print(f"❌ Database directory not found!")
    sys.exit(1)

with open(os.path.join(db_dir, "kg.pkl"), "rb") as f:
    saved = pickle.load(f)
kg = saved["kg"]
chunk_id_map = saved["chunk_id_map"]

from m3_indexer.embedder import VectorStore
from m4_retriever.fusion import ContextRetriever, RetrieverConfig

vs = VectorStore(persist_dir=f"{db_dir}/chroma")
retriever_cfg = RetrieverConfig.hybrid()
retriever = ContextRetriever(kg, vs, chunk_id_map, retriever_cfg)

# Retrieve context
ctx = retriever.retrieve(query=query, source_node_id=source_node_id)
print(f"Context retrieved:")
print(f"  Lane A (structural): {len(ctx.lane_a_chunks)} chunks")
print(f"  Lane B (semantic): {len(ctx.lane_b_chunks)} chunks")
print(f"  Valid node IDs: {len(ctx.valid_node_ids())} nodes")
print()

# Send to Ollama and capture raw response
from m5_reasoning.provider import OllamaProvider
from m5_reasoning.prompt import SYSTEM_PROMPT, build_user_message

provider = OllamaProvider(model="llama3.2", base_url="http://localhost:11434")

if not provider.is_available():
    print("❌ Ollama not available!")
    sys.exit(1)

user_msg = build_user_message(query, source_node_id, ctx)
print(f"Prompt length: {len(SYSTEM_PROMPT)} + {len(user_msg)} chars")
print()

response_text, log = provider.complete(
    system_prompt=SYSTEM_PROMPT,
    user_message=user_msg,
    temperature=0.0,
)

print("=" * 70)
print("RAW RESPONSE FROM OLLAMA:")
print("=" * 70)
print(response_text)
print()
print("=" * 70)
print("PARSING ATTEMPT:")
print("=" * 70)

# Try to parse JSON
from m5_reasoning.reasoning import _extract_json

parsed = _extract_json(response_text)
if parsed is None:
    print("❌ JSON parsing FAILED")
    print()
    print("First 500 chars of response:")
    print(response_text[:500])
else:
    print("✅ JSON parsing SUCCESS")
    print()
    print(f"direct:   {len(parsed.get('direct', []))} items")
    print(f"indirect: {len(parsed.get('indirect', []))} items")
    print(f"potential: {len(parsed.get('potential', []))} items")
    print()
    if parsed.get("direct"):
        print("Sample direct items:")
        for item in parsed.get("direct", [])[:2]:
            print(f"  - {item.get('node_id', 'N/A')}")
