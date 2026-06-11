"""
Retrieval — explore the hybrid retrieval that powers Test Design.

Two sub-tabs:
  1. Dense vs Sparse vs Hybrid  (n8n: 3_rag_lab.json -> 0_retriever.json)
  2. Metadata Filter            (n8n: 5_metadata_filter_demo.json)

These are the SAME mechanics Test Design uses to ground generation.
"""

from __future__ import annotations

import os

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

LAB_URL = os.getenv("N8N_RAGLAB_WEBHOOK_URL", "http://localhost:5678/webhook/rag-lab")
FILTER_URL = os.getenv("N8N_FILTER_WEBHOOK_URL", "http://localhost:5678/webhook/rag-filter")

st.set_page_config(page_title="Retrieval", page_icon="🔎", layout="wide")
st.title("🔎 Retrieval — the hybrid engine behind Test Design")
st.caption("Dense (semantic) + Sparse (keyword) → RRF fusion → Cohere rerank. Same pipeline Test Design grounds on.")


def post(url: str, payload: dict) -> dict:
    resp = requests.post(url, json=payload, timeout=120)
    resp.raise_for_status()
    data = resp.json()
    return (data[0] if data else {}) if isinstance(data, list) else data


tab_hybrid, tab_filter = st.tabs(["① Dense vs Sparse vs Hybrid", "② Metadata Filter"])

# ===========================================================================
# Tab 1 — Dense vs Sparse vs Hybrid
# ===========================================================================
with tab_hybrid:
    st.subheader("One query, four retrieval stages")
    st.caption("See how each document is ranked by dense, by sparse, after RRF fusion, and after reranking.")
    q1 = st.text_input("Query", value="Create a lead without entering a company name", key="q_hyb")
    n1 = st.slider("top-N", 4, 20, 12, key="n_hyb")
    if st.button("Run retrieval", type="primary", key="go_hyb") and q1.strip():
        try:
            with st.spinner("Dense + sparse → RRF → rerank…"):
                data = post(LAB_URL, {"query": q1, "topN": n1})
        except requests.exceptions.RequestException as e:
            st.error(f"Could not reach RAG Lab at `{LAB_URL}`. Is `3_rag_lab.json` (and `0_retriever.json`) published?\n\n`{e}`")
            st.stop()

        p = data.get("params", {})
        cols = st.columns(5)
        cols[0].metric("Dense", p.get("embeddingModel", "—"))
        cols[1].metric("Sparse", p.get("sparseModel", "—"))
        cols[2].metric("Fusion", p.get("fusion", "—"))
        cols[3].metric("Reranker", p.get("reranker", "—"))
        cols[4].metric("top-N", p.get("topN", "—"))

        reranked = data.get("reranked", []) or []
        if reranked:
            st.markdown("##### Final order (after rerank) — and how each stage ranked it")
            st.dataframe(
                [
                    {
                        "final": r.get("rank"),
                        "rerankScore": r.get("rerankScore"),
                        "dense#": r.get("denseRank"),
                        "sparse#": r.get("sparseRank"),
                        "fused#": r.get("fusedRank"),
                        "docType": r.get("docType"),
                        "source": r.get("source"),
                    }
                    for r in reranked
                ],
                use_container_width=True,
                hide_index=True,
            )
            st.caption(
                "A doc with a poor dense# but good sparse# (or vice-versa) that still ranks high = hybrid working: "
                "one method caught what the other missed."
            )

            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Dense (semantic) top-10**")
                dn = pd.DataFrame(data.get("dense", [])[:10])
                st.dataframe(dn[[c for c in ["rank", "score", "source"] if c in dn]], use_container_width=True, hide_index=True)
            with c2:
                st.markdown("**Sparse (keyword) top-10**")
                sp = pd.DataFrame(data.get("sparse", [])[:10])
                st.dataframe(sp[[c for c in ["rank", "score", "source"] if c in sp]], use_container_width=True, hide_index=True)
        else:
            st.warning("No results. Are both indexes populated (dense ingest + ingest_sparse.py)?")

# ===========================================================================
# Tab 2 — Metadata Filter
# ===========================================================================
with tab_filter:
    st.subheader("Metadata Filter — precision via filtering")
    st.caption("Same hybrid query, run with and without a Pinecone metadata filter `{\"docType\": {\"$eq\": ...}}`.")
    q2 = st.text_input("Query", value="What are the acceptance criteria and steps for creating a lead?", key="q_filt")
    dt = st.selectbox("Filter docType =", ["testcase", "requirement", "reference"], key="dt_filt")
    n2 = st.slider("top-K", 4, 20, 8, key="n_filt")
    if st.button("Run with & without filter", type="primary", key="go_filt") and q2.strip():
        try:
            with st.spinner("Hybrid retrieval (unfiltered) → (filtered)…"):
                data = post(FILTER_URL, {"query": q2, "topN": n2, "docType": dt})
        except requests.exceptions.RequestException as e:
            st.error(f"Could not reach filter workflow at `{FILTER_URL}`. Is `5_metadata_filter_demo.json` published?\n\n`{e}`")
            st.stop()

        counts = data.get("unfilteredCounts", {}) or {}
        if counts:
            st.markdown("##### What the unfiltered top-K contained")
            cs = st.columns(len(counts))
            for col, (k, v) in zip(cs, counts.items()):
                col.metric(k, v)

        def to_df(rows):
            df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=["rank", "score", "docType", "source", "snippet"])
            return df[[c for c in ["rank", "score", "docType", "source", "snippet"] if c in df]]

        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**🔓 Unfiltered (any docType)**")
            st.dataframe(to_df(data.get("unfiltered", [])), use_container_width=True, hide_index=True)
        with c2:
            st.markdown(f"**🧲 Filtered (docType = {dt})**")
            st.dataframe(to_df(data.get("filtered", [])), use_container_width=True, hide_index=True)
        st.caption("The filter removes other docTypes — higher precision for that category, lower recall overall.")
