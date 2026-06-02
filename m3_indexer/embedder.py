"""
m3_indexer/embedder.py

Embedder and vector store for M3 RAG Indexer.

Design decisions (RESEARCH_CONTEXT.md):
  - Vector DB: ChromaDB (local, zero config)
  - Embedding model: text-embedding-3-small (OpenAI, 1536-dim)
  - Similarity metric: cosine similarity
  - Min threshold: 0.30 (configurable)
  - Batch embedding for efficiency

This module handles:
  1. ChromaDB collection creation / retrieval
  2. Batch embedding via OpenAI API
  3. Upsert chunks into ChromaDB with metadata
  4. Cosine similarity search (Lane B — query-similarity retrieval)
  5. Direct fetch by chunk_id (Lane A — graph-seeded retrieval)
  6. chunk_id_map generation for KG Builder write-back

API key is read from OPENAI_API_KEY environment variable.
If no API key is set, embedding falls back to a deterministic
hash-based stub (for offline testing without API calls).
"""

from __future__ import annotations

import hashlib
import os
from typing import Optional

import chromadb
from chromadb.config import Settings

from m3_indexer.chunker import Chunk

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

COLLECTION_NAME  = "project_aware_chunks"
EMBEDDING_MODEL  = "text-embedding-3-small"
EMBEDDING_DIM    = 1536
DEFAULT_TOP_K    = 10
MIN_SIMILARITY   = 0.30


# ---------------------------------------------------------------------------
# Stub embedder (offline / no API key)
# ---------------------------------------------------------------------------

def _stub_embedding(text: str) -> list[float]:
    """
    Deterministic hash-based embedding for offline testing.
    NOT suitable for real semantic search — only for unit tests.
    """
    h = hashlib.sha256(text.encode()).digest()
    # Expand 32-byte hash to 1536 floats in [-1, 1]
    floats = []
    for i in range(0, EMBEDDING_DIM):
        byte_val = h[i % 32]
        floats.append((byte_val / 127.5) - 1.0)
    # Normalize to unit vector
    magnitude = sum(f * f for f in floats) ** 0.5
    if magnitude > 0:
        floats = [f / magnitude for f in floats]
    return floats


