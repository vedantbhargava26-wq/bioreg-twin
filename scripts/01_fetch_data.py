"""
Stage 1C: Automated Downloader for Official EU, UK, US, and EFSA Regulatory Data.
Run from project root: python scripts/01_fetch_data.py
"""
from pathlib import Path
import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

RAW_DIR = Path("data/raw")
TARGETS = [
    # EU Commission Regulations (Micro-organisms package)
    ("eu/EU_2022_1438_approval_criteria.pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32022R1438", 50_000),
    ("eu/EU_2022_1439_active_substance_data_req.pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32022R1439", 100_000),
    ("eu/EU_2022_1440_ppp_data_req.pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32022R1440", 100_000),
    ("eu/EU_2022_1441_uniform_principles.pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32022R1441", 100_000),
    # UK HSE Biopesticides, Definitions & Microbial Fate Guidance
    ("uk/HSE_biopesticides_overview.html",
     "https://www.hse.gov.uk/pesticides/active-substances/biopesticides.htm", 5_000),
    ("uk/HSE_active_substances_intro.html",
     "https://www.hse.gov.uk/pesticides/active-substances/intro.htm", 5_000),
    ("uk/HSE_microorganisms_env_fate.html",
     "https://www.hse.gov.uk/pesticides/data-requirements-handbook/fate/microorganisms-as-ppps.htm", 5_000),
]

ZENODO_QPS_RECORD_ID = "24346009"  # EFSA Updated QPS List (v27, Nov 18, 2026)


def download_file(rel_path: str, url: str, min_bytes: int) -> bool:
    dest = RAW_DIR / rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        r = requests.get(url, headers=HEADERS, timeout=60, allow_redirects=True)
        r.raise_for_status()
        if len(r.content) < min_bytes:
            print(f"[WARN] {rel_path}: only {len(r.content):,} bytes (expected >= {min_bytes:,}).")
            return False
        dest.write_bytes(r.content)
        print(f"[PASS] {rel_path} ({len(r.content)/1024:,.1f} KB)")
        return True
    except Exception as e:
        print(f"[FAIL] {rel_path} -> {e}")
        return False


def download_us_ecfr_subpart_v() -> bool:
    dest = RAW_DIR / "us/US_40CFR158_SubpartV_microbial.xml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        titles_r = requests.get("https://www.ecfr.gov/api/versioner/v1/titles.json", headers=HEADERS, timeout=30)
        titles_r.raise_for_status()
        title_40 = next(t for t in titles_r.json()["titles"] if t["number"] == 40)
        as_of_date = title_40["up_to_date_as_of"]

        xml_url = f"https://www.ecfr.gov/api/versioner/v1/full/{as_of_date}/title-40.xml?part=158&subpart=V"
        r = requests.get(xml_url, headers=HEADERS, timeout=60)
        r.raise_for_status()
        if len(r.content) < 20_000:
            print(f"[WARN] us/US_40CFR158_SubpartV_microbial.xml: only {len(r.content):,} bytes.")
            return False
        dest.write_bytes(r.content)
        print(f"[PASS] us/US_40CFR158_SubpartV_microbial.xml ({len(r.content)/1024:,.1f} KB, as of {as_of_date})")
        return True
    except Exception as e:
        print(f"[FAIL] US eCFR 40 CFR 158 Subpart V -> {e}")
        return False


def download_efsa_qps_from_zenodo() -> bool:
    api_url = f"https://zenodo.org/api/records/{ZENODO_QPS_RECORD_ID}"
    dest_dir = RAW_DIR / "structured"
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        meta = requests.get(api_url, headers=HEADERS, timeout=30)
        meta.raise_for_status()
        files = meta.json().get("files", [])
        excel_files = [f for f in files if f["key"].lower().endswith((".xlsx", ".xls", ".csv"))]
        if not excel_files:
            print(f"[FAIL] No Excel/CSV found in Zenodo record {ZENODO_QPS_RECORD_ID}.")
            return False
        target = excel_files[0]
        r = requests.get(target["links"]["self"], headers=HEADERS, timeout=60)
        r.raise_for_status()
        out_path = dest_dir / "EFSA_QPS_2026.xlsx"
        out_path.write_bytes(r.content)
        print(f"[PASS] structured/EFSA_QPS_2026.xlsx ({len(r.content)/1024:,.1f} KB)")
        return True
    except Exception as e:
        print(f"[FAIL] EFSA QPS Zenodo download -> {e}")
        return False


if __name__ == "__main__":
    print("=== BioReg Twin: Stage 1C Data Fetch ===\n")
    results = [download_file(path, url, min_b) for path, url, min_b in TARGETS]
    results.append(download_us_ecfr_subpart_v())
    results.append(download_efsa_qps_from_zenodo())

    passed = sum(results)
    total = len(results)
    print(f"\nSummary: {passed}/{total} official regulatory sources downloaded.")
    if passed < total:
        print("Any [FAIL]/[WARN] URLs can be pulled cleanly via Firecrawl as fallback.")