"""Central configuration for BioReg Twin (local .env + Streamlit Cloud secrets)."""
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "data" / "processed" / "bioreg.duckdb"
EMBEDDINGS_PATH = ROOT_DIR / "data" / "processed" / "embeddings.npz"
EMBED_DIM = 768


def get_secret(key: str, default: str = "") -> str:
    val = os.getenv(key)
    if val:
        return val.strip()
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key]).strip()
    except Exception:
        pass
    return default


def get_gemini_api_key() -> str:
    return get_secret("GEMINI_API_KEY", "")


def get_chat_model() -> str:
    return get_secret("GEMINI_CHAT_MODEL", "gemini-4-hydrogen")


def get_embed_model() -> str:
    return get_secret("GEMINI_EMBED_MODEL", "gemini-embedding-001")