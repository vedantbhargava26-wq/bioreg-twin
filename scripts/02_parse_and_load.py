"""
Stage 2: Clause-Aware Regulatory Parser & DuckDB Warehouse Builder.
Run from project root: python scripts/02_parse_and_load.py
"""
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import duckdb
import pandas as pd
import pymupdf
from bs4 import BeautifulSoup

RAW_DIR = Path("data/raw")
DB_PATH = Path("data/processed/bioreg.duckdb")

DOC_META = {
    "EU_2022_1438_approval_criteria.pdf": (
        "EU_2022_1438", "EU", "Commission Reg. (EU) 2022/1438 — Microbial Approval Criteria",
        "https://eur-lex.europa.eu/eli/reg/2022/1438/oj"
    ),
    "EU_2022_1439_active_substance_data_req.pdf": (
        "EU_2022_1439", "EU", "Commission Reg. (EU) 2022/1439 — Active Substance Data Req. (Part B)",
        "https://eur-lex.europa.eu/eli/reg/2022/1439/oj"
    ),
    "EU_2022_1440_ppp_data_req.pdf": (
        "EU_2022_1440", "EU", "Commission Reg. (EU) 2022/1440 — Product Data Req. (Part B)",
        "https://eur-lex.europa.eu/eli/reg/2022/1440/oj"
    ),
    "EU_2022_1441_uniform_principles.pdf": (
        "EU_2022_1441", "EU", "Commission Reg. (EU) 2022/1441 — Uniform Principles (Micro-organisms)",
        "https://eur-lex.europa.eu/eli/reg/2022/1441/oj"
    ),
    "EU_COM_2025_1030_Omnibus.pdf": (
        "EU_OMNIBUS_2025", "EU_POLICY", "EU Commission Proposal COM(2025) 1030 — Food & Feed Safety Omnibus",
        "https://food.ec.europa.eu/document/download/b0817113-6edc-4219-b638-8060fee037d5_en"
    ),
    "IBMA_2026_Biocontrol_Definition.pdf": (
        "IBMA_2026_DEF", "EU_POLICY", "IBMA Position Paper (May 2026) — Biocontrol Definition",
        "https://ibma-global.org/wp-content/uploads/2026/05/20260507_IBMA-Position-BiocontrolDefinition_WEB-003.pdf"
    ),
    "HSE_biopesticides_overview.html": (
        "UK_HSE_BIO", "UK", "UK HSE CRD — Biopesticides Regulatory Guidance",
        "https://www.hse.gov.uk/pesticides/active-substances/biopesticides.htm"
    ),
    "HSE_active_substances_intro.html": (
        "UK_HSE_INTRO", "UK", "UK HSE CRD — Active Substances & Scope Boundaries",
        "https://www.hse.gov.uk/pesticides/active-substances/intro.htm"
    ),
    "HSE_microorganisms_env_fate.html": (
        "UK_HSE_FATE", "UK", "UK HSE CRD — Micro-organisms Environmental Fate & Behaviour",
        "https://www.hse.gov.uk/pesticides/data-requirements-handbook/fate/microorganisms-as-ppps.htm"
    ),
    "US_40CFR158_SubpartV_microbial.xml": (
        "US_40CFR158_V", "US", "US EPA 40 CFR Part 158 Subpart V — Microbial Pesticides",
        "https://www.ecfr.gov/current/title-40/chapter-I/subchapter-E/part-158/subpart-V"
    ),
}

DOMAIN_KEYWORDS = [
    ("Definitions & Waivers", ["waiver", "reasoned case", "scientific justification", "definition", "biocontrol", "omnibus", "part a", "part b", "low-risk", "low risk", "purified"]),
    ("Metabolites & Toxins", ["metabolite", "toxin", "mycotoxin", "secondary metabolite", "antimicrobial metabolite"]),
    ("Human Health & AMR", ["antimicrobial resistance", "amr", "pathogenicity", "infectivity", "sensitisation", "mammalian", "toxicology", "human health", "qps", "acute oral", "pulmonary"]),
    ("Environmental Fate", ["environmental fate", "persistence", "soil", "groundwater", "surface water", "air", "volatil", "mobility", "background level"]),
    ("Ecotoxicology", ["ecotoxicolog", "non-target", "nontarget", "honeybee", "pollinator", "aquatic", "birds", "earthworm", "arthropod"]),
    ("Residues", ["residue", "mrl", "dietary", "consumer exposure", "viable count", "pre-harvest"]),
    ("Identity & Biology", ["taxonomy", "strain", "culture collection", "genome", "biological properties", "mode of action", "product analysis", "identity"]),
    ("Efficacy", ["efficacy", "product performance", "minimum effective dose", "resistance management", "phytotoxicity"]),
]

