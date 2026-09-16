#!/usr/bin/env python3
"""Debug what's in the KG for invoiceninja"""
import os
import pickle
import sys

# Load KG
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_tesis = os.path.dirname(current_dir)
db_dir = os.path.join(parent_tesis, "invoiceninja", ".paassist")

with open(os.path.join(db_dir, "kg.pkl"), "rb") as f:
    saved = pickle.load(f)
kg = saved["kg"]

print(f"KG has {len(kg._graph.nodes)} nodes")
print()

# Check migration nodes
migration_nodes = [n for n in kg._graph.nodes() if "migration" in n.lower() or "2024" in n]
print(f"Migration-like nodes ({len(migration_nodes)}):")
for n in migration_nodes[:10]:
    print(f"  {n}")
    # Show edges
    in_edges = list(kg._graph.in_edges(n))
    out_edges = list(kg._graph.out_edges(n))
    print(f"    In: {len(in_edges)}, Out: {len(out_edges)}")
    if out_edges:
        for src, dst in out_edges[:3]:
            print(f"      -> {dst}")

print()
print(f"Sample nodes (first 20):")
for i, n in enumerate(kg._graph.nodes()):
    if i >= 20:
        break
    print(f"  {n}")
