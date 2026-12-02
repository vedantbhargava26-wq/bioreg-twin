"""
Stage 3B: Hybrid Regulatory Retriever (BM25 + Gemini Dense Cosine + RRF) & EFSA QPS Lookup.
Test from project root: python -m src.retriever
"""
from __future__ import annotations

import re
from typing import Any

import duckdb
import numpy as np
from google import genai
from google.genai import types
from rank_bm25 import BM25Okapi

from src.config import DB_PATH, EMBEDDINGS_PATH, EMBED_DIM, get_embed_model, get_gemini_api_key


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())


class RegulatoryRetriever:
    """In-memory hybrid search engine backed by DuckDB and normalized NumPy vectors."""

    def __init__(self) -> None:
        con = duckdb.connect(str(DB_PATH), read_only=True)
        rows = con.execute("""
            SELECT clause_id, doc_id, jurisdiction, source_title, source_url,
                   section_ref, domain, page_or_loc, text
            FROM regulatory_clauses
            ORDER BY clause_id
        """).fetchall()
        self.qps_rows = con.execute("""
            SELECT micro_group, micro_subgroup, family, genus, species,
                   scientific_name, synonyms, qualification_1, qualification_2,
                   qualification_3, qps_status, has_qualifications
            FROM efsa_qps
        """).fetchall()
        con.close()

        self.clauses: list[dict[str, Any]] = [
            {
                "clause_id": r[0], "doc_id": r[1], "jurisdiction": r[2],
                "source_title": r[3], "source_url": r[4], "section_ref": r[5],
                "domain": r[6], "page_or_loc": r[7], "text": r[8],
            }
            for r in rows
        ]
        self.clause_by_id = {c["clause_id"]: c for c in self.clauses}

        npz = np.load(EMBEDDINGS_PATH, allow_pickle=True)
        vec_map = {str(cid): vec for cid, vec in zip(npz["clause_ids"], npz["vectors"])}
        self.vectors = np.vstack([vec_map[c["clause_id"]] for c in self.clauses]).astype(np.float32)

        corpus_tokens = [
            _tokenize(f"{c['jurisdiction']} {c['section_ref']} {c['domain']} {c['text']}")
            for c in self.clauses
        ]
        self.bm25 = BM25Okapi(corpus_tokens)

        api_key = get_gemini_api_key()
        self.client = genai.Client(api_key=api_key) if api_key else None
        self.embed_model = get_embed_model()

    def _embed_query(self, query: str) -> np.ndarray | None:
        if not self.client:
            return None
        try:
            resp = self.client.models.embed_content(
                model=self.embed_model,
                contents=[query],
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_QUERY",
                    output_dimensionality=EMBED_DIM,
                ),
            )
            vec = np.array(resp.embeddings[0].values, dtype=np.float32)
            return vec / max(float(np.linalg.norm(vec)), 1e-12)
        except Exception:
            return None

    def _rank_indices(
        self, query: str, candidate_idx: list[int], q_vec: np.ndarray | None
    ) -> tuple[list[tuple[int, float, float, float]], str]:
        if not candidate_idx:
            return [], "empty"
        bm25_all = self.bm25.get_scores(_tokenize(query))
        bm25_sub = np.array([bm25_all[i] for i in candidate_idx], dtype=np.float32)
        bm25_order = np.argsort(-bm25_sub)

        rrf = np.zeros(len(candidate_idx), dtype=np.float32)
        for rank, pos in enumerate(bm25_order[:60], start=1):
            rrf[pos] += 1.0 / (60 + rank)

        if q_vec is not None:
            dense_sub = self.vectors[candidate_idx] @ q_vec
            dense_order = np.argsort(-dense_sub)
            for rank, pos in enumerate(dense_order[:60], start=1):
                rrf[pos] += 1.0 / (60 + rank)
            mode = "hybrid_rrf"
        else:
            dense_sub = np.zeros(len(candidate_idx), dtype=np.float32)
            mode = "bm25_fallback"

        final_order = np.argsort(-rrf)
        ranked = [
            (candidate_idx[p], float(rrf[p]), float(dense_sub[p]), float(bm25_sub[p]))
            for p in final_order
        ]
        return ranked, mode

    def search(
        self,
        query: str,
        top_k: int = 6,
        jurisdictions: list[str] | None = None,
        domains: list[str] | None = None,
        balanced_by_jurisdiction: bool = False,
    ) -> list[dict[str, Any]]:
        q_vec = self._embed_query(query)
        jur_set = set(jurisdictions) if jurisdictions else None
        dom_set = set(domains) if domains else None

        def matches(c: dict[str, Any], jur_override: str | None = None) -> bool:
            if jur_override and c["jurisdiction"] != jur_override:
                return False
            if jur_set and c["jurisdiction"] not in jur_set:
                return False
            if dom_set and c["domain"] not in dom_set:
                return False
            return True

        picked: list[tuple[int, float, float, float, str]] = []
        if balanced_by_jurisdiction and jurisdictions and len(jurisdictions) > 1:
            per_jur = max(1, top_k // len(jurisdictions))
            seen = set()
            for jur in jurisdictions:
                idxs = [i for i, c in enumerate(self.clauses) if matches(c, jur_override=jur)]
                ranked, mode = self._rank_indices(query, idxs, q_vec)
                for item in ranked[:per_jur]:
                    if item[0] not in seen:
                        seen.add(item[0])
                        picked.append((*item, mode))
            # Fill any remaining slots from the combined pool
            if len(picked) < top_k:
                all_idxs = [i for i, c in enumerate(self.clauses) if matches(c) and i not in seen]
                ranked, mode = self._rank_indices(query, all_idxs, q_vec)
                for item in ranked[: top_k - len(picked)]:
                    picked.append((*item, mode))
        else:
            idxs = [i for i, c in enumerate(self.clauses) if matches(c)]
            ranked, mode = self._rank_indices(query, idxs, q_vec)
            picked = [(*item, mode) for item in ranked[:top_k]]

        results = []
        for idx, rrf_s, cos_s, bm25_s, mode in picked:
            rec = dict(self.clauses[idx])
            rec.update({
                "rrf_score": round(rrf_s, 4),
                "cosine_score": round(cos_s, 3),
                "bm25_score": round(bm25_s, 2),
                "search_mode": mode,
            })
            results.append(rec)
        return results

    def lookup_qps(self, organism_name: str) -> dict[str, Any]:
        clean = re.sub(r"\s+", " ", organism_name.strip().lower())
        if not clean:
            return {"found": False, "match_level": "none", "records": [], "summary": "No organism entered."}
        tokens = clean.split()
        genus_q = tokens[0]
        species_q = f"{tokens[0]} {tokens[1]}" if len(tokens) >= 2 else clean

        exact_hits, genus_hits = [], []
        for r in self.qps_rows:
            sci = (r[5] or "").lower()
            syn = (r[6] or "").lower()
            gen = (r[3] or "").lower()
            quals = [q for q in (r[7], r[8], r[9]) if q]
            entry = {
                "scientific_name": r[5],
                "micro_group": r[0],
                "family": r[2],
                "synonyms": r[6],
                "qps_status": r[10],
                "qualifications": quals,
            }
            if species_q == sci or species_q in syn or (len(tokens) >= 2 and sci.startswith(species_q)):
                exact_hits.append(entry)
            elif genus_q == gen:
                genus_hits.append(entry)

        if exact_hits:
            q_note = "; ".join(exact_hits[0]["qualifications"]) or "No extra qualifications listed."
            return {
                "found": True,
                "match_level": "species",
                "records": exact_hits,
                "summary": f"QPS Recommended (EFSA 2026) — exact taxonomic match. Qualifications: {q_note}",
            }
        if genus_hits:
            return {
                "found": False,
                "match_level": "genus_only",
                "records": genus_hits[:5],
                "summary": (
                    f"Exact species '{organism_name}' is NOT on the 2026 EFSA QPS list "
                    f"(though {len(genus_hits)} related species in genus '{genus_q.title()}' hold QPS). "
                    "Do NOT claim automatic QPS waiver without strain-level safety evidence."
                ),
            }
        return {
            "found": False,
            "match_level": "none",
            "records": [],
            "summary": (
                f"'{organism_name}' is NOT on the 2026 EFSA QPS list (e.g., filamentous fungi such as "
                "Trichoderma/Beauveria are excluded from QPS). Full strain-level metabolite, AMR, and pathogenicity justification is required."
            ),
        }

    def get_corpus_stats(self) -> dict[str, Any]:
        by_jur: dict[str, int] = {}
        by_dom: dict[str, int] = {}
        for c in self.clauses:
            by_jur[c["jurisdiction"]] = by_jur.get(c["jurisdiction"], 0) + 1
            by_dom[c["domain"]] = by_dom.get(c["domain"], 0) + 1
        return {
            "total_clauses": len(self.clauses),
            "total_qps_taxa": len(self.qps_rows),
            "by_jurisdiction": by_jur,
            "by_domain": by_dom,
        }


if __name__ == "__main__":
    r = RegulatoryRetriever()
    print("=== Corpus Stats ===")
    print(r.get_corpus_stats())

    print("\n=== EFSA QPS 2026 Lookups ===")
    for org in ["Bacillus amyloliquefaciens", "Trichoderma afroharzianum T-22"]:
        res = r.lookup_qps(org)
        print(f"- {org}: found={res['found']} ({res['match_level']})\n  {res['summary']}")

    print("\n=== Balanced Cross-Border Search (EU + UK + US) ===")
    hits = r.search(
        "microorganism environmental fate soil persistence background level waiver",
        top_k=6,
        jurisdictions=["EU", "UK", "US"],
        balanced_by_jurisdiction=True,
    )
    for h in hits:
        print(f"  [{h['jurisdiction']}] {h['clause_id']} | {h['section_ref'][:55]} | mode={h['search_mode']} cos={h['cosine_score']}")