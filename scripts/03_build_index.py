"""
Stage 3A: Build Normalized Gemini Embeddings + Verify Hybrid (BM25 + Vector RRF) Search.
Run from project root: python scripts/03_build_index.py
"""
from pathlib import Path
import os
import re
import time

import duckdb
import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import types
from rank_bm25 import BM25Okapi

DB_PATH = Path("data/processed/bioreg.duckdb")
OUT_PATH = Path("data/processed/embeddings.npz")
EMBED_DIM = 768
BATCH_SIZE = 50


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())


def l2_normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.clip(norms, 1e-12, None)


def embed_batch(client: genai.Client, model: str, texts: list[str], task_type: str) -> np.ndarray:
    for attempt in range(1, 5):
        try:
            resp = client.models.embed_content(
                model=model,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type=task_type,
                    output_dimensionality=EMBED_DIM,
                ),
            )
            arr = np.array([e.values for e in resp.embeddings], dtype=np.float32)
            return l2_normalize(arr)
        except Exception as e:
            if attempt == 4:
                raise
            wait = 10 * attempt
            print(f"[RETRY {attempt}/3] API paused ({e.__class__.__name__}); waiting {wait}s...")
            time.sleep(wait)
    raise RuntimeError("Embedding failed after retries.")


def hybrid_smoke_test(client: genai.Client, model: str, rows: list[tuple], vectors: np.ndarray):
    corpus_tokens = [tokenize(f"{r[1]} {r[2]} {r[3]} {r[4]}") for r in rows]
    bm25 = BM25Okapi(corpus_tokens)

    test_queries = [
        "When can environmental fate or toxicology data be waived using QPS status?",
        "40 CFR 158.2140 microbial pesticide toxicology Tier I",
    ]
    print("\n=== Hybrid Search Smoke Test (BM25 + Dense Cosine + RRF) ===")
    for q in test_queries:
        q_vec = embed_batch(client, model, [q], task_type="RETRIEVAL_QUERY")[0]
        dense_scores = vectors @ q_vec
        bm25_scores = bm25.get_scores(tokenize(q))

        dense_rank = np.argsort(-dense_scores)
        bm25_rank = np.argsort(-bm25_scores)

        rrf = np.zeros(len(rows), dtype=np.float32)
        for rank, idx in enumerate(dense_rank[:50], start=1):
            rrf[idx] += 1.0 / (60 + rank)
        for rank, idx in enumerate(bm25_rank[:50], start=1):
            rrf[idx] += 1.0 / (60 + rank)

        top_idx = np.argsort(-rrf)[:3]
        print(f"\nQuery: {q}")
        for pos, idx in enumerate(top_idx, start=1):
            cid, jur, sec, dom, txt = rows[idx]
            print(f"  {pos}. [{jur}] {cid} | {sec[:70]}")
            print(f"     RRF={rrf[idx]:.4f} | Cos={dense_scores[idx]:.3f} | BM25={bm25_scores[idx]:.1f}")
            print(f"     {txt[:135]}...")


def main():
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    embed_model = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip()
    if not api_key:
        raise SystemExit("[FAIL] GEMINI_API_KEY missing in .env")

    con = duckdb.connect(str(DB_PATH), read_only=True)
    rows = con.execute("""
        SELECT clause_id, jurisdiction, section_ref, domain, text
        FROM regulatory_clauses
        ORDER BY clause_id
    """).fetchall()
    con.close()

    print(f"=== BioReg Twin: Stage 3A Embedding Build ({len(rows)} clauses) ===\n")
    client = genai.Client(api_key=api_key)

    all_vecs = []
    total_batches = (len(rows) + BATCH_SIZE - 1) // BATCH_SIZE
    for i in range(0, len(rows), BATCH_SIZE):
        batch = rows[i : i + BATCH_SIZE]
        texts = [f"[{r[1]}] {r[2]} ({r[3]}): {r[4]}" for r in batch]
        vecs = embed_batch(client, embed_model, texts, task_type="RETRIEVAL_DOCUMENT")
        all_vecs.append(vecs)
        batch_num = i // BATCH_SIZE + 1
        print(f"[EMBED] Batch {batch_num:02d}/{total_batches:02d} ({len(batch)} clauses) OK")
        time.sleep(0.5)

    matrix = np.vstack(all_vecs).astype(np.float32)
    clause_ids = np.array([r[0] for r in rows])
    np.savez_compressed(OUT_PATH, clause_ids=clause_ids, vectors=matrix)

    size_mb = OUT_PATH.stat().st_size / (1024 * 1024)
    print(f"\n[PASS] Saved {matrix.shape} normalized vectors to {OUT_PATH} ({size_mb:.2f} MB)")

    hybrid_smoke_test(client, embed_model, rows, matrix)


if __name__ == "__main__":
    main()