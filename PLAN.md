# BioReg Twin — Project Plan

## 1. Objective
Build a live, cloud-deployed **Biocontrol Regulatory Decision-Support Prototype** focused on **Microbial Plant Protection Products** across three jurisdictions: **EU (EFSA / Reg. 2022/1438–1441)**, **UK (GB HSE CRD)**, and **US (EPA 40 CFR Part 158 Subpart V)**.

Designed as a "Glass-Box" co-pilot (deterministic rules + citation-locked AI) so every regulatory claim is backed by an exact official regulation and verbatim excerpt.

## 2. Core Modules
1. **Cross-Border Dossier Matrix (Deterministic + DuckDB):**
   - Side-by-side comparison of EU, UK (GB), and US study requirements across 8 dossier domains.
   - Highlights *Harmonised ("Study Once")*, *Divergent*, and *Waiver Candidate* items.
   - One-click Excel (`.xlsx`) export.
2. **Citation-Locked Data-Waiver Co-pilot (Hybrid RAG + Structured JSON):**
   - Combines EFSA QPS 2026 organism records with hybrid retrieval (BM25 + embeddings + Reciprocal Rank Fusion) over official EU, UK, and US legal clauses.
   - Drafts structured scientific data-waiver memos with inline clickable legal citations.
   - Strict guardrail: outputs *"No waiver basis found in loaded guidance"* if unsupported.
3. **Misclassification & EU Omnibus-2026 Radar:**
   - Flags whether a biological candidate triggers **Part B (Microbial)** or risks being trapped in **Part A (Chemical)** (e.g., purified metabolites).
   - Compares EU Commission Omnibus X vs. IBMA 2026 biocontrol definition proposals.

## 3. Tech Stack (Cloud-Safe)
- **Language:** Python 3.12
- **Structured Data:** DuckDB + Pandas + OpenPyXL
- **Hybrid Search:** `rank-bm25` + NumPy cosine similarity (`gemini-embedding-001`)
- **LLM:** Google Gemini API (`google-genai` SDK) with strict Pydantic JSON schemas
- **Frontend & Hosting:** Streamlit + Streamlit Community Cloud (live URL)

## 4. Folder Structure
```text
Bioreg-Twin/
├── PLAN.md
├── .env                    # API keys (gitignored)
├── .gitignore
├── requirements.txt
├── data/
│   ├── raw/                # Official PDFs, HTMLs, Excel files (gitignored)
│   └── processed/          # bioreg.duckdb + embeddings.npz
├── scripts/
│   ├── 01_fetch_data.py
│   ├── 02_parse_and_load.py
│   └── 03_build_index.py
├── src/
│   ├── config.py
│   ├── retriever.py
│   ├── matrix_engine.py
│   ├── waiver_copilot.py
│   └── classifier.py
└── app.py
```

## 5. Build Stages (Git Checkpoints)
- [ ] **Stage 1:** Python setup, Git/GitHub init, virtual env, and official data collection
- [ ] **Stage 2:** Clause-aware legal parsing & DuckDB warehouse build
- [ ] **Stage 3:** Hybrid retrieval index (BM25 + Gemini embeddings)
- [ ] **Stage 4:** Cross-border matrix engine + Excel export + Misclassification radar
- [ ] **Stage 5:** Citation-locked Data-Waiver Co-pilot
- [ ] **Stage 6:** Streamlit UI + 15-case automated verification tab + Cloud deployment
- [ ] **Stage 7:** 90-second demo video & outreach to Dr. Ian Baxter