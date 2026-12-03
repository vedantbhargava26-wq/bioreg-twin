# BioReg Twin — Glass-Box Biocontrol Regulatory Co-pilot

Decision-support prototype for microbial crop protection regulatory affairs across **EU (Commission Reg. 2022/1438–1441)**, **UK (HSE GB)**, and **US (EPA 40 CFR Part 158 Subpart V)**, grounded in **755 indexed legal clauses** and **120 EFSA QPS (Nov 2026)** records.

## Core Capabilities

1. **Cross-Border Dossier Matrix & Excel Exporter:** Deterministically maps study reuse, waiver leverage, and EU Sec 2.8 metabolite-of-concern triggers across EU, UK, and US.

2. **Citation-Locked Waiver Co-pilot:** Hybrid BM25 + 768-d Gemini vector search with programmatic `clause_id` hallucination auditing and deterministic fallback.

3. **Omnibus-2026 & Misclassification Radar:** Compares EU COM(2025) 1030 vs. IBMA (May 2026) biocontrol definitions and flags biostimulant claim traps.

4. **Live Readiness Audit & QA Suite:** 6 dynamic strain readiness gates plus a 15-scenario automated verification benchmark.

## Run Locally (Python)

    python -m venv .venv

    .venv\Scripts\activate

    pip install -r requirements.txt

    streamlit run [app.py](http://app.py)

## Run with Docker

    docker build -t bioreg-twin:latest .

    docker run -p 8501:8501 --env-file .env bioreg-twin:latest

## Deploy to Kubernetes (Docker Desktop / Minikube / Cloud K8s)

    kubectl create secret generic bioreg-twin-secrets --from-literal=GEMINI_API_KEY="YOUR_KEY"

    kubectl apply -f k8s/deployment.yaml

    kubectl apply -f k8s/service.yaml

    kubectl get pods,svc