def _openai_embed_batch(texts: list[str]) -> list[list[float]]:
    """
    Embed a batch of texts using OpenAI text-embedding-3-small.
    Falls back to stub if OPENAI_API_KEY not set.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        return [_stub_embedding(t) for t in texts]

    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=texts,
    )
    return [item.embedding for item in response.data]


# ---------------------------------------------------------------------------
# VectorStore
# ---------------------------------------------------------------------------

class VectorStore:
    """
    ChromaDB-backed vector store for RAG retrieval.

    Manages a single collection per project.
    Each document in the collection = one Chunk.

    Metadata stored per chunk:
      node_id     : FK to KG node
      node_type   : Route / Controller / Model / etc.
      method_name : method name or "file" / "properties"
      source_file : path to PHP source

    This metadata is used during context fusion (M4) to
    associate retrieved chunks back to KG nodes.
    """

    def __init__(self, persist_dir: str, collection_name: str = COLLECTION_NAME) -> None:
        """
        Args:
            persist_dir: Directory where ChromaDB stores its data.
            collection_name: Name of the collection (one per project).
        """
        self._persist_dir = persist_dir
        self._collection_name = collection_name
        self._client = chromadb.PersistentClient(
            path=persist_dir,
        )
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},  # cosine similarity
        )

    # ------------------------------------------------------------------
    # Indexing
    # ------------------------------------------------------------------

    def upsert_chunks(
        self,
        chunks: list[Chunk],
        batch_size: int = 50,
    ) -> dict[str, str]:
        """
        Embed and upsert chunks into ChromaDB.
        Returns chunk_id_map: {node_id: chunk_id} for primary method chunk.

        Processes in batches of batch_size to avoid API rate limits.
        Idempotent: upserting the same chunk_id twice updates, not duplicates.

        For nodes with multiple chunks (Controller methods), chunk_id_map
        stores the FIRST chunk_id (properties or __construct).
        KG Builder uses this as the bridge attribute on the node.
        """
        if not chunks:
            return {}

        # FIX R4B: Store ALL chunk_ids per node, not just the first one
        # chunk_id_map: dict[str, list[str]] = {node_id: [chunk_id1, chunk_id2, ...]}
        chunk_id_map: dict[str, list[str]] = {}

        for batch_start in range(0, len(chunks), batch_size):
            batch = chunks[batch_start: batch_start + batch_size]

            texts = [c.content for c in batch]
            embeddings = _openai_embed_batch(texts)

            ids        = [c.chunk_id for c in batch]
            metadatas  = [
                {
                    "node_id":     c.node_id,
                    "node_type":   c.node_type,
                    "method_name": c.method_name,
                    "source_file": c.source_file,
                    "start_line":  str(c.start_line),
                    "end_line":    str(c.end_line),
                }
                for c in batch
            ]
            documents  = texts

            self._collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )

            # Record ALL chunk_ids per node_id (was: only first chunk_id)
            for chunk in batch:
                if chunk.node_id not in chunk_id_map:
                    chunk_id_map[chunk.node_id] = []
                chunk_id_map[chunk.node_id].append(chunk.chunk_id)

        return chunk_id_map

    # ------------------------------------------------------------------
    # Retrieval — Lane B (query-similarity)
    # ------------------------------------------------------------------

    def query_similar(
        self,
        query_text: str,
        top_k: int = DEFAULT_TOP_K,
        min_similarity: float = MIN_SIMILARITY,
    ) -> list[dict]:
        """
        Lane B: cosine similarity search.
        Returns top_k chunks above min_similarity threshold.

        Each result dict contains:
          chunk_id    : str
          node_id     : str
          node_type   : str
          method_name : str
          source_file : str
          content     : str
          similarity  : float  (1 - cosine_distance)
        """
        if self._collection.count() == 0:
            return []

        query_embedding = _openai_embed_batch([query_text])[0]

        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, self._collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        output = []
        ids        = results["ids"][0]
        documents  = results["documents"][0]
        metadatas  = results["metadatas"][0]
        distances  = results["distances"][0]

        for cid, doc, meta, dist in zip(ids, documents, metadatas, distances):
            similarity = 1.0 - dist  # ChromaDB cosine distance → similarity
            if similarity < min_similarity:
                continue
            output.append({
                "chunk_id":    cid,
                "node_id":     meta.get("node_id", ""),
                "node_type":   meta.get("node_type", ""),
                "method_name": meta.get("method_name", ""),
                "source_file": meta.get("source_file", ""),
                "content":     doc,
                "similarity":  round(similarity, 4),
            })

        return output

    # ------------------------------------------------------------------
    # Retrieval — Lane A (graph-seeded by chunk_id)
    # ------------------------------------------------------------------

    def fetch_by_chunk_ids(self, chunk_ids: list[str]) -> list[dict]:
        """
        Lane A: direct fetch by chunk_id (from BFS traversal results).
        Returns chunk dicts without similarity score (structural retrieval).
        """
        if not chunk_ids or self._collection.count() == 0:
            return []

        # Filter to only IDs that exist in collection
        existing = set(self._collection.get(ids=chunk_ids, include=[])["ids"])
        valid_ids = [cid for cid in chunk_ids if cid in existing]

        if not valid_ids:
            return []

        results = self._collection.get(
            ids=valid_ids,
            include=["documents", "metadatas"],
        )

        output = []
        for cid, doc, meta in zip(
            results["ids"], results["documents"], results["metadatas"]
        ):
            output.append({
                "chunk_id":    cid,
                "node_id":     meta.get("node_id", ""),
                "node_type":   meta.get("node_type", ""),
                "method_name": meta.get("method_name", ""),
                "source_file": meta.get("source_file", ""),
                "content":     doc,
                "similarity":  None,   # structural lane — no similarity score
            })

        return output

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def count(self) -> int:
        return self._collection.count()

    def get_all_chunk_ids(self) -> list[str]:
        if self._collection.count() == 0:
            return []
        return self._collection.get(include=[])["ids"]

    def reset(self) -> None:
        """Delete and recreate the collection (for testing)."""
        self._client.delete_collection(self._collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )