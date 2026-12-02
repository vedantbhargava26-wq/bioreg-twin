"""
Stage 4B: Misclassification & EU Omnibus-2026 Biocontrol Definition Radar.
Combines deterministic regulatory pathway rules + claim-trap scanner + live corpus citations.
Test from project root: python -m src.classifier
"""
from __future__ import annotations

import re
from typing import Any

from src.retriever import RegulatoryRetriever

SUBSTANCE_CATEGORIES = [
    "Viable Microorganism (Living strain — e.g., Trichoderma, Bacillus, Beauveria)",
    "Non-Viable Microorganism / Heat-Killed Biomass",
    "Crude Microbial Extract / Unpurified Fermentation Filtrate",
    "Purified Microbial Metabolite / Single Isolated Compound",
    "Semiochemical (Pheromone / Allelochemical — nature-identical)",
    "Natural Botanical / Plant Extract",
    "Plant Biostimulant (Non-PPP — Nutrient uptake / abiotic stress)",
]

PESTICIDAL_CLAIM_TERMS = [
    "control", "controls", "kill", "kills", "fungicide", "insecticide", "nematicide",
    "pathogen", "disease", "fusarium", "pythium", "botrytis", "aphid", "thrips",
    "pest", "repel", "repels", "inhibit", "inhibits", "protect against", "suppresses",
]


def scan_claim_traps(substance_category: str, claim_text: str) -> list[str]:
    """Detect wording that triggers PPP misclassification on a biostimulant or borderline product."""
    if not claim_text.strip():
        return []
    found = []
    lower = claim_text.lower()
    for term in PESTICIDAL_CLAIM_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", lower):
            found.append(term)
    return sorted(set(found))


