"""
Ingestion — the one-time indexing pipeline.

Shows how raw documents become searchable vectors:
  chunk  ->  embed (Cohere)  ->  store (Pinecone)
plus live stats of the local knowledge base that gets ingested.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import streamlit as st

KB_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"

st.set_page_config(page_title="Ingestion", page_icon="📥", layout="wide")
st.title("📥 Ingestion — Indexing pipeline")
st.caption("Runs once (re-run only when your documents change). n8n workflow: `1_ingest_pinecone.json`.")

st.markdown(
    """
```
your .docx / .xlsx
      │  prep_knowledge_base.py
      ▼
knowledge_base/*.md   →  chunk (Recursive splitter)  →  embed (Cohere)  →  store (Pinecone)
   one doc per             chunkSize 1800                embed-english-v3.0     index: testcases
   test case               overlap 150                  1024-dim               metric: cosine
```
"""
)

# --------------------------------------------------------------------------- #
# Live knowledge-base stats
# --------------------------------------------------------------------------- #
st.subheader("Knowledge base (what gets ingested)")

if not KB_DIR.exists():
    st.error(f"`knowledge_base/` not found at {KB_DIR}. Run `python prep_knowledge_base.py` first.")
    st.stop()

files = sorted(KB_DIR.glob("*.md"))
# docType is the filename prefix before the first underscore (testcase / requirement / reference)
types = Counter(f.name.split("_")[0] for f in files)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total documents", len(files))
c2.metric("Test cases", types.get("testcase", 0))
c3.metric("Requirements", types.get("requirement", 0))
c4.metric("Reference", types.get("reference", 0))

st.caption(
    "Each document is embedded with a `docType` metadata tag (the filename prefix), "
    "which is what the **Metadata Filter** on the Retrieval tab filters on."
)

# --------------------------------------------------------------------------- #
# Document preview
# --------------------------------------------------------------------------- #
st.subheader("Preview a document")
st.caption("This is exactly the text that gets chunked + embedded — one coherent test case per file.")

names = [f.name for f in files]
default = next((i for i, n in enumerate(names) if n.startswith("testcase_tc-2")), 0)
choice = st.selectbox("Document", names, index=default if names else 0)
if choice:
    st.markdown((KB_DIR / choice).read_text(encoding="utf-8"))

st.divider()
st.info(
    "To re-ingest after changing data: re-run `prep_knowledge_base.py`, copy the files into "
    "n8n's allowed folder (`.n8n-files/knowledge_base`), then **Execute** workflow 1. "
    "Use the **Pinecone Explorer** workflow (`4_pinecone_explorer.json`) to confirm the live vector count."
)