OJ_HEADER_RE = re.compile(
    r"^(L\s+\d+/\d+|EN\s+Official Journal of the European Union|\d{1,2}\.\d{1,2}\.\d{4}|Official Journal of the European Union)$",
    re.IGNORECASE,
)
SECTION_RE = re.compile(
    r"^(PART\s+[AB]\b.*|SECTION\s+\d+.*|CHAPTER\s+[IVX\d]+.*|ANNEX\s+[IVX\d]+.*|Article\s+\d+.*|\d+(?:\.\d+){1,3}\.?\s+[A-Z].*)$"
)


def classify_domain(section_ref: str, text: str) -> str:
    haystack = f"{section_ref} {text}".lower()
    best_domain, best_hits = "General", 0
    for domain, kws in DOMAIN_KEYWORDS:
        hits = sum(1 for kw in kws if kw in haystack)
        if hits > best_hits:
            best_domain, best_hits = domain, hits
    return best_domain


def split_blocks_to_clauses(blocks: list[tuple[str, str, str]], doc_id: str, jur: str, title: str, url: str) -> list[dict]:
    """Group (section_ref, loc, text) blocks into clean 200-1500 char clauses."""
    clauses = []
    buf_sec, buf_loc, buf_parts = "", "", []

    def flush():
        nonlocal buf_parts
        joined = re.sub(r"\s+", " ", " ".join(buf_parts)).strip()
        if len(joined) >= 100:
            clauses.append({
                "clause_id": f"{doc_id}::C{len(clauses)+1:04d}",
                "doc_id": doc_id,
                "jurisdiction": jur,
                "source_title": title,
                "source_url": url,
                "section_ref": buf_sec[:180] or "General",
                "domain": classify_domain(buf_sec, joined),
                "page_or_loc": buf_loc,
                "text": joined,
                "char_len": len(joined),
            })
        buf_parts = []

    for sec, loc, text in blocks:
        clean = re.sub(r"\s+", " ", text).strip()
        if len(clean) < 25:
            continue
        cur_len = sum(len(p) for p in buf_parts)
        if buf_parts and (sec != buf_sec or cur_len + len(clean) > 1400):
            flush()
        if not buf_parts:
            buf_sec, buf_loc = sec, loc
        # Hard split extra-long paragraphs cleanly on sentence boundaries
        while len(clean) > 1500:
            cut = clean.rfind(". ", 800, 1500)
            cut = cut + 1 if cut != -1 else 1400
            buf_parts.append(clean[:cut].strip())
            flush()
            buf_sec, buf_loc = sec, loc
            clean = clean[cut:].strip()
        if clean:
            buf_parts.append(clean)
    flush()
    return clauses


def parse_pdf(path: Path) -> list[dict]:
    doc_id, jur, title, url = DOC_META[path.name]
    blocks, current_sec = [], "Preamble / Overview"
    with pymupdf.open(path) as pdf:
        for page_idx, page in enumerate(pdf, start=1):
            lines = [ln.strip() for ln in page.get_text("text").splitlines() if ln.strip()]
            para = []
            for ln in lines:
                if OJ_HEADER_RE.match(ln) or (ln.isdigit() and len(ln) <= 3):
                    continue
                if SECTION_RE.match(ln) and len(ln) <= 140:
                    if para:
                        blocks.append((current_sec, f"p.{page_idx}", " ".join(para)))
                        para = []
                    current_sec = ln
                else:
                    para.append(ln)
            if para:
                blocks.append((current_sec, f"p.{page_idx}", " ".join(para)))
    return split_blocks_to_clauses(blocks, doc_id, jur, title, url)


def parse_hse_html(path: Path) -> list[dict]:
    doc_id, jur, title, url = DOC_META[path.name]
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="ignore"), "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
        tag.decompose()
    main = soup.find("main") or soup.find(id="contentContainer") or soup.body
    blocks, current_sec = [], title
    for el in main.find_all(["h1", "h2", "h3", "h4", "p", "li", "table"]):
        if el.name in ("h1", "h2", "h3", "h4"):
            heading = el.get_text(" ", strip=True)
            if heading:
                current_sec = heading
        elif el.name == "table":
            rows = [" | ".join(c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])) for tr in el.find_all("tr")]
            table_txt = " ; ".join(r for r in rows if r.strip())
            if table_txt:
                blocks.append((current_sec, "HSE-Table", table_txt))
        elif el.find_parent("table") is None:
            txt = el.get_text(" ", strip=True)
            if txt:
                blocks.append((current_sec, "HSE-Web", txt))
    return split_blocks_to_clauses(blocks, doc_id, jur, title, url)