def assess_classification(
    substance_category: str,
    claim_text: str,
    is_gm: bool = False,
    low_risk_eligible: bool = True,
    retriever: RegulatoryRetriever | None = None,
) -> dict[str, Any]:
    """Classify EU/UK/US regulatory pathway, Omnibus-2025 vs IBMA-2026 gap, and misclassification risk."""
    claim_hits = scan_claim_traps(substance_category, claim_text)
    flags: list[str] = []
    mitigations: list[str] = []

    if substance_category.startswith("Viable Microorganism"):
        risk = "LOW" if (low_risk_eligible and not is_gm) else "MEDIUM"
        eu_path = "EU Reg. (EU) 2022/1439 — Part B (Micro-organisms) | Eligible for Low-Risk Fast-Track (Art. 22)" if low_risk_eligible else "EU Reg. (EU) 2022/1439 — Part B (Micro-organisms, Standard Track)"
        uk_path = "UK GB Retained Reg. 283/2013 Part B (HSE CRD Biopesticides Scheme)"
        us_path = "US EPA 40 CFR Part 158 Subpart V (Microbial Pesticides — BPPD)"
        omnibus = "COVERED: Viable micro-organisms explicitly qualify under COM(2025) 1030 proposed biocontrol definition (provisional authorisation & unlimited approval duration)."
        ibma = "ALIGNED: IBMA May 2026 supports inclusion and recommends streamlined strain-level proportionality and faster zonal timelines."
        search_q = "micro-organism Part B biocontrol definition low-risk provisional authorisation"
        if not low_risk_eligible:
            flags.append("Metabolites of concern or acquired AMR genes block EU Low-Risk status under Reg. (EU) 2022/1438.")
            mitigations.append("Generate strain-level WGS AMR & toxin absence dossier before submission to preserve Part B low-risk eligibility.")

    elif substance_category.startswith("Non-Viable Microorganism"):
        risk = "HIGH"
        eu_path = "MISCLASSIFICATION TRAP: Currently excluded from Part B (viable only) -> routed to Part A Chemical Data Requirements (Reg. 283/2013)."
        uk_path = "UK HSE CRD: Non-viable microbial preparations generally assessed under Part A chemical/botanical provisions unless agreed in pre-submission."
        us_path = "US EPA: Assessed under 40 CFR Part 158 Subpart V (Microbial) or Subpart U (Biochemical) depending on mode of action."
        omnibus = "DEFINITION GAP: COM(2025) 1030 focuses on viable micro-organisms, leaving heat-killed/non-viable microbial cells at high risk of remaining in chemical Part A."
        ibma = "IBMA 2026 AMENDMENT: IBMA explicitly advocates including non-viable micro-organisms within the EU biocontrol definition to prevent chemical over-precaution."
        search_q = "non-viable micro-organism Part A chemical biocontrol definition Omnibus IBMA"
        flags.append("Non-viable cells lose EU Part B microbial status and trigger full synthetic-chemical Part A data requirements.")
        mitigations.append("Request pre-submission scoping with rapporteur MS / UK HSE and monitor EU Omnibus legislative amendments for non-viable inclusion.")

    elif substance_category.startswith("Crude Microbial Extract"):
        risk = "HIGH"
        eu_path = "BORDERLINE / PART A RISK: Unpurified fermentation filtrates without viable cells are assessed under Part A (Chemical) in EU 1107/2009."
        uk_path = "UK HSE CRD: Evaluated case-by-case as chemical/biological extract (Part A with reasoned waivers where justified)."
        us_path = "US EPA: Often eligible for BPPD Biochemical pathway (40 CFR Part 158 Subpart U) if non-toxic mode of action is demonstrated."
        omnibus = "PARTIAL / AMBIGUOUS: COM(2025) 1030 covers 'substances of biological origin' but requires clear natural-origin boundaries."
        ibma = "IBMA 2026 AMENDMENT: Calls for fermentation-derived natural substances to qualify as biocontrol without punitive chemical re-testing."
        search_q = "metabolite fermentation extract Part A chemical biocontrol substance of biological origin"
        flags.append("Cell-free filtrates risk full Part A chemical characterisation (5-batch analysis, impurities, mammalian tox).")
        mitigations.append("Evaluate keeping viable propagules in the formulation (Part B) or target US EPA Subpart U biochemical fast-track first.")

    elif substance_category.startswith("Purified Microbial Metabolite"):
        risk = "HIGH"
        eu_path = "PART A CHEMICAL MANDATORY: Reg. (EU) 2022/1439 explicitly routes purified/isolated microbial metabolites into Part A (Chemical) data requirements."
        uk_path = "UK HSE CRD: Regulated as a chemical active substance under GB Part A (retained Reg. 283/2013)."
        us_path = "US EPA: Biochemical (Subpart U) ONLY if naturally occurring AND non-toxic mode of action; otherwise Conventional Chemical Pesticide."
        omnibus = "EXCLUDED / RESTRICTED: Chemically isolated toxic metabolites generally do not qualify for biocontrol fast-track under COM(2025) 1030."
        ibma = "IBMA 2026 POSITION: Distinguishes naturally occurring / nature-identical low-risk metabolites from synthetic-style toxicants."
        search_q = "purified metabolite Part A chemical active substance 2022/1439"
        flags.append("CRITICAL: Purifying a microbial metabolite strips away Part B microbial exemptions under EU Reg. 2022/1439.")
        mitigations.append("Budget for Part A chemical dossier timelines (7–10 years in EU) or reformulate around the living producer strain.")

    elif substance_category.startswith("Semiochemical"):
        risk = "LOW" if low_risk_eligible else "MEDIUM"
        eu_path = "EU Part A (Chemical) with OECD/EU Semiochemical Waivers (SCLP fast-track & Low-Risk Art. 22 eligibility)."
        uk_path = "UK HSE CRD Biopesticides Scheme (Semiochemicals — reduced fee & tailored waiver guidance)."
        us_path = "US EPA 40 CFR Part 158 Subpart U (Biochemical / Straight-Chain Lepidopteran Pheromones — major data exemptions)."
        omnibus = "COVERED: Semiochemicals are explicitly named in COM(2025) 1030 biocontrol scope, though synthesis/nature-identical wording is debated."
        ibma = "IBMA 2026 AMENDMENT: Urges clear inclusion of nature-identical synthesised semiochemicals (avoiding 'extracted only' traps)."
        search_q = "semiochemical pheromone nature-identical biocontrol definition Omnibus IBMA"
        mitigations.append("Document structural identity to the natural pheromone to unlock SCLP/semiochemical toxicological and residue waivers.")

    elif substance_category.startswith("Natural Botanical"):
        risk = "MEDIUM"
        eu_path = "EU Part A (Chemical) + SANCO Botanicals Guidance (risk of synthetic-chemical over-precaution if complex UVCB extract)."
        uk_path = "UK HSE CRD Biopesticides Scheme (Botanicals — tailored scientific justification accepted)."
        us_path = "US EPA 40 CFR Part 158 Subpart U (Biochemical) or FIFRA 25(b) Minimum-Risk Exemption if listed."
        omnibus = "COVERED WITH CONDITIONS: COM(2025) 1030 includes natural substances of plant/animal/mineral origin, subject to hazard exclusions."
        ibma = "IBMA 2026 AMENDMENT: Pushes for pragmatic UVCB/specification rules so botanicals are not stalled by single-molecule chemical rules."
        search_q = "natural substance plant extract botanical biocontrol definition Omnibus IBMA"
        flags.append("Botanical extracts face strict 5-batch specification & constituent-of-concern scrutiny under EU Part A.")
        mitigations.append("Map all major constituents (>0.1%) early and leverage food-grade / history-of-safe-use documentation.")

    else:  # Plant Biostimulant
        if claim_hits:
            risk = "HIGH"
            eu_path = "ILLEGAL CLAIM / MISCLASSIFICATION TRAP: Claim wording triggers PPP Reg. (EC) 1107/2009 instead of Fertilising Products Reg. (EU) 2019/1009 (FPR)!"
            uk_path = "UK HSE CRD WARNING: HSE Active Substances guidance treats any crop-protection/disease claim as a regulated PPP."
            us_path = "US EPA FIFRA WARNING: Pesticidal claims (e.g., disease/pest control) convert a biostimulant into an unregistered pesticide."
            flags.append(f"Pesticidal trigger words detected in claim: {', '.join(claim_hits)}.")
            mitigations.append("Remove all pest/disease control terms; rephrase strictly around nutrient-use efficiency, rhizosphere support, or abiotic stress tolerance.")
        else:
            risk = "LOW"
            eu_path = "EU Fertilising Products Regulation (EU) 2019/1009 — PFC 6(A) Microbial / PFC 6(B) Non-Microbial Plant Biostimulant (CE Mark)."
            uk_path = "UK GB Fertiliser / Biostimulant Route (Non-PPP — outside HSE CRD pesticide authorisation if no PPP claims)."
            us_path = "US Non-Pesticide Biostimulant / State Fertiliser Registration (outside EPA FIFRA provided no pesticidal claims)."
            mitigations.append("Verify microbial strain is on FPR CMC 7 positive list (currently restricted to Azotobacter, Mycorrhizal fungi, Rhizobium, Azospirillum — watch Omnibus expansion!).")
        omnibus = "FPR / PPP INTERFACE: COM(2025) 1030 & FPR updates aim to reduce borderline friction and broaden microbial biostimulant eligibility."
        ibma = "IBMA 2026 POSITION: Highlights clear boundary between abiotic stress biostimulants (FPR) and biotic pest/disease biocontrol (PPP)."
        search_q = "biostimulant plant protection product scope boundary HSE active substance"

    if is_gm:
        risk = "HIGH"
        flags.append("Genetically Modified (GM) organisms trigger Directive 2001/18/EC / EFSA GMO environmental release review and are excluded from EU Low-Risk status.")
        mitigations.append("Plan parallel GMO regulatory track in EU/UK or evaluate non-GM strain selection.")

    citations = []
    if retriever is not None:
        citations = retriever.search(
            search_q,
            top_k=4,
            jurisdictions=["EU", "EU_POLICY", "UK"],
            balanced_by_jurisdiction=True,
        )

    return {
        "substance_category": substance_category,
        "risk_level": risk,
        "eu_pathway": eu_path,
        "uk_gb_pathway": uk_path,
        "us_epa_pathway": us_path,
        "omnibus_2025_view": omnibus,
        "ibma_2026_view": ibma,
        "claim_trap_terms": claim_hits,
        "risk_flags": flags,
        "mitigations": mitigations,
        "supporting_citations": citations,
    }


if __name__ == "__main__":
    r = RegulatoryRetriever()
    print("=== Stage 4B: Misclassification & Omnibus-2026 Radar Test ===\n")
    tests = [
        ("Viable Microorganism (Living strain — e.g., Trichoderma, Bacillus, Beauveria)", "Protects roots against Fusarium wilt", False, True),
        ("Non-Viable Microorganism / Heat-Killed Biomass", "Elicits plant systemic resistance against mildew", False, True),
        ("Plant Biostimulant (Non-PPP — Nutrient uptake / abiotic stress)", "Improves root growth and controls fungal root rot", False, True),
    ]
    for cat, claim, gm, lr in tests:
        res = assess_classification(cat, claim, is_gm=gm, low_risk_eligible=lr, retriever=r)
        print(f"Category : {cat[:58]}")
        print(f"Risk     : {res['risk_level']} | Claim Traps: {res['claim_trap_terms']}")
        print(f"EU Path  : {res['eu_pathway']}")
        print(f"IBMA 2026: {res['ibma_2026_view']}")
        print(f"Citations: {[c['clause_id'] for c in res['supporting_citations']]}\n")