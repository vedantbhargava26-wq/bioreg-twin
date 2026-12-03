"""
Stage 4A: Deterministic Cross-Border Microbial Dossier Matrix (EU vs UK GB vs US EPA)
& Formatted Excel (.xlsx) Workbook Exporter.
Test from project root: python -m src.matrix_engine
"""
from __future__ import annotations

from io import BytesIO
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from src.retriever import RegulatoryRetriever

PRESET_ORGANISMS: dict[str, dict[str, Any]] = {
    "Trichoderma afroharzianum strain T-22 (e.g., Koppert Trianum-P)": {
        "display_md": "*Trichoderma afroharzianum* strain T-22 (Koppert Trianum-P)",
        "organism_name": "Trichoderma afroharzianum T-22",
        "micro_group": "Fungus (Filamentous)",
        "use_pattern": "Greenhouse / Protected Crop",
        "crop_use": "Food / Feed Crop (Edible)",
        "produces_metabolites_of_concern": False,
        "notes": "Root-colonising biofungicide; non-QPS filamentous fungus (strain-level metabolite & pathogenicity dossier required).",
    },
    "Beauveria bassiana (Entomopathogenic Bioinsecticide)": {
        "display_md": "*Beauveria bassiana* (Entomopathogenic Bioinsecticide)",
        "organism_name": "Beauveria bassiana",
        "micro_group": "Fungus (Filamentous)",
        "use_pattern": "Open Field — Foliar Spray",
        "crop_use": "Food / Feed Crop (Edible)",
        "produces_metabolites_of_concern": True,
        "notes": "Insect-pathogenic fungus; secondary metabolites (e.g., beauvericin) trigger EU Part B Sec 2.8/5.2 assessment.",
    },
    "Bacillus amyloliquefaciens (QPS Biofungicide)": {
        "display_md": "*Bacillus amyloliquefaciens* (QPS Biofungicide)",
        "organism_name": "Bacillus amyloliquefaciens",
        "micro_group": "Bacterium",
        "use_pattern": "Open Field — Foliar Spray",
        "crop_use": "Food / Feed Crop (Edible)",
        "produces_metabolites_of_concern": False,
        "notes": "EFSA QPS-recommended bacterium (subject to absence of acquired AMR genes and toxigenic activity).",
    },
    "Bacillus thuringiensis subsp. kurstaki (Bioinsecticide)": {
        "display_md": "*Bacillus thuringiensis* subsp. *kurstaki* (Bioinsecticide)",
        "organism_name": "Bacillus thuringiensis",
        "micro_group": "Bacterium",
        "use_pattern": "Open Field — Foliar Spray",
        "crop_use": "Food / Feed Crop (Edible)",
        "produces_metabolites_of_concern": False,
        "notes": "Excluded from QPS due to *Bacillus cereus* group proximity; requires enterotoxin/AMR screening under EU 2022/1439.",
    },
    "Saccharomyces cerevisiae (QPS Yeast Elicitor/Biofungicide)": {
        "display_md": "*Saccharomyces cerevisiae* (QPS Yeast Elicitor)",
        "organism_name": "Saccharomyces cerevisiae",
        "micro_group": "Yeast",
        "use_pattern": "Greenhouse / Protected Crop",
        "crop_use": "Food / Feed Crop (Edible)",
        "produces_metabolites_of_concern": False,
        "notes": "EFSA QPS-recommended yeast (qualification: absence of resistance to clinical antimycotics & non-clinical origin).",
    },
}


