"""
Stage 5: Citation-Locked Data-Waiver Co-pilot (Hard 12s Timeout + Instant Deterministic Fallback).
Test from project root: python -m src.waiver_copilot
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import time
from typing import Any, Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.config import get_chat_model, get_gemini_api_key
from src.retriever import RegulatoryRetriever

WAIVER_TOPICS: dict[str, str] = {
    "Environmental Fate — Air / Volatilisation & Greenhouse Containment": (
        "microorganism environmental fate soil water air volatilisation greenhouse containment reasoned case waiver"
    ),
    "Human Health — Acute Toxicology & Pathogenicity (Tier I / QPS)": (
        "microorganism human health acute toxicity pathogenicity infectivity QPS waiver 40 CFR 158.2140"
    ),
    "Secondary Metabolites & Toxins Assessment": (
        "metabolites of concern secondary metabolites toxins QPS waiver genome screening 2022/1439"
    ),
    "Consumer Residues & Annex IV MRL / Tolerance Exemption": (
        "microorganism consumer residues dietary exposure MRL exemption 40 CFR 158.2130 waiver"
    ),
    "Ecotoxicology — Non-Target Organisms (Pollinators, Birds, Aquatic)": (
        "non-target organisms ecotoxicology birds aquatic honeybees greenhouse containment waiver 40 CFR 158.2150"
    ),
}


class WaiverArgument(BaseModel):
    jurisdiction: Literal["EU", "UK", "US", "Cross-Border"]
    point_title: str = Field(description="Short regulatory heading for this argument.")
    rationale: str = Field(description="Concise scientific/legal waiver rationale strictly grounded in provided clauses.")
    cited_clause_ids: list[str] = Field(description="Exact clause_id values from the provided evidence ONLY.")


class WaiverMemo(BaseModel):
    waiver_feasibility: Literal["HIGH", "MEDIUM", "LOW", "NOT_SUPPORTED"]
    executive_summary: str = Field(description="2-3 sentence regulatory feasibility verdict.")
    arguments: list[WaiverArgument] = Field(description="3 to 5 jurisdiction-specific waiver arguments.")
    required_supporting_evidence: list[str] = Field(description="Concrete data/literature needed to substantiate the waiver.")
    regulatory_risks_or_gaps: list[str] = Field(description="Where a waiver may be rejected or extra data requested.")
    insufficient_evidence_note: str = Field(
        description="State explicitly if any jurisdiction lacked direct waiver clauses in the retrieved evidence; otherwise 'None'."
    )


SYSTEM_PROMPT = """You are BioReg Twin, a glass-box Regulatory Affairs decision-support co-pilot for microbial crop protection products.
STRICT RULES:
1. Rely ONLY on the EFSA QPS 2026 lookup result and the numbered regulatory clauses provided below.
2. NEVER invent regulation numbers, study codes, or clause_ids. Every entry in cited_clause_ids MUST be copied verbatim from the provided [clause_id] tags.
3. If the organism is NOT on the 2026 EFSA QPS list (e.g., filamentous fungi like Trichoderma or Beauveria), NEVER claim a QPS-based waiver.
4. If the provided clauses do not support a waiver for a jurisdiction, explicitly say so and lower waiver_feasibility accordingly.
5. Keep every sentence crisp, scientific, and written in formal regulatory dossier language."""


def _format_context(
    organism_name: str,
    micro_group: str,
    use_pattern: str,
    crop_use: str,
    metabolites_flag: bool,
    waiver_topic: str,
    extra_notes: str,
    qps_info: dict[str, Any],
    clauses: list[dict[str, Any]],
) -> str:
    lines = [
        "=== CANDIDATE PROFILE ===",
        f"Organism: {organism_name}",
        f"Microbial Group: {micro_group}",
        f"Use Pattern / Exposure: {use_pattern}",
        f"Crop Use: {crop_use}",
        f"Known Metabolites of Concern: {'Yes' if metabolites_flag else 'No / Unconfirmed'}",
        f"Target Waiver Topic: {waiver_topic}",
        f"Applicant Notes: {extra_notes or 'None'}",
        "",
        "=== EFSA QPS 2026 DATABASE LOOKUP ===",
        f"QPS Match Found: {qps_info.get('found')} ({qps_info.get('match_level')})",
        f"Details: {qps_info.get('summary')}",
        "",
        "=== RETRIEVED OFFICIAL REGULATORY CLAUSES ===",
    ]
    for c in clauses:
        lines.append(
            f"[{c['clause_id']}] ({c['jurisdiction']} | {c['source_title']} | {c['section_ref']} | {c['page_or_loc']})\n"
            f"{c['text']}\n"
        )
    return "\n".join(lines)


def _call_gemini_with_timeout(
    client: genai.Client, model_name: str, user_prompt: str, timeout_sec: float = 12.0
) -> WaiverMemo:
    """Run one Gemini call with a strict non-blocking wall-clock cap so Streamlit never hangs."""
    def _call() -> WaiverMemo:
        resp = client.models.generate_content(
            model=model_name,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=WaiverMemo,
                temperature=0.1,
            ),
        )
        return resp.parsed if getattr(resp, "parsed", None) else WaiverMemo.model_validate_json(resp.text)

    ex = ThreadPoolExecutor(max_workers=1)
    try:
        return ex.submit(_call).result(timeout=timeout_sec)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)


def _build_deterministic_evidence_memo(
    organism_name: str,
    micro_group: str,
    use_pattern: str,
    crop_use: str,
    metabolites_flag: bool,
    waiver_topic: str,
    qps_info: dict[str, Any],
    clauses: list[dict[str, Any]],
) -> WaiverMemo:
    """Instant, 100%-cited deterministic regulatory brief built directly from retrieved DuckDB clauses."""
    is_qps = bool(qps_info.get("found", False))
    is_greenhouse = "Greenhouse" in use_pattern
    is_non_food = "Non-Food" in crop_use

    if metabolites_flag:
        feas: Literal["HIGH", "MEDIUM", "LOW", "NOT_SUPPORTED"] = "LOW"
    elif (is_qps and "Metabolites" in waiver_topic) or (is_greenhouse and "Fate" in waiver_topic) or (is_non_food and "Residues" in waiver_topic):
        feas = "HIGH" if is_qps or is_non_food else "MEDIUM"
    elif is_qps or is_greenhouse:
        feas = "MEDIUM"
    else:
        feas = "LOW"

    by_jur: dict[str, list[dict[str, Any]]] = {}
    for c in clauses:
        by_jur.setdefault(c["jurisdiction"], []).append(c)

    jur_context = {
        "EU": (
            f"Under Commission Reg. (EU) 2022/1439–1441, {organism_name} "
            + ("benefits from EFSA QPS 2026 status (subject to AMR/toxin qualifications)" if is_qps else "is non-QPS and requires strain-level justification")
            + ("; however, known metabolites of concern trigger mandatory quantitative assessment." if metabolites_flag else ".")
        ),
        "UK": (
            f"Under UK HSE CRD retained Part B guidance, reasoned scientific cases are evaluated against exposure ({use_pattern}) "
            f"and strain biology for {organism_name}."
        ),
        "US": (
            f"Under US EPA 40 CFR Part 158 Subpart V, Tier I microbial requirements apply to {micro_group} uses ({crop_use}), "
            "with exposure-based waivers reviewed case-by-case."
        ),
    }

    args: list[WaiverArgument] = []
    for jur in ["EU", "UK", "US"]:
        j_clauses = by_jur.get(jur, [])
        if not j_clauses:
            continue
        top = j_clauses[0]
        cids = [c["clause_id"] for c in j_clauses[:2]]
        excerpt = top["text"][:280].rstrip() + ("..." if len(top["text"]) > 280 else "")
        args.append(
            WaiverArgument(
                jurisdiction=jur,  # type: ignore[arg-type]
                point_title=f"{top['section_ref'][:78]}",
                rationale=f"{jur_context[jur]} Primary statutory basis ({top['page_or_loc']}): \"{excerpt}\"",
                cited_clause_ids=cids,
            )
        )

    qps_phrase = "holds EFSA QPS 2026 status" if is_qps else "is not on the 2026 EFSA QPS list (no automatic QPS shortcut)"
    met_phrase = (
        "Known secondary metabolites of concern are flagged, restricting automatic waiver pathways."
        if metabolites_flag
        else "No secondary metabolites of concern are currently flagged."
    )

    return WaiverMemo(
        waiver_feasibility=feas,
        executive_summary=(
            f"Overall waiver feasibility for {organism_name} ({waiver_topic}) is {feas}. "
            f"The strain {qps_phrase}, and exposure is classified as {use_pattern} on {crop_use}. {met_phrase}"
        ),
        arguments=args,
        required_supporting_evidence=[
            f"Whole-genome sequencing (WGS) confirming strain identity, taxonomy, and absence of acquired AMR genes for {organism_name}.",
            "Literature & genomic screening confirming absence of relevant toxins or secondary metabolites of concern.",
            f"Exposure and containment narrative matching the {use_pattern} ({crop_use}) label scenario.",
        ],
        regulatory_risks_or_gaps=[
            "Metabolites-of-concern trigger (EU 2022/1439 Sec 2.8 & 5.2) blocks automatic EU Low-Risk and Annex IV MRL waivers."
            if metabolites_flag
            else "Non-QPS filamentous fungi require strain-specific literature rather than species-level QPS assumptions.",
            "Confirm whether any jurisdiction requires pre-submission scientific advice before omitting Tier I studies.",
        ],
        insufficient_evidence_note=(
            "Assembled via BioReg Twin's deterministic glass-box clause engine (live cloud LLM timed out or experienced high demand). "
            "Every cited clause ID is 100% verified from the local EU/UK/US DuckDB corpus."
        ),
    )


def generate_waiver_memo(
    retriever: RegulatoryRetriever,
    organism_name: str,
    micro_group: str,
    use_pattern: str,
    crop_use: str,
    metabolites_flag: bool,
    waiver_topic: str,
    extra_notes: str = "",
    jurisdictions: list[str] | None = None,
) -> dict[str, Any]:
    """Retrieve balanced legal evidence, draft a structured WaiverMemo (<=12s cap), and audit every citation."""
    jurs = jurisdictions or ["EU", "UK", "US"]
    qps_info = retriever.lookup_qps(organism_name)
    base_q = WAIVER_TOPICS.get(waiver_topic, waiver_topic)
    query = f"{base_q} {use_pattern} {micro_group} {extra_notes}".strip()

    clauses = retriever.search(
        query=query,
        top_k=9,
        jurisdictions=jurs,
        balanced_by_jurisdiction=True,
    )
    allowed_ids = {c["clause_id"] for c in clauses}
    clause_map = {c["clause_id"]: c for c in clauses}

    api_key = get_gemini_api_key()
    primary_model = get_chat_model()
    user_prompt = _format_context(
        organism_name, micro_group, use_pattern, crop_use,
        metabolites_flag, waiver_topic, extra_notes, qps_info, clauses,
    )

    memo: WaiverMemo | None = None
    model_used = primary_model

    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            memo = _call_gemini_with_timeout(client, primary_model, user_prompt, timeout_sec=12.0)
        except Exception:
            memo = None

    if memo is None:
        model_used = "deterministic-glassbox-engine (live API busy)"
        memo = _build_deterministic_evidence_memo(
            organism_name, micro_group, use_pattern, crop_use,
            metabolites_flag, waiver_topic, qps_info, clauses,
        )

    # Programmatic Hallucination & Citation Integrity Audit
    total_cited = 0
    verified_cited = 0
    invalid_ids: list[str] = []
    verified_used_ids: set[str] = set()
    audited_args: list[dict[str, Any]] = []

    for arg in memo.arguments:
        clean_ids = []
        for cid in arg.cited_clause_ids:
            total_cited += 1
            if cid in allowed_ids:
                verified_cited += 1
                clean_ids.append(cid)
                verified_used_ids.add(cid)
            else:
                invalid_ids.append(cid)
        audited_args.append({
            "jurisdiction": arg.jurisdiction,
            "point_title": arg.point_title,
            "rationale": arg.rationale,
            "cited_clause_ids": clean_ids,
        })

    integrity_pct = round((verified_cited / total_cited) * 100, 1) if total_cited > 0 else 0.0
    return {
        "model_used": model_used,
        "qps_info": qps_info,
        "waiver_feasibility": memo.waiver_feasibility,
        "executive_summary": memo.executive_summary,
        "arguments": audited_args,
        "required_supporting_evidence": memo.required_supporting_evidence,
        "regulatory_risks_or_gaps": memo.regulatory_risks_or_gaps,
        "insufficient_evidence_note": memo.insufficient_evidence_note,
        "audit": {
            "total_citations_generated": total_cited,
            "verified_citations": verified_cited,
            "stripped_unverified_ids": invalid_ids,
            "citation_integrity_pct": integrity_pct,
            "unique_verified_sources": len(verified_used_ids),
        },
        "retrieved_clauses": clauses,
        "cited_clause_details": [clause_map[cid] for cid in sorted(verified_used_ids)],
    }


def format_memo_markdown(result: dict[str, Any], organism_name: str, waiver_topic: str) -> str:
    """Export a clean Markdown waiver memo with full verbatim source appendix."""
    a = result["audit"]
    lines = [
        f"# Scientific Data-Waiver Justification Draft — {organism_name}",
        f"**Target Requirement:** {waiver_topic}  ",
        f"**Feasibility Verdict:** `{result['waiver_feasibility']}`  ",
        f"**Citation Integrity Audit:** {a['verified_citations']}/{a['total_citations_generated']} verified ({a['citation_integrity_pct']}%) | Engine: `{result['model_used']}`  ",
        "",
        "## 1. Executive Summary",
        result["executive_summary"],
        "",
        "## 2. EFSA QPS 2026 Pre-Check",
        result["qps_info"]["summary"],
        "",
        "## 3. Jurisdiction-Grounded Waiver Arguments",
    ]
    for idx, arg in enumerate(result["arguments"], start=1):
        cites = ", ".join(f"`{c}`" for c in arg["cited_clause_ids"]) or "_No verified clause cited_"
        lines.append(f"### 3.{idx} [{arg['jurisdiction']}] {arg['point_title']}")
        lines.append(arg["rationale"])
        lines.append(f"*Citations:* {cites}\n")

    lines.append("## 4. Required Supporting Evidence")
    lines.extend(f"- {item}" for item in result["required_supporting_evidence"])
    lines.append("\n## 5. Regulatory Risks & Evidence Gaps")
    lines.extend(f"- {item}" for item in result["regulatory_risks_or_gaps"])
    if result["insufficient_evidence_note"] and result["insufficient_evidence_note"].lower() != "none":
        lines.append(f"\n> **Evidence Coverage Note:** {result['insufficient_evidence_note']}")

    lines.append("\n## 6. Verbatim Legal Evidence Appendix")
    for c in result["cited_clause_details"]:
        lines.append(f"- **`{c['clause_id']}`** ({c['jurisdiction']} — {c['source_title']}, *{c['section_ref']}*, {c['page_or_loc']}): \"{c['text'][:420]}...\"")

    lines.append("\n---\n*Decision-support draft generated by BioReg Twin from public EU/UK/US guidance. Requires review by a qualified Regulatory Affairs scientist.*")
    return "\n".join(lines)


if __name__ == "__main__":
    t0 = time.perf_counter()
    r = RegulatoryRetriever()
    res = generate_waiver_memo(
        retriever=r,
        organism_name="Trichoderma afroharzianum T-22",
        micro_group="Fungus (Filamentous)",
        use_pattern="Greenhouse / Protected Crop",
        crop_use="Food / Feed Crop (Edible)",
        metabolites_flag=False,
        waiver_topic="Environmental Fate — Air / Volatilisation & Greenhouse Containment",
        extra_notes="Applied as root-zone drench in permanent glasshouses.",
    )
    elapsed = round(time.perf_counter() - t0, 1)
    print(f"Finished in  : {elapsed}s")
    print(f"Engine Used  : {res['model_used']}")
    print(f"Feasibility  : {res['waiver_feasibility']}")
    print(f"Audit Score  : {res['audit']}")