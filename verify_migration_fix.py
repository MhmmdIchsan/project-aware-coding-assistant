#!/usr/bin/env python3
"""Verify migration edges are now fixed"""
import os
import pickle

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_tesis = os.path.dirname(current_dir)
db_dir = os.path.join(parent_tesis, "invoiceninja", ".paassist_new")

with open(os.path.join(db_dir, "kg.pkl"), "rb") as f:
    saved = pickle.load(f)
kg = saved["kg"]

print("=" * 70)
print("MIGRATION EDGES CHECK")
print("=" * 70)

# Check migration nodes
migration_nodes = [n for n in kg._graph.nodes() if "2024" in n]
print(f"Migration nodes found: {len(migration_nodes)}")
print()

# Check create_posts_table migration specifically
target_migration = "2024_01_01_000001_create_posts_table"
if target_migration in kg._graph.nodes():
    in_edges = list(kg._graph.in_edges(target_migration))
    out_edges = list(kg._graph.out_edges(target_migration))
    print(f"Migration: {target_migration}")
    print(f"  In edges:  {len(in_edges)}")
    if in_edges:
        for src, dst in in_edges[:5]:
            print(f"    ← {src}")
    print(f"  Out edges: {len(out_edges)}")
    if out_edges:
        for src, dst in out_edges[:10]:
            print(f"    → {dst}")
else:
    print(f"Migration not found: {target_migration}")

print()
print("=" * 70)
print("Sample other migrations:")
for migration in migration_nodes[:5]:
    in_edges = list(kg._graph.in_edges(migration))
    out_edges = list(kg._graph.out_edges(migration))
    print(f"{migration}: In={len(in_edges)}, Out={len(out_edges)}")