def build_cross_border_matrix(
    organism_name: str,
    micro_group: str,
    use_pattern: str,
    crop_use: str,
    produces_metabolites_of_concern: bool,
    qps_info: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build deterministic EU vs UK (GB) vs US (EPA) dossier requirements matrix."""
    is_qps = bool(qps_info.get("found", False))
    is_greenhouse = "Greenhouse" in use_pattern
    is_soil = "Soil" in use_pattern
    is_non_food = "Non-Food" in crop_use
    is_virus = "Virus" in micro_group

    rows: list[dict[str, str]] = []

    # 1. Identity & Taxonomy
    rows.append({
        "Domain": "1. Identity, Strain WGS & Deposit",
        "Status": "Harmonised (Study Once)",
        "EU_Requirement": "Mandatory strain-level WGS, phylogeny, and international culture collection deposit (Reg. (EU) 2022/1439 Part B Sec 1).",
        "UK_GB_Requirement": "Strain identity, culture collection accession, and batch QC under GB retained Reg. 283/2013 Part B Sec 1 (HSE CRD).",
        "US_EPA_Requirement": "Product analysis, taxonomy, strain deposit, and manufacturing QC (40 CFR § 158.2120; OCSPP 885.1100–1500).",
        "Waiver_Leverage": "Low — core identity package is non-waivable everywhere.",
        "Recommended_Strategy": "Generate one GLP WGS + culture deposit dossier formatted to OECD microbial numbering to satisfy EU, UK, and US simultaneously.",
        "Primary_Citations": "EU 2022/1439 Pt B 1.1–1.4; UK HSE CRD Pt B Sec 1; 40 CFR § 158.2120",
    })

    # 2. Biology & Mode of Action
    rows.append({
        "Domain": "2. Biology, Natural Occurrence & MoA",
        "Status": "Harmonised (Study Once)",
        "EU_Requirement": "Origin, natural background, life cycle, mode of action, and host specificity (Reg. (EU) 2022/1439 Part B Sec 2).",
        "UK_GB_Requirement": "Natural occurrence, infectivity/colonisation biology, and growth temperature profile (UK HSE Biopesticides Guidance).",
        "US_EPA_Requirement": "Biological properties, target host range, and natural prevalence narrative (40 CFR § 158.2120).",
        "Waiver_Leverage": "High — literature-driven; strong biology narrative unlocks downstream waivers in Sec 5–8.",
        "Recommended_Strategy": "Build a single peer-reviewed biology & growth-temperature (37°C cutoff) review; reuse across all three submissions.",
        "Primary_Citations": "EU 2022/1439 Pt B Sec 2; UK HSE Biopesticides; 40 CFR § 158.2120",
    })

    # 3. Secondary Metabolites & Toxins
    if produces_metabolites_of_concern:
        met_status = "High-Risk Trigger"
        met_strat = (
            "BOTTLENECK TRIGGERED (EU 2022/1439 Sec 2.8 & 5.2): Quantify metabolite levels in technical product & spray mix early; "
            "confirmed hazard can trigger Part A chemical-style toxicity & residue studies in EU."
        )
        met_lev = "Very Low — quantitative metabolite exposure & toxicity data mandatory in EU; blocks Low-Risk Art. 22 fast-track."
    elif is_qps:
        met_status = "Waiver Candidate"
        met_strat = "Leverage EFSA QPS 2026 status + WGS absence of toxin clusters to submit a reasoned waiver for standalone metabolite tox studies."
        met_lev = "High — QPS + genome screening supports waiving animal metabolite testing."
    else:
        met_status = "Divergent Requirement"
        met_strat = "Run EU-grade genome mining + literature review for metabolites of concern; reuse as supporting evidence for UK HSE & US Tier I."
        met_lev = "Medium — reasoned scientific case possible if genome/literature shows no metabolites of concern."

    rows.append({
        "Domain": "3. Secondary Metabolites & Toxins",
        "Status": met_status,
        "EU_Requirement": "Proactive screening for 'metabolites of concern' (2022/1439 Sec 2.8 & 5.2); confirmed toxins can trigger Part A chemical data.",
        "UK_GB_Requirement": "Metabolite hazard evaluation under retained 283/2013 Part B; HSE accepts reasoned cases based on strain biology & exposure.",
        "US_EPA_Requirement": "Unintentional ingredients/toxins checked in 158.2120; deeper metabolite tox only triggered if Tier I acute tests show toxicity.",
        "Waiver_Leverage": met_lev,
        "Recommended_Strategy": met_strat,
        "Primary_Citations": "EU 2022/1439 Pt B 2.8, 5.2; UK HSE CRD; 40 CFR §§ 158.2120, 158.2140",
    })

    # 4. Human Health, Pathogenicity & AMR
    if produces_metabolites_of_concern:
        hh_status = "High-Risk Trigger"
        hh_strat = (
            "Metabolite-of-concern flag blocks QPS/non-animal human health shortcuts in EU/UK; "
            "requires targeted metabolite toxicology alongside US EPA 40 CFR § 158.2140 Tier I acute battery."
        )
        hh_lev = "Low — chemical-style metabolite hazard evaluation triggered under EU 2022/1439 Sec 5.2."
    elif is_qps or is_virus:
        hh_status = "Waiver Candidate"
        hh_strat = (
            "In EU/UK, draft a QPS/non-vertebrate-infectivity reasoned case (plus AMR genome check for bacteria) to waive mammalian tests; "
            "request US EPA Tier I waivers citing OCSPP 885.3000 guidance."
        )
        hh_lev = "High — EU 2022/1439 prioritizes non-animal waivers for QPS/non-infective strains."
    else:
        hh_status = "Divergent Requirement"
        hh_strat = (
            "EU 2022/1439 demands whole-genome AMR screening + medical literature review first; US 40 CFR § 158.2140 defaults to Tier I "
            "acute oral/pulmonary/injection studies (885.3050–3200) unless formally waived."
        )
        hh_lev = "Medium — dermal/eye/inhalation waivers often granted if non-pathogenic & unable to grow at 37°C."

    rows.append({
        "Domain": "4. Human Health: Pathogenicity & AMR",
        "Status": hh_status,
        "EU_Requirement": "Mandatory AMR gene screening, medical literature review, and infectivity/pathogenicity (animal tests avoided if justified; 2022/1439 Sec 5).",
        "UK_GB_Requirement": "Mammalian infectivity/toxicity & sensitisation under retained 283/2013; HSE accepts reasoned scientific cases to avoid vertebrate testing.",
        "US_EPA_Requirement": "Tier I battery: Acute oral (885.3050), pulmonary (885.3150), injection (885.3200), dermal/eye/inhalation (40 CFR § 158.2140).",
        "Waiver_Leverage": hh_lev,
        "Recommended_Strategy": hh_strat,
        "Primary_Citations": "EU 2022/1439 Pt B Sec 5; UK HSE CRD Pt B Sec 5; 40 CFR § 158.2140",
    })

    # 5. Residues & Dietary Exposure
    if is_non_food:
        res_status = "Waiver Candidate"
        res_strat = "Non-food / ornamental crop use eliminates consumer dietary exposure — strong residue waiver across EU, UK, and US."
        res_lev = "High — non-food exemption pathway across all three jurisdictions."
    elif produces_metabolites_of_concern:
        res_status = "High-Risk Trigger"
        res_strat = (
            "Metabolites of concern on edible crops BLOCK automatic EU/UK Annex IV MRL exemption; "
            "quantify non-viable metabolite residues at harvest (EU 2022/1439 Sec 6) and check US tolerance triggers."
        )
        res_lev = "Very Low — quantitative metabolite residue data required for edible food/feed uses."
    elif is_qps or is_soil or is_virus:
        res_status = "Waiver Candidate"
        res_strat = (
            "Pursue EU/UK Annex IV MRL exemption (no consumer hazard/exposure) and US EPA tolerance exemption; "
            "no field residue trials needed if non-hazardous."
        )
        res_lev = "High — strong exemption pathway across EU, UK, and US."
    else:
        res_status = "Divergent Requirement"
        res_strat = (
            "US EPA waives 158.2130 residue data unless Tier I tox triggers Tier II; EU/UK require viable count persistence or "
            "metabolite residue justification on edible crops."
        )
        res_lev = "Medium — waivable via non-viability/low-exposure argument if no metabolites of concern."

    rows.append({
        "Domain": "5. Consumer Residues & MRL Exemption",
        "Status": res_status,
        "EU_Requirement": "Viable & non-viable (metabolite) residue assessment unless Annex IV MRL exemption applies (2022/1439 Sec 6).",
        "UK_GB_Requirement": "GB MRL / Annex IV exemption review; reasoned dietary exposure case accepted for non-toxigenic microbials.",
        "US_EPA_Requirement": "Residue data (40 CFR § 158.2130) conditionally required ONLY for food uses when Tier I tox triggers Tier II/III.",
        "Waiver_Leverage": res_lev,
        "Recommended_Strategy": res_strat,
        "Primary_Citations": "EU 2022/1439 Pt B Sec 6; UK HSE CRD Pt B Sec 6; 40 CFR § 158.2130",
    })

    # 6. Environmental Fate & Behaviour
    if is_greenhouse and not produces_metabolites_of_concern:
        fate_status = "Waiver Candidate"
        fate_strat = (
            "Protected greenhouse containment minimizes soil, surface-water, and air dispersion. "
            "Submit a single exposure-based fate waiver tailored to EU 2022/1439 Sec 7 and UK HSE Microbial Fate Handbook."
        )
        fate_lev = "High — permanent greenhouse containment is a textbook fate waiver."
    elif is_greenhouse and produces_metabolites_of_concern:
        fate_status = "Divergent Requirement"
        fate_strat = (
            "Even inside greenhouses, EU 2022/1439 Sec 7.2 requires fate/degradation assessment for metabolites of concern "
            "(e.g., drainage water / spent substrate disposal); viable organism air fate remains waivable."
        )
        fate_lev = "Medium — organism fate waivable, but metabolite fate still triggers EU Sec 7.2 data."
    else:
        fate_status = "Divergent Requirement"
        fate_strat = (
            "EU requires population density vs. natural background & metabolite fate; UK HSE requires GB-specific soil-depth/drift "
            "assumptions (air volatilisation waivable by reasoned case); US EPA defers fate to Tier II."
        )
        fate_lev = "Medium — air/leaching waivers strong via UK HSE handbook & natural soil background data."

    rows.append({
        "Domain": "6. Environmental Fate (Soil, Water, Air)",
        "Status": fate_status,
        "EU_Requirement": "Population persistence vs. natural background + fate of any metabolites of concern (2022/1439 Sec 7.1–7.2).",
        "UK_GB_Requirement": "GB soil-depth/spray-drift PECs & background comparison; HSE handbook explicitly accepts reasoned cases (e.g., air/volatilisation).",
        "US_EPA_Requirement": "Environmental expression (40 CFR § 158.2150 Tier II) NOT required at Tier I unless Tier I non-target tests show hazard.",
        "Waiver_Leverage": fate_lev,
        "Recommended_Strategy": fate_strat,
        "Primary_Citations": "EU 2022/1439 Pt B Sec 7; UK HSE Microbial Fate Handbook; 40 CFR § 158.2150",
    })

    # 7. Ecotoxicology & Non-Target Organisms
    if is_greenhouse and not produces_metabolites_of_concern:
        eco_status = "Waiver Candidate"
        eco_strat = (
            "Waive outdoor birds, fish, and wild mammal studies via greenhouse containment; retain only managed pollinator "
            "(bumblebee/honeybee) compatibility checks if bees are deployed in-house."
        )
        eco_lev = "High — greenhouse use waives most outdoor wildlife Tier I NTO tests."
    else:
        eco_status = "Harmonised (Study Once)"
        eco_strat = (
            "Design Tier I GLP studies (birds, freshwater fish/Daphnia, honeybees, non-target arthropods) to dual OECD/OCSPP 885 "
            "protocols so one study package covers EU, UK, and US (include metabolite-sensitive endpoints if flagged)."
        )
        eco_lev = "Medium — host-specificity & non-exposure waivers apply for narrow-spectrum strains."

    rows.append({
        "Domain": "7. Ecotoxicology & Non-Target Organisms",
        "Status": eco_status,
        "EU_Requirement": "Infectivity, pathogenicity, and toxicity to birds, aquatic species, bees, NTAs, and soil organisms (2022/1439 Sec 8).",
        "UK_GB_Requirement": "NTO risk assessment under retained 283/2013 Part B Sec 8 with GB-specific exposure scenarios.",
        "US_EPA_Requirement": "Tier I maximum-hazard NTO battery: avian, freshwater fish/invertebrates, honeybees, NT insects (40 CFR § 158.2150).",
        "Waiver_Leverage": eco_lev,
        "Recommended_Strategy": eco_strat,
        "Primary_Citations": "EU 2022/1439 Pt B Sec 8; UK HSE CRD Pt B Sec 8; 40 CFR § 158.2150",
    })

    # 8. Efficacy & Product Performance
    rows.append({
        "Domain": "8. Efficacy & Minimum Effective Dose",
        "Status": "Divergent Requirement",
        "EU_Requirement": "GEP efficacy & minimum effective dose trials across EPPO climatic zones (Reg. (EU) 2022/1440 Part B Sec 6).",
        "UK_GB_Requirement": "GB-relevant GEP efficacy trials required post-Brexit (extrapolation from Maritime EPPO zone possible with justification).",
        "US_EPA_Requirement": "Product performance (40 CFR § 158.2160) generally waived at federal level unless targeting public-health pests (check state rules e.g. CA DPR).",
        "Waiver_Leverage": "Low in EU/UK (GEP trials mandatory); High at US EPA federal level.",
        "Recommended_Strategy": "Run Maritime EPPO GEP trials to bridge EU Northern/Central zones and UK GB simultaneously; leverage federal waiver in US.",
        "Primary_Citations": "EU 2022/1440 Pt B Sec 6; UK HSE Efficacy; 40 CFR § 158.2160",
    })

    df = pd.DataFrame(rows)
    harm_n = int((df["Status"] == "Harmonised (Study Once)").sum())
    waiv_n = int((df["Status"] == "Waiver Candidate").sum())
    div_n = int((df["Status"] == "Divergent Requirement").sum())
    hr_n = int((df["Status"] == "High-Risk Trigger").sum())
    reuse_pct = round(((harm_n + waiv_n) / len(df)) * 100)

    metrics = {
        "organism_name": organism_name,
        "micro_group": micro_group,
        "use_pattern": use_pattern,
        "crop_use": crop_use,
        "produces_metabolites_of_concern": produces_metabolites_of_concern,
        "qps_found": is_qps,
        "qps_summary": qps_info.get("summary", ""),
        "harmonised_count": harm_n,
        "waiver_candidate_count": waiv_n,
        "divergent_count": div_n,
        "high_risk_count": hr_n,
        "study_leverage_pct": reuse_pct,
    }
    return df, metrics


def export_matrix_to_excel(df: pd.DataFrame, metrics: dict[str, Any]) -> bytes:
    """Export the cross-border matrix and profile summary to a styled .xlsx workbook."""
    wb = Workbook()

    ws_sum = wb.active
    ws_sum.title = "Executive Summary"
    title_font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1B5E20")
    sub_fill = PatternFill("solid", fgColor="E8F5E9")

    ws_sum["A1"] = "BioReg Twin — Cross-Border Microbial Dossier Strategy"
    ws_sum["A1"].font = title_font
    ws_sum["A1"].fill = header_fill
    ws_sum.merge_cells("A1:B1")

    summary_rows = [
        ("Candidate Organism", metrics["organism_name"]),
        ("Microbial Group", metrics["micro_group"]),
        ("Application / Exposure", metrics["use_pattern"]),
        ("Crop Use Category", metrics["crop_use"]),
        ("Metabolites of Concern Flag", "Yes (EU 2022/1439 Sec 2.8 Trigger)" if metrics["produces_metabolites_of_concern"] else "No"),
        ("EFSA QPS 2026 Status", metrics["qps_summary"]),
        ("Harmonised Domains (Study Once)", metrics["harmonised_count"]),
        ("Waiver Candidate Domains", metrics["waiver_candidate_count"]),
        ("Divergent Domains", metrics["divergent_count"]),
        ("High-Risk Trigger Domains", metrics.get("high_risk_count", 0)),
        ("Harmonisation & Waiver Leverage (%)", f"{metrics['study_leverage_pct']}%"),
        ("Regulatory Disclaimer", "Decision-support prototype based on public EU/UK/US guidance. Verify with qualified regulatory scientists."),
    ]
    for r_idx, (k, v) in enumerate(summary_rows, start=3):
        c1 = ws_sum.cell(row=r_idx, column=1, value=k)
        c2 = ws_sum.cell(row=r_idx, column=2, value=v)
        c1.font = Font(bold=True)
        c1.fill = sub_fill
        c2.alignment = Alignment(wrap_text=True)

    ws_sum.column_dimensions["A"].width = 36
    ws_sum.column_dimensions["B"].width = 85

    ws_mat = wb.create_sheet("Cross-Border Matrix")
    headers = list(df.columns)
    for c_idx, h in enumerate(headers, start=1):
        cell = ws_mat.cell(row=1, column=c_idx, value=h.replace("_", " "))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    status_fills = {
        "Harmonised (Study Once)": PatternFill("solid", fgColor="D4EDDA"),
        "Waiver Candidate": PatternFill("solid", fgColor="D1ECF1"),
        "Divergent Requirement": PatternFill("solid", fgColor="FFF3CD"),
        "High-Risk Trigger": PatternFill("solid", fgColor="F8D7DA"),
    }

    for r_idx, row in enumerate(df.itertuples(index=False), start=2):
        for c_idx, val in enumerate(row, start=1):
            cell = ws_mat.cell(row=r_idx, column=c_idx, value=val)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if c_idx == 2 and val in status_fills:
                cell.fill = status_fills[val]
                cell.font = Font(bold=True)

    col_widths = [28, 22, 38, 38, 38, 30, 42, 32]
    for idx, width in enumerate(col_widths, start=1):
        col_letter = ws_mat.cell(row=1, column=idx).column_letter
        ws_mat.column_dimensions[col_letter].width = width
    ws_mat.freeze_panes = "A2"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


if __name__ == "__main__":
    retriever = RegulatoryRetriever()
    print("=== Stage 4A: Matrix & Metabolite-Trigger Verification ===\n")
    for label in [
        "Trichoderma afroharzianum strain T-22 (e.g., Koppert Trianum-P)",
        "Beauveria bassiana (Entomopathogenic Bioinsecticide)",
        "Bacillus amyloliquefaciens (QPS Biofungicide)",
    ]:
        p = PRESET_ORGANISMS[label]
        qps = retriever.lookup_qps(p["organism_name"])
        df, m = build_cross_border_matrix(
            p["organism_name"], p["micro_group"], p["use_pattern"],
            p["crop_use"], p["produces_metabolites_of_concern"], qps
        )
        print(f"{m['organism_name']} | Harm={m['harmonised_count']} Waiv={m['waiver_candidate_count']} Div={m['divergent_count']} HighRisk={m['high_risk_count']} Lev={m['study_leverage_pct']}%")