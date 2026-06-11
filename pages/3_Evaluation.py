"""
Evaluation — measure retrieval quality on a labeled query set, across 4 stages.

For each query in eval_set.json (with a known "expected" source), we run the
RAG Lab (which calls the shared hybrid retriever) and find at what rank the
expected document appears in EACH stage: dense, sparse, hybrid (RRF), and
hybrid+rerank. Then we report hit@k and MRR per stage — so you can prove which
retrieval strategy actually helps.

  - hit@k : fraction of queries where the expected doc is in the top-k.
  - MRR   : mean reciprocal rank (1/rank; 0 if not found).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

LAB_URL = os.getenv("N8N_RAGLAB_WEBHOOK_URL", "http://localhost:5678/webhook/rag-lab")
EVAL_FILE = Path(__file__).resolve().parent.parent / "eval_set.json"

STAGES = [
    ("Dense", "dense"),
    ("Sparse", "sparse"),
    ("Hybrid (RRF)", "fused"),
    ("Hybrid+Rerank", "reranked"),
]

st.set_page_config(page_title="Evaluation", page_icon="📊", layout="wide")
st.title("📊 Evaluation — which retrieval strategy actually works?")
st.caption("Labeled query set → hit@k + MRR for dense vs sparse vs hybrid vs hybrid+rerank.")


def rank_of(order: list[dict], expected: list[str]):
    exp = [e.lower() for e in expected]
    for row in order:
        src = str(row.get("source", "")).lower()
        if any(e in src for e in exp):
            return row.get("rank") or row.get("fusedRank")
    return None


def hit_at(rank, k: int) -> int:
    return 1 if (rank is not None and rank <= k) else 0


def mrr(rank) -> float:
    return (1.0 / rank) if rank else 0.0


if not EVAL_FILE.exists():
    st.error(f"eval_set.json not found at {EVAL_FILE}.")
    st.stop()

eval_set = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
st.caption(f"Loaded **{len(eval_set)}** labeled queries from `eval_set.json` (edit it to add your own gold labels).")
top_n = st.slider("Retrieve top-N per query", 5, 20, 10)

if st.button("▶ Run evaluation", type="primary"):
    # rows[query] = {stage_key: rank}
    per_query = []
    bar = st.progress(0.0, text="Running…")
    try:
        for i, item in enumerate(eval_set):
            data = requests.post(LAB_URL, json={"query": item["query"], "topN": top_n}, timeout=120).json()
            if isinstance(data, list):
                data = data[0] if data else {}
            row = {"domain": item.get("domain", ""), "type": item.get("type", ""), "query": item["query"]}
            for _, key in STAGES:
                row[key] = rank_of(data.get(key, []) or [], item["expected"])
            per_query.append(row)
            bar.progress((i + 1) / len(eval_set), text=f"{i + 1}/{len(eval_set)}")
    except requests.exceptions.RequestException as e:
        st.error(f"Could not reach RAG Lab at `{LAB_URL}`. Is `3_rag_lab.json` (+ `0_retriever.json`) published?\n\n`{e}`")
        st.stop()
    bar.empty()

    n = len(per_query) or 1

    # ---- summary: stage x metric ----------------------------------------
    summary = []
    for label, key in STAGES:
        ranks = [r[key] for r in per_query]
        summary.append(
            {
                "stage": label,
                "hit@1": f"{sum(hit_at(x, 1) for x in ranks) / n:.0%}",
                "hit@3": f"{sum(hit_at(x, 3) for x in ranks) / n:.0%}",
                "hit@5": f"{sum(hit_at(x, 5) for x in ranks) / n:.0%}",
                "MRR": f"{sum(mrr(x) for x in ranks) / n:.3f}",
            }
        )
    st.subheader("Summary by stage")
    st.dataframe(pd.DataFrame(summary), use_container_width=True, hide_index=True)
    st.caption(
        "Read down the column: each stage should match or beat the one above it. "
        "Hybrid usually beats either single retriever; reranking sharpens hit@1 / MRR."
    )

    # ---- hit@1 by query type (the case for hybrid) -----------------------
    types = [t for t in dict.fromkeys(r["type"] for r in per_query) if t]
    if types:
        bytype = []
        for t in types:
            sub = [r for r in per_query if r["type"] == t]
            nt = len(sub) or 1
            entry = {"query type": t, "n": len(sub)}
            for label, key in STAGES:
                entry[label] = f"{sum(hit_at(r[key], 1) for r in sub) / nt:.0%}"
            bytype.append(entry)
        st.subheader("hit@1 by query type — why hybrid")
        st.dataframe(pd.DataFrame(bytype), use_container_width=True, hide_index=True)
        st.caption(
            "Sparse should drop on *semantic* (paraphrase) queries; Dense should drop on *keyword* (exact-term/ID) "
            "queries. Hybrid stays high on both — that is the whole point of combining them."
        )

    # ---- per-query ------------------------------------------------------
    st.subheader("Per-query rank of the expected document")
    disp = []
    for r in per_query:
        d = {"type": r["type"], "query": r["query"]}
        for label, key in STAGES:
            d[label] = r[key] if r[key] else "miss"
        disp.append(d)
    st.dataframe(pd.DataFrame(disp), use_container_width=True, hide_index=True)
    st.caption("Numbers = rank of the correct doc in that stage (1 is best). `miss` = not in top-N.")