def parse_ecfr_xml(path: Path) -> list[dict]:
    doc_id, jur, title, url = DOC_META[path.name]
    root = ET.parse(path).getroot()
    blocks = []
    sections = root.findall(".//DIV8")
    for sec_el in sections:
        sec_num = sec_el.attrib.get("N", "")
        head = sec_el.findtext("HEAD", default=sec_num).strip()
        sec_label = f"40 CFR {head}" if not head.startswith("40 CFR") else head
        for child in sec_el:
            tag = child.tag.upper()
            if tag == "HEAD":
                continue
            if tag == "DIV":
                for row in child.findall(".//TR"):
                    cells = [" ".join(c.itertext()).strip() for c in row]
                    row_txt = " | ".join(re.sub(r"\s+", " ", c) for c in cells if c)
                    if row_txt:
                        blocks.append((sec_label, sec_num or "Subpart V", row_txt))
            else:
                txt = re.sub(r"\s+", " ", " ".join(child.itertext())).strip()
                if txt:
                    blocks.append((sec_label, sec_num or "Subpart V", txt))
    return split_blocks_to_clauses(blocks, doc_id, jur, title, url)


def load_efsa_qps(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name="QPS List", header=1)
    df.columns = [
        "micro_group", "micro_subgroup", "family", "genus", "species",
        "synonyms", "qualification_1", "qualification_2", "qualification_3"
    ][: len(df.columns)]
    for col in df.columns:
        df[col] = df[col].fillna("").astype(str).str.strip()
    df = df[df["genus"] != ""].copy()
    df["scientific_name"] = (df["genus"] + " " + df["species"]).str.strip()
    df["qps_status"] = "QPS Recommended (EFSA 2026)"
    df["has_qualifications"] = (
        (df["qualification_1"] != "") | (df["qualification_2"] != "") | (df["qualification_3"] != "")
    )
    return df.reset_index(drop=True)


def main():
    print("=== BioReg Twin: Stage 2 Parsing & DuckDB Build ===\n")
    all_clauses = []
    for path in sorted(RAW_DIR.rglob("*")):
        if not path.is_file() or path.name not in DOC_META:
            continue
        if path.suffix.lower() == ".pdf":
            c = parse_pdf(path)
        elif path.suffix.lower() == ".html":
            c = parse_hse_html(path)
        elif path.suffix.lower() == ".xml":
            c = parse_ecfr_xml(path)
        else:
            continue
        print(f"[PARSED] {path.name:<46} -> {len(c):4d} clauses")
        all_clauses.extend(c)

    df_clauses = pd.DataFrame(all_clauses)
    df_qps = load_efsa_qps(RAW_DIR / "structured" / "EFSA_QPS_2026.xlsx")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    con.execute("CREATE OR REPLACE TABLE regulatory_clauses AS SELECT * FROM df_clauses")
    con.execute("CREATE OR REPLACE TABLE efsa_qps AS SELECT * FROM df_qps")

    print("\n--- DuckDB Verification Summary ---")
    print(con.execute("""
        SELECT jurisdiction, COUNT(*) AS clauses, ROUND(AVG(char_len)) AS avg_chars
        FROM regulatory_clauses
        GROUP BY jurisdiction
        ORDER BY clauses DESC
    """).df().to_string(index=False))

    print(f"\nTotal Legal Clauses : {len(df_clauses):,}")
    print(f"Total EFSA QPS Rows : {len(df_qps):,}")
    print(f"Database Size       : {DB_PATH.stat().st_size / 1024:.1f} KB ({DB_PATH})")

    print("\n--- Spot-Check Samples (1 per jurisdiction) ---")
    for jur in ["EU", "UK", "US"]:
        row = df_clauses[df_clauses["jurisdiction"] == jur].iloc[min(5, len(df_clauses[df_clauses["jurisdiction"] == jur]) - 1)]
        print(f"[{jur}] {row['clause_id']} | {row['section_ref']} ({row['page_or_loc']})")
        print(f"     {row['text'][:160]}...\n")
    con.close()


if __name__ == "__main__":
    main()