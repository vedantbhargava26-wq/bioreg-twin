"""
Stage 6A: Automated 15-Scenario Regulatory Verification Benchmark.
Proves deterministic reliability across EFSA QPS, Hybrid Retrieval, Dossier Matrix, and Misclassification Radar.
Test from project root: python -m src.verifier
"""
from __future__ import annotations

from io import BytesIO
from typing import Any

import pandas as pd
from openpyxl import load_workbook

from src.classifier import assess_classification
from src.matrix_engine import build_cross_border_matrix, export_matrix_to_excel
from src.retriever import RegulatoryRetriever


def run_verification_suite(retriever: RegulatoryRetriever) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Run 15 automated regulatory test scenarios and return a pass/fail scorecard."""
    results: list[dict[str, Any]] = []

    def record(test_id: str, category: str, scenario: str, passed: bool, evidence: str) -> None:
        results.append({
            "ID": test_id,
            "Category": category,
            "Scenario": scenario,
            "Result": "PASS" if passed else "FAIL",
            "Observed_Evidence": evidence,
        })

    # --- 1. EFSA QPS 2026 Database Grounding (3 tests) ---
    q1 = retriever.lookup_qps("Bacillus amyloliquefaciens")
    record(
        "T01", "EFSA QPS 2026",
        "Confirm QPS status & AMR/toxin qualifications for Bacillus amyloliquefaciens",
        bool(q1["found"] and q1["match_level"] == "species"),
        f"found={q1['found']}, match={q1['match_level']}",
    )

    q2 = retriever.lookup_qps("Trichoderma afroharzianum T-22")
    record(
        "T02", "EFSA QPS 2026",
        "Reject QPS shortcut for filamentous fungus Trichoderma afroharzianum T-22",
        not q2["found"],
        f"found={q2['found']} (filamentous fungi excluded from QPS)",
    )

    q3 = retriever.lookup_qps("Beauveria bassiana")
    record(
        "T03", "EFSA QPS 2026",
        "Reject QPS shortcut for entomopathogenic fungus Beauveria bassiana",
        not q3["found"],
        f"found={q3['found']} (requires strain-level metabolite check)",
    )

    # --- 2. Hybrid Retrieval Precision (4 tests) ---
    r1 = retriever.search("40 CFR 158.2140 microbial pesticide toxicology Tier I", top_k=3, jurisdictions=["US"])
    ok_r1 = any("158.2140" in h["section_ref"] for h in r1)
    record(
        "T04", "Hybrid Search",
        "Pinpoint US EPA 40 CFR § 158.2140 toxicology table via hybrid RRF",
        ok_r1,
        f"Top hit: {r1[0]['clause_id']} ({r1[0]['section_ref'][:48]})" if r1 else "No hits",
    )

    r2 = retriever.search("microorganism air evaporation volatilisation reasoned case", top_k=3, jurisdictions=["UK"])
    ok_r2 = any(h["doc_id"] == "UK_HSE_FATE" for h in r2)
    record(
        "T05", "Hybrid Search",
        "Retrieve UK HSE Microbial Environmental Fate air/volatilisation clause",
        ok_r2,
        f"Top hit: {r2[0]['clause_id']} ({r2[0]['section_ref'][:48]})" if r2 else "No hits",
    )

    r3 = retriever.search("microorganism soil persistence natural background level", top_k=3, jurisdictions=["EU"])
    ok_r3 = any(h["doc_id"] == "EU_2022_1439" for h in r3)
    record(
        "T06", "Hybrid Search",
        "Retrieve EU Reg. 2022/1439 Part B soil persistence clause",
        ok_r3,
        f"Top hit: {r3[0]['clause_id']} ({r3[0]['section_ref'][:48]})" if r3 else "No hits",
    )

    r4 = retriever.search(
        "microorganism environmental fate soil background waiver",
        top_k=6, jurisdictions=["EU", "UK", "US"], balanced_by_jurisdiction=True,
    )
    jurs_found = sorted({h["jurisdiction"] for h in r4})
    record(
        "T07", "Hybrid Search",
        "Cross-border balanced retrieval returns EU, UK, and US clauses simultaneously",
        jurs_found == ["EU", "UK", "US"],
        f"Jurisdictions returned: {jurs_found}",
    )

    # --- 3. Cross-Border Matrix & Excel Export (4 tests) ---
    df_t22, m_t22 = build_cross_border_matrix(
        "Trichoderma afroharzianum T-22", "Fungus (Filamentous)",
        "Greenhouse / Protected Crop", "Food / Feed Crop (Edible)", False, q2,
    )
    fate_st = df_t22.loc[df_t22["Domain"].str.startswith("6."), "Status"].iloc[0]
    eco_st = df_t22.loc[df_t22["Domain"].str.startswith("7."), "Status"].iloc[0]
    record(
        "T08", "Dossier Matrix",
        "Greenhouse containment flags Env. Fate & Ecotox as Waiver Candidates for T-22",
        len(df_t22) == 8 and fate_st == "Waiver Candidate" and eco_st == "Waiver Candidate",
        f"Domains={len(df_t22)}, Fate={fate_st}, Ecotox={eco_st}",
    )

    df_ba, m_ba = build_cross_border_matrix(
        "Bacillus amyloliquefaciens", "Bacterium",
        "Open Field — Foliar Spray", "Food / Feed Crop (Edible)", False, q1,
    )
    record(
        "T09", "Dossier Matrix",
        "QPS bacterium unlocks higher harmonisation/waiver leverage than non-QPS fungus",
        m_ba["study_leverage_pct"] > m_t22["study_leverage_pct"] and m_ba["waiver_candidate_count"] >= 3,
        f"QPS leverage={m_ba['study_leverage_pct']}% vs non-QPS={m_t22['study_leverage_pct']}%",
    )

    df_nf, _ = build_cross_border_matrix(
        "Beauveria bassiana", "Fungus (Filamentous)",
        "Open Field — Foliar Spray", "Non-Food / Ornamental Crop", False, q3,
    )
    res_st = df_nf.loc[df_nf["Domain"].str.startswith("5."), "Status"].iloc[0]
    record(
        "T10", "Dossier Matrix",
        "Non-food ornamental crop use flags Consumer Residues as Waiver Candidate",
        res_st == "Waiver Candidate",
        f"Residues status={res_st}",
    )

    xlsx_bytes = export_matrix_to_excel(df_t22, m_t22)
    wb = load_workbook(BytesIO(xlsx_bytes))
    record(
        "T11", "Excel Export",
        "Generate valid multi-sheet .xlsx regulatory strategy workbook",
        xlsx_bytes[:2] == b"PK" and wb.sheetnames == ["Executive Summary", "Cross-Border Matrix"],
        f"Size={len(xlsx_bytes):,} bytes, Sheets={wb.sheetnames}",
    )

    # --- 4. Misclassification & Omnibus-2026 Radar (4 tests) ---
    c1 = assess_classification(
        "Viable Microorganism (Living strain — e.g., Trichoderma, Bacillus, Beauveria)",
        "Protects roots against Fusarium wilt", is_gm=False, low_risk_eligible=True, retriever=None,
    )
    record(
        "T12", "Omnibus Radar",
        "Viable low-risk microbe routes cleanly to EU Part B with LOW misclassification risk",
        c1["risk_level"] == "LOW" and "Part B" in c1["eu_pathway"],
        f"Risk={c1['risk_level']}, EU={c1['eu_pathway'][:52]}...",
    )

    c2 = assess_classification(
        "Non-Viable Microorganism / Heat-Killed Biomass",
        "Elicits systemic plant resistance", is_gm=False, low_risk_eligible=True, retriever=None,
    )
    record(
        "T13", "Omnibus Radar",
        "Non-viable microbial biomass flags HIGH Part A chemical trap & IBMA 2026 amendment",
        c2["risk_level"] == "HIGH" and "Part A" in c2["eu_pathway"] and "non-viable" in c2["ibma_2026_view"].lower(),
        f"Risk={c2['risk_level']}, Flags={len(c2['risk_flags'])}",
    )

    c3 = assess_classification(
        "Purified Microbial Metabolite / Single Isolated Compound",
        "Direct antifungal activity", is_gm=False, low_risk_eligible=False, retriever=None,
    )
    record(
        "T14", "Omnibus Radar",
        "Purified microbial metabolite triggers mandatory EU Part A chemical warning",
        c3["risk_level"] == "HIGH" and "PART A" in c3["eu_pathway"].upper(),
        f"Risk={c3['risk_level']}, EU={c3['eu_pathway'][:52]}...",
    )

    c4_bad = assess_classification(
        "Plant Biostimulant (Non-PPP — Nutrient uptake / abiotic stress)",
        "Improves root vigour and controls fungal root rot", is_gm=False, low_risk_eligible=True, retriever=None,
    )
    c4_ok = assess_classification(
        "Plant Biostimulant (Non-PPP — Nutrient uptake / abiotic stress)",
        "Enhances nutrient-use efficiency and abiotic drought tolerance", is_gm=False, low_risk_eligible=True, retriever=None,
    )
    record(
        "T15", "Claim Scanner",
        "Catch illegal pesticidal claim on biostimulant while passing clean abiotic claim",
        c4_bad["risk_level"] == "HIGH" and "controls" in c4_bad["claim_trap_terms"] and c4_ok["risk_level"] == "LOW",
        f"Bad claim traps={c4_bad['claim_trap_terms']} (HIGH); Clean claim=LOW",
    )

    df = pd.DataFrame(results)
    passed_n = int((df["Result"] == "PASS").sum())
    summary = {
        "total_tests": len(df),
        "passed": passed_n,
        "failed": len(df) - passed_n,
        "pass_rate_pct": round((passed_n / len(df)) * 100, 1),
    }
    return df, summary


if __name__ == "__main__":
    r = RegulatoryRetriever()
    df_res, summ = run_verification_suite(r)
    print(f"=== BioReg Twin Verification Benchmark: {summ['passed']}/{summ['total_tests']} PASSED ({summ['pass_rate_pct']}%) ===\n")
    print(df_res[["ID", "Category", "Result", "Observed_Evidence"]].to_string(index=False))