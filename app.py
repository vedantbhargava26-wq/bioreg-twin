"""
Stage 6B: BioReg Twin — Glass-Box Biocontrol Regulatory Co-pilot (Streamlit App).
Run locally: streamlit run app.py
"""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st

from src.classifier import SUBSTANCE_CATEGORIES, assess_classification
from src.matrix_engine import PRESET_ORGANISMS, build_cross_border_matrix, export_matrix_to_excel
from src.retriever import RegulatoryRetriever
from src.verifier import run_candidate_readiness_audit, run_verification_suite
from src.waiver_copilot import WAIVER_TOPICS, format_memo_markdown, generate_waiver_memo

st.set_page_config(
    page_title="BioReg Twin | Biocontrol Regulatory Co-pilot",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
    .hero-box {
        background: linear-gradient(135deg, #1B5E20 0%, #2E7D32 100%);
        color: white;
        padding: 1.2rem 1.5rem;
        border-radius: 10px;
        margin-bottom: 0.9rem;
    }
    .hero-box h1 { color: white; margin: 0; font-size: 1.8rem; }
    .hero-box p { color: #E8F5E9; margin: 0.35rem 0 0 0; font-size: 0.95rem; }
    .disclaimer-bar {
        background-color: #FFF8E1;
        border-left: 4px solid #F9A825;
        padding: 0.6rem 1rem;
        border-radius: 4px;
        font-size: 0.85rem;
        color: #4E342E;
        margin-bottom: 1rem;
    }
    .risk-high { background: #FFEBEE; border-left: 5px solid #C62828; padding: 0.8rem 1rem; border-radius: 6px; }
    .risk-med  { background: #FFF8E1; border-left: 5px solid #EF6C00; padding: 0.8rem 1rem; border-radius: 6px; }
    .risk-low  { background: #E8F5E9; border-left: 5px solid #2E7D32; padding: 0.8rem 1rem; border-radius: 6px; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource(show_spinner="Loading DuckDB regulatory warehouse & hybrid vector index...")
def load_retriever() -> RegulatoryRetriever:
    return RegulatoryRetriever()


def _safe_filename(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_") or "candidate"


def _italicize_organism(name: str) -> str:
    """Italicize binomial Genus species while keeping strain codes upright (e.g., *Trichoderma afroharzianum* T-22)."""
    parts = name.strip().split()
    if not parts:
        return name
    if len(parts) == 1:
        return f"*{parts[0]}*"
    base = f"*{parts[0]} {parts[1]}*"
    rest = parts[2:]
    if len(rest) >= 2 and rest[0].lower() in ("subsp.", "ssp.", "var."):
        base += f" {rest[0]} *{rest[1]}*"
        rest = rest[2:]
    return f"{base} {' '.join(rest)}".strip()


def _italicize_known_taxa(text: str, organism_name: str) -> str:
    """Ensure scientific names in QPS / summary text render cleanly in italics."""
    out = text
    if organism_name.strip():
        out = out.replace(f"'{organism_name}'", _italicize_organism(organism_name))
        out = out.replace(organism_name, _italicize_organism(organism_name))
    for genus in ("Trichoderma", "Beauveria", "Bacillus", "Saccharomyces", "Pseudomonas"):
        out = re.sub(rf"(?<!\*)\b({genus})\b(?!\*)", r"*\1*", out)
    return out


def _style_matrix_status(val: str) -> str:
    if val == "Harmonised (Study Once)":
        return "background-color: #D4EDDA; color: #155724; font-weight: 600;"
    if val == "Waiver Candidate":
        return "background-color: #D1ECF1; color: #0C5460; font-weight: 600;"
    if val == "Divergent Requirement":
        return "background-color: #FFF3CD; color: #856404; font-weight: 600;"
    if val == "High-Risk Trigger":
        return "background-color: #F8D7DA; color: #721C24; font-weight: 700;"
    return ""


def _style_outcome(val: str) -> str:
    if val == "PASS":
        return "background-color: #D4EDDA; color: #155724; font-weight: 700;"
    if val == "CONDITIONAL":
        return "background-color: #FFF3CD; color: #856404; font-weight: 700;"
    if val == "FAIL":
        return "background-color: #F8D7DA; color: #721C24; font-weight: 700;"
    return ""


retriever = load_retriever()
corpus_stats = retriever.get_corpus_stats()

# --- SIDEBAR: CANDIDATE BIOCONTROL PROFILE ---
with st.sidebar:
    st.markdown("### 🧬 Candidate Biocontrol Profile")
    preset_keys = list(PRESET_ORGANISMS.keys()) + ["Custom Candidate..."]
    display_map = {k: v["display_md"] for k, v in PRESET_ORGANISMS.items()}
    display_map["Custom Candidate..."] = "Custom Candidate *(enter below)*"

    selected_preset = st.radio(
        "Quick-Load Biological Agent",
        options=preset_keys,
        index=0,
        format_func=lambda k: display_map[k],
    )

    if selected_preset != "Custom Candidate...":
        p = PRESET_ORGANISMS[selected_preset]
        default_org = p["organism_name"]
        default_group = p["micro_group"]
        default_use = p["use_pattern"]
        default_crop = p["crop_use"]
        default_met = p["produces_metabolites_of_concern"]
        st.caption(p["notes"])
    else:
        default_org = "Pseudomonas chlororaphis"
        default_group = "Bacterium"
        default_use = "Open Field — Soil / Seed Treatment"
        default_crop = "Food / Feed Crop (Edible)"
        default_met = False

    micro_groups = ["Fungus (Filamentous)", "Bacterium", "Yeast", "Virus (Baculovirus)"]
    use_patterns = [
        "Greenhouse / Protected Crop",
        "Open Field — Foliar Spray",
        "Open Field — Soil / Seed Treatment",
    ]
    crop_uses = ["Food / Feed Crop (Edible)", "Non-Food / Ornamental Crop"]

    organism_name = st.text_input("Organism / Strain Name", value=default_org)
    st.markdown(f"**Active Strain:** {_italicize_organism(organism_name)}")

    micro_group = st.selectbox(
        "Microbial Group",
        micro_groups,
        index=micro_groups.index(default_group) if default_group in micro_groups else 0,
    )
    use_pattern = st.selectbox(
        "Application & Exposure Scenario",
        use_patterns,
        index=use_patterns.index(default_use) if default_use in use_patterns else 0,
    )
    crop_use = st.selectbox(
        "Crop Use Category",
        crop_uses,
        index=crop_uses.index(default_crop) if default_crop in crop_uses else 0,
    )
    metabolites_flag = st.checkbox(
        "Produces known secondary metabolites of concern?",
        value=default_met,
        help=(
            "Under EU Reg. (EU) 2022/1439 Part B Sec 2.8 & 5.2, microbes producing toxins or antimicrobial "
            "metabolites (e.g., beauvericin in Beauveria) lose automatic QPS/MRL waivers and can trigger "
            "chemical-style toxicity and residue studies. Toggle this to watch the matrix & readiness gates recalculate."
        ),
    )
    if metabolites_flag:
        st.caption("🔴 **EU 2022/1439 Sec 2.8 Trigger Active:** Metabolite tox & residue waivers blocked.")

    qps_info = retriever.lookup_qps(organism_name)
    st.divider()
    st.markdown("**EFSA QPS 2026 Database Check**")
    qps_md = _italicize_known_taxa(qps_info["summary"], organism_name)
    if qps_info["found"]:
        st.success(qps_md)
    else:
        st.warning(qps_md)

    st.divider()
    st.markdown("**Loaded Official Corpus**")
    st.caption(
        f"• **{corpus_stats['total_clauses']:,}** indexed legal clauses (EU, UK, US, IBMA)\n"
        f"• **{corpus_stats['total_qps_taxa']:,}** EFSA QPS (Nov 2026) taxonomic units\n"
        f"• Hybrid Engine: DuckDB + BM25 + Gemini 768-d RRF"
    )

# Pre-compute matrix once so Tab 1 and Tab 4 stay 100% synchronized
df_matrix, metrics = build_cross_border_matrix(
    organism_name=organism_name,
    micro_group=micro_group,
    use_pattern=use_pattern,
    crop_use=crop_use,
    produces_metabolites_of_concern=metabolites_flag,
    qps_info=qps_info,
)

# --- HEADER & GLASS-BOX BANNER ---
st.markdown(
    """
    <div class="hero-box">
        <h1>🌿 BioReg Twin — Biocontrol Cross-Border Regulatory Co-pilot</h1>
        <p>Glass-Box Decision Support for Microbial Plant Protection Products across EU (2022/1438–1441), UK (HSE GB), and US (EPA 40 CFR 158 Subpart V)</p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.markdown(
    """
    <div class="disclaimer-bar">
        <strong>Glass-Box Decision-Support Notice:</strong> Built exclusively on public regulatory texts (EUR-Lex, UK HSE CRD, US eCFR, EFSA QPS Nov 2026, EU Omnibus COM(2025) 1030, IBMA May 2026). Every AI waiver claim is programmatically audited against retrieved clause IDs. Final dossier decisions require verification by a qualified Regulatory Affairs scientist.
    </div>
    """,
    unsafe_allow_html=True,
)

tab1, tab2, tab3, tab4 = st.tabs([
    "1. Cross-Border Dossier Matrix",
    "2. Citation-Locked Waiver Co-pilot",
    "3. Omnibus-2026 & Misclassification Radar",
    "4. Readiness Audit & System Verification",
])

# ==============================================================================
# TAB 1: DETERMINISTIC CROSS-BORDER DOSSIER MATRIX
# ==============================================================================
with tab1:
    st.subheader(f"Cross-Border Study Strategy: {_italicize_organism(organism_name)}")

    if metabolites_flag:
        st.error(
            f"**Metabolites-of-Concern Trigger Active (Reg. (EU) 2022/1439 Part B Sec 2.8 & 5.2):** "
            f"{_italicize_organism(organism_name)} is flagged for known secondary metabolites of concern. "
            "Automatic QPS human-health and Annex IV MRL waivers are blocked — see red **High-Risk Trigger** rows below."
        )

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Harmonised (Study Once)", f"{metrics['harmonised_count']} / 8")
    k2.metric("Waiver Candidates", f"{metrics['waiver_candidate_count']} / 8")
    k3.metric("Divergent Domains", f"{metrics['divergent_count']} / 8")
    k4.metric("High-Risk Triggers", f"{metrics['high_risk_count']} / 8")
    k5.metric("Study Reuse Leverage", f"{metrics['study_leverage_pct']}%")

    col_f, col_dl = st.columns([3, 1])
    with col_f:
        all_statuses = ["Harmonised (Study Once)", "Waiver Candidate", "Divergent Requirement", "High-Risk Trigger"]
        status_filter = st.pills(
            "Filter Dossier Domains by Alignment Status (click pills to toggle)",
            options=all_statuses,
            selection_mode="multi",
            default=all_statuses,
        )
    with col_dl:
        st.write("")
        xlsx_data = export_matrix_to_excel(df_matrix, metrics)
        st.download_button(
            label="📥 Export Excel (.xlsx)",
            data=xlsx_data,
            file_name=f"BioRegTwin_Matrix_{_safe_filename(organism_name)}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )

    filtered_df = df_matrix[df_matrix["Status"].isin(status_filter)] if status_filter else df_matrix
    styled_df = filtered_df.style.map(_style_matrix_status, subset=["Status"])
    st.dataframe(styled_df, hide_index=True, width="stretch", height=390)

    st.caption(
        "Tip: Switch presets in the left sidebar (e.g., Greenhouse *Trichoderma afroharzianum* T-22 vs. *Beauveria bassiana* "
        "vs. QPS *Bacillus amyloliquefaciens*) or toggle **Produces known secondary metabolites of concern?** to watch study leverage and high-risk triggers recalculate live."
    )

# ==============================================================================
# TAB 2: CITATION-LOCKED DATA-WAIVER CO-PILOT
# ==============================================================================
with tab2:
    st.subheader(f"Citation-Locked Scientific Data-Waiver Co-pilot: {_italicize_organism(organism_name)}")
    st.write(
        "Drafts a structured EU/UK/US data-waiver justification strictly grounded in retrieved official clauses "
        "and your live EFSA QPS 2026 lookup. Every cited clause ID is programmatically audited; automatic model failover prevents 503 downtime."
    )

    c_left, c_right = st.columns([2, 1])
    with c_left:
        waiver_topic = st.selectbox("Select Target Data Requirement for Waiver", list(WAIVER_TOPICS.keys()))
        extra_notes = st.text_input(
            "Optional Formulation / Exposure Context",
            value="Applied as root-zone drench in permanent glasshouses."
            if "Greenhouse" in use_pattern
            else "Standard agricultural spray application at label rate.",
        )
    with c_right:
        target_jurs = st.pills(
            "Target Jurisdictions",
            options=["EU", "UK", "US"],
            selection_mode="multi",
            default=["EU", "UK", "US"],
        )
        run_waiver = st.button("⚡ Draft Citation-Locked Waiver Memo", type="primary")

    if run_waiver:
        if not target_jurs:
            st.error("Select at least one jurisdiction (EU, UK, or US).")
        else:
            with st.spinner("Retrieving balanced EU/UK/US legal clauses and running citation-audited synthesis..."):
                res = generate_waiver_memo(
                    retriever=retriever,
                    organism_name=organism_name,
                    micro_group=micro_group,
                    use_pattern=use_pattern,
                    crop_use=crop_use,
                    metabolites_flag=metabolites_flag,
                    waiver_topic=waiver_topic,
                    extra_notes=extra_notes,
                    jurisdictions=list(target_jurs),
                )
                st.session_state["waiver_result"] = res
                st.session_state["waiver_org"] = organism_name
                st.session_state["waiver_topic"] = waiver_topic

    if "waiver_result" in st.session_state:
        res = st.session_state["waiver_result"]
        w_org = st.session_state["waiver_org"]
        w_topic = st.session_state["waiver_topic"]
        audit = res["audit"]

        st.divider()
        st.caption(f"Drafted for {_italicize_organism(w_org)} · Synthesis engine: `{res['model_used']}`")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Waiver Feasibility", res["waiver_feasibility"])
        m2.metric("Citation Integrity Audit", f"{audit['citation_integrity_pct']}%")
        m3.metric("Verified Citations", f"{audit['verified_citations']} / {audit['total_citations_generated']}")
        m4.metric("Distinct Legal Clauses Used", audit["unique_verified_sources"])

        if audit["stripped_unverified_ids"]:
            st.warning(f"Hallucination guard stripped unverified IDs: {audit['stripped_unverified_ids']}")

        st.markdown("#### Executive Summary")
        st.info(_italicize_known_taxa(res["executive_summary"], w_org))

        if res["insufficient_evidence_note"] and res["insufficient_evidence_note"].lower() != "none":
            st.warning(f"**Evidence Coverage Note:** {res['insufficient_evidence_note']}")

        st.markdown("#### Jurisdiction-Grounded Waiver Arguments")
        clause_lookup = {c["clause_id"]: c for c in res["retrieved_clauses"]}
        for arg in res["arguments"]:
            badge = f"**[{arg['jurisdiction']}]** {arg['point_title']}"
            with st.container(border=True):
                st.markdown(badge)
                st.write(arg["rationale"])
                if arg["cited_clause_ids"]:
                    st.caption("Verified Sources: " + " | ".join(f"`{cid}`" for cid in arg["cited_clause_ids"]))
                    with st.expander("Inspect Verbatim Legal Excerpts"):
                        for cid in arg["cited_clause_ids"]:
                            c = clause_lookup.get(cid)
                            if c:
                                st.markdown(
                                    f"**`{c['clause_id']}`** — {c['source_title']} "
                                    f"(*{c['section_ref']}*, {c['page_or_loc']}) · [Official Source]({c['source_url']})"
                                )
                                st.caption(c["text"])

        ev_col, gap_col = st.columns(2)
        with ev_col:
            st.markdown("#### Required Supporting Evidence")
            for item in res["required_supporting_evidence"]:
                st.markdown(f"- {item}")
        with gap_col:
            st.markdown("#### Regulatory Risks & Evidence Gaps")
            for item in res["regulatory_risks_or_gaps"]:
                st.markdown(f"- {item}")

        md_text = format_memo_markdown(res, w_org, w_topic)
        st.download_button(
            label="📥 Download Waiver Memo (.md)",
            data=md_text,
            file_name=f"BioRegTwin_Waiver_{_safe_filename(w_org)}.md",
            mime="text/markdown",
        )

    st.divider()
    with st.expander("🔍 Direct Hybrid Legal Clause Explorer (Search all 755 indexed clauses)"):
        q_free = st.text_input(
            "Search EU 2022/1438–1441, UK HSE, US 40 CFR 158 Subpart V, EU Omnibus COM(2025) 1030 & IBMA 2026:",
            value="metabolites of concern Part A chemical",
        )
        j_filter = st.pills(
            "Filter Jurisdictions",
            ["EU", "EU_POLICY", "UK", "US"],
            selection_mode="multi",
            default=["EU", "EU_POLICY", "UK", "US"],
        )
        if st.button("Search Regulatory Corpus"):
            jurs_list = list(j_filter) if j_filter else None
            hits = retriever.search(
                q_free,
                top_k=6,
                jurisdictions=jurs_list,
                balanced_by_jurisdiction=bool(jurs_list and len(jurs_list) > 1),
            )
            for h in hits:
                st.markdown(
                    f"**`{h['clause_id']}`** ({h['jurisdiction']} | {h['section_ref']} | {h['page_or_loc']}) "
                    f"— RRF `{h['rrf_score']}` · Cos `{h['cosine_score']}` · BM25 `{h['bm25_score']}`"
                )
                st.caption(h["text"][:500] + ("..." if len(h["text"]) > 500 else ""))

# ==============================================================================
# TAB 3: MISCLASSIFICATION & EU OMNIBUS-2026 DEFINITION RADAR
# ==============================================================================
with tab3:
    st.subheader("Misclassification & EU Omnibus-2026 Definition Radar")
    st.write(
        "Prevents over-precaution and accidental routing into 8–10 year chemical Part A pathways—comparing "
        "**EU Commission Proposal COM(2025) 1030** against **IBMA's May 2026 Biocontrol Definition Position Paper**."
    )

    r1, r2 = st.columns([2, 1])
    with r1:
        sub_cat = st.selectbox("Biological Substance / Product Nature", SUBSTANCE_CATEGORIES, index=1)
        claim_text = st.text_area(
            "Draft Label / Marketing Claim (scanned for PPP vs. Biostimulant claim traps)",
            value="Improves root vigour and controls fungal root rot in greenhouse tomatoes.",
            height=90,
        )
    with r2:
        is_gm = st.checkbox("Genetically Modified Organism (GMO)?", value=False)
        low_risk = st.checkbox("Meets Low-Risk criteria (no AMR / toxins of concern)?", value=True)
        st.caption(
            "Try selecting **Non-Viable Microorganism** or **Plant Biostimulant** to see live "
            "Part A chemical traps and illegal-claim detection."
        )

    cls_res = assess_classification(
        substance_category=sub_cat,
        claim_text=claim_text,
        is_gm=is_gm,
        low_risk_eligible=low_risk,
        retriever=retriever,
    )

    risk_css = {"HIGH": "risk-high", "MEDIUM": "risk-med", "LOW": "risk-low"}[cls_res["risk_level"]]
    st.markdown(
        f'<div class="{risk_css}"><strong>Misclassification / Over-Precaution Risk: {cls_res["risk_level"]}</strong></div>',
        unsafe_allow_html=True,
    )
    st.write("")

    p1, p2, p3 = st.columns(3)
    with p1:
        with st.container(border=True):
            st.markdown("#### 🇪🇺 EU Pathway")
            st.write(cls_res["eu_pathway"])
    with p2:
        with st.container(border=True):
            st.markdown("#### 🇬🇧 UK (GB HSE) Pathway")
            st.write(cls_res["uk_gb_pathway"])
    with p3:
        with st.container(border=True):
            st.markdown("#### 🇺🇸 US (EPA) Pathway")
            st.write(cls_res["us_epa_pathway"])

    pol1, pol2 = st.columns(2)
    with pol1:
        st.markdown("#### EU Commission Omnibus Proposal — COM(2025) 1030")
        st.info(cls_res["omnibus_2025_view"])
    with pol2:
        st.markdown("#### IBMA Position Paper (May 2026) — Biocontrol Definition")
        st.success(cls_res["ibma_2026_view"])

    if cls_res["claim_trap_terms"]:
        st.error(
            f"**Pesticidal Claim Terms Detected:** `{', '.join(cls_res['claim_trap_terms'])}` — "
            "On a biostimulant label, these words trigger PPP Reg. (EC) 1107/2009 / UK HSE / US FIFRA compliance."
        )

    f_col, m_col = st.columns(2)
    with f_col:
        st.markdown("#### Regulatory Risk Flags")
        if cls_res["risk_flags"]:
            for fl in cls_res["risk_flags"]:
                st.markdown(f"- ⚠️ {fl}")
        else:
            st.markdown("- ✅ No critical misclassification triggers flagged.")
    with m_col:
        st.markdown("#### Recommended Mitigations")
        for mt in cls_res["mitigations"]:
            st.markdown(f"- ✔️ {mt}")

    with st.expander("View Grounded Legal & Policy Clauses (EU / Omnibus / IBMA / UK HSE)"):
        for c in cls_res["supporting_citations"]:
            st.markdown(
                f"**`{c['clause_id']}`** ({c['jurisdiction']} — {c['source_title']}, *{c['section_ref']}*, {c['page_or_loc']}) "
                f"· [Source]({c['source_url']})"
            )
            st.caption(c["text"][:450] + ("..." if len(c["text"]) > 450 else ""))

# ==============================================================================
# TAB 4: LIVE CANDIDATE READINESS AUDIT + SYSTEM QA REGRESSION SUITE
# ==============================================================================
with tab4:
    st.subheader(f"Live Regulatory Readiness Audit: {_italicize_organism(organism_name)}")
    st.write(
        "Evaluates the **currently selected sidebar strain & exposure profile** against 6 critical EU/UK/US regulatory gates. "
        "Switch strains or toggle **Produces known secondary metabolites of concern?** to see gates dynamically flip between **PASS**, **CONDITIONAL**, and **FAIL**."
    )

    df_cand, s_cand = run_candidate_readiness_audit(
        organism_name=organism_name,
        micro_group=micro_group,
        use_pattern=use_pattern,
        crop_use=crop_use,
        metabolites_flag=metabolites_flag,
        qps_info=qps_info,
        metrics=metrics,
    )

    cc1, cc2, cc3, cc4 = st.columns(4)
    cc1.metric("Overall Readiness", s_cand["readiness_verdict"])
    cc2.metric("Gates Passed", f"{s_cand['passed']} / {s_cand['total_gates']}")
    cc3.metric("Conditional Review", f"{s_cand['conditional']} / {s_cand['total_gates']}")
    cc4.metric("Failed / Blocked Gates", f"{s_cand['failed']} / {s_cand['total_gates']}")

    st.dataframe(
        df_cand.style.map(_style_outcome, subset=["Outcome"]),
        hide_index=True,
        width="stretch",
        height=265,
    )

    st.divider()
    st.subheader("Engine QA Benchmark: 15-Scenario System Integrity Suite")
    st.caption(
        "Unlike the live candidate audit above, this fixed 15-test regression suite verifies that BioReg Twin's own "
        "EFSA QPS database, hybrid retriever, Excel exporter, and misclassification rules stay 100% accurate."
    )

    if st.button("▶ Re-Run 15-Scenario Software QA Suite") or "ver_df" not in st.session_state:
        with st.spinner("Running 15 automated engine QA scenarios..."):
            ver_df, ver_summ = run_verification_suite(retriever)
            st.session_state["ver_df"] = ver_df
            st.session_state["ver_summ"] = ver_summ

    v_df = st.session_state["ver_df"]
    v_summ = st.session_state["ver_summ"]

    with st.expander(f"View Software QA Results — {v_summ['passed']}/{v_summ['total_tests']} PASSED ({v_summ['pass_rate_pct']}%)", expanded=False):
        st.dataframe(
            v_df.style.map(_style_outcome, subset=["Result"]),
            hide_index=True,
            width="stretch",
            height=420,
        )

    st.divider()
    st.subheader("Glass-Box System Architecture & Corpus Coverage")
    a1, a2 = st.columns(2)
    with a1:
        st.markdown("**Indexed Clauses by Jurisdiction**")
        jur_df = pd.DataFrame(
            [{"Jurisdiction": k, "Indexed Clauses": v} for k, v in corpus_stats["by_jurisdiction"].items()]
        )
        st.dataframe(jur_df, hide_index=True, width="stretch")

        st.markdown("**Indexed Clauses by Regulatory Domain**")
        dom_df = pd.DataFrame(
            [{"Domain": k, "Indexed Clauses": v} for k, v in sorted(corpus_stats["by_domain"].items(), key=lambda x: -x[1])]
        )
        st.dataframe(dom_df, hide_index=True, width="stretch")
    with a2:
        st.markdown(
            """
            **Why Hybrid Neuro-Symbolic Architecture?**
            1. **Deterministic Core (Zero-Drift Rules):** Hard cross-border study matrices, EFSA QPS 2026 SQL lookups (DuckDB), readiness gates, and biostimulant claim scanners run deterministically—never guessed by an LLM.
            2. **Clause-Aware Ingestion:** Official EU PDFs (2022/1438–1441, Omnibus COM(2025) 1030, IBMA May 2026), UK HSE HTML guidance, and US eCFR XML (40 CFR 158 Subpart V) are parsed by native legal sections rather than fixed word windows.
            3. **Hybrid Retrieval (BM25 + Dense Cosine + RRF):** Combines exact legal code matching (`40 CFR § 158.2140`) with 768-dim `gemini-embedding-001` semantics and cross-jurisdiction balancing.
            4. **Resilient Citation-Locked Synthesis:** Uses strict Pydantic JSON with multi-model failover (`gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.5-flash-lite` → deterministic clause fallback) and programmatically audits every cited `clause_id`.
            5. **v2 Production Roadmap:** Connect automated web-change monitors (e.g., Firecrawl Monitors on EFSA, UK HSE, and Brazil MAPA/ANVISA) to trigger incremental re-indexing whenever guidance updates.
            """
        )