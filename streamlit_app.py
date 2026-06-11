"""
Test Design - RAG  (home page)

A chat UI that generates Salesforce test cases. Each request flows through the
n8n pipeline: embed -> Pinecone cosine search (+ optional metadata filter) ->
Cohere rerank -> LLM generation. So the test design is grounded on the SAME
reranked + filtered retrieval you can explore on the Retrieval tab.

Run:
  python -m streamlit run streamlit_app.py
"""

from __future__ import annotations

import io
import os
import uuid

import requests
import streamlit as st
from dotenv import load_dotenv
from openpyxl import Workbook

load_dotenv()

WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "http://localhost:5678/webhook/testcase-chat")
AUTH_HEADER_NAME = os.getenv("N8N_AUTH_HEADER_NAME", "").strip()
AUTH_HEADER_VALUE = os.getenv("N8N_AUTH_HEADER_VALUE", "").strip()

st.set_page_config(page_title="Test Design - RAG", page_icon="🧪", layout="wide")

# --------------------------------------------------------------------------- #
# Session state
# --------------------------------------------------------------------------- #
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []  # list of {role, content, meta}


def call_n8n(query: str, doc_type: str | None) -> dict:
    """POST the query (+ optional metadata filter) to n8n and return parsed JSON."""
    headers = {"Content-Type": "application/json"}
    if AUTH_HEADER_NAME and AUTH_HEADER_VALUE:
        headers[AUTH_HEADER_NAME] = AUTH_HEADER_VALUE
    payload = {"query": query, "sessionId": st.session_state.session_id}
    if doc_type:  # only send when a real filter is chosen
        payload["docType"] = doc_type
    resp = requests.post(WEBHOOK_URL, json=payload, headers=headers, timeout=180)
    resp.raise_for_status()
    try:
        data = resp.json()
    except ValueError:
        return {"answer": resp.text, "retrieval": [], "confidence": {}, "failureAnalysis": ""}
    if isinstance(data, list):
        data = data[0] if data else {}
    return data


REPO_COLUMNS = [
    "Requirement ID",
    "test_case_id",
    "test_scenario",
    "Test Step",
    "Expected Result",
    "module",
    "Domain",
]


def build_xlsx(test_cases: list[dict]) -> bytes:
    """Flatten structured test cases into the repository's column layout."""
    wb = Workbook()
    ws = wb.active
    ws.title = "TestCases"
    ws.append(REPO_COLUMNS)
    for tc in test_cases:
        for i, step in enumerate(tc.get("steps") or []):
            ws.append(
                [
                    tc.get("requirementId", "") if i == 0 else "",
                    tc.get("testCaseId", "") if i == 0 else "",
                    tc.get("scenario", "") if i == 0 else "",
                    step.get("step", ""),
                    step.get("expected", ""),
                    tc.get("module", ""),
                    tc.get("domain", ""),
                ]
            )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def render_download(test_cases: list[dict], key: str) -> None:
    if not test_cases:
        return
    st.download_button(
        f"⬇️ Download {len(test_cases)} test case(s) as .xlsx",
        data=build_xlsx(test_cases),
        file_name="generated_test_cases.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"dl_{key}",
        use_container_width=True,
    )


def render_retrieval(meta: dict) -> None:
    """Show the reranked, optionally-filtered grounding + quality scores."""
    conf = meta.get("confidence", {}) or {}
    retrieval = meta.get("retrieval", []) or []
    refused = meta.get("refused", False)
    weak = conf.get("weakGrounding", False)
    top = conf.get("topScore")
    avg = conf.get("avgScore")
    rer = conf.get("topRerankScore")
    flt = meta.get("filter")

    badge = "🚫 Refused (no relevant context)" if refused else ("🔴 Weak grounding" if weak else "🟢 Well grounded")
    with st.expander(f"🔎 Retrieval quality — {badge}", expanded=weak or refused):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Top cosine", f"{top:.3f}" if isinstance(top, (int, float)) else "—")
        c2.metric("Avg cosine", f"{avg:.3f}" if isinstance(avg, (int, float)) else "—")
        c3.metric("Top rerank", f"{rer:.3f}" if isinstance(rer, (int, float)) else "—")
        c4.metric("Metadata filter", flt or "none")

        fa = meta.get("failureAnalysis")
        if fa:
            (st.warning if weak else st.success)(fa)

        if retrieval:
            st.caption("Grounding used (hybrid: dense + sparse → RRF → rerank → top 6):")
            st.dataframe(
                [
                    {
                        "Rank": r.get("rank"),
                        "Rerank": r.get("rerankScore"),
                        "dense#": r.get("denseRank"),
                        "sparse#": r.get("sparseRank"),
                        "docType": r.get("docType"),
                        "Source": r.get("source"),
                        "Snippet": r.get("snippet"),
                    }
                    for r in retrieval
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No documents retrieved. Did you run the ingest workflow / is the index populated?")


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
FILTER_LABELS = {
    "All documents": None,
    "Test cases only": "testcase",
    "Requirements only": "requirement",
    "Reference only": "reference",
}

with st.sidebar:
    st.header("🧪 Test Design - RAG")
    st.caption("Generate Salesforce test cases grounded on your historic ones.")
    st.divider()
    filter_choice = st.selectbox(
        "Ground on (metadata filter)",
        list(FILTER_LABELS.keys()),
        index=0,
        help="Restricts the retrieval to one docType via a Pinecone metadata filter. "
        "'All documents' uses everything (test cases + requirements + reference).",
    )
    st.caption(f"Session: {st.session_state.session_id[:8]}…")
    if st.button("🔄 New chat session", use_container_width=True):
        st.session_state.session_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()
    st.divider()
    st.markdown(
        "**Try:**\n"
        "- Create a lead from the New button with all fields\n"
        "- Negative test: create a lead without a company\n"
        "- Edit an existing lead's industry\n"
        "- Delete a campaign for a lead"
    )
    st.divider()
    st.caption(
        "Pipeline: embed → Pinecone cosine (+filter) → Cohere rerank → LLM. "
        "Explore the retrieval on the **Retrieval** tab."
    )

# --------------------------------------------------------------------------- #
# Main chat
# --------------------------------------------------------------------------- #
st.title("Test Design - RAG")
st.caption(
    "Type a one-liner. The system retrieves similar historic test cases "
    "(reranked, optionally filtered), then drafts new ones in your house style."
)

for idx, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg["role"] == "assistant" and msg.get("meta"):
            render_download(msg["meta"].get("testCases") or [], key=f"hist_{idx}")
            render_retrieval(msg["meta"])

prompt = st.chat_input("e.g. Create a lead from the Leads tab with industry = Communications")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Retrieving (cosine → rerank) and generating…"):
            try:
                data = call_n8n(prompt, FILTER_LABELS[filter_choice])
                answer = data.get("answer") or "_(no answer returned)_"
                st.markdown(answer)
                render_download(data.get("testCases") or [], key=f"live_{len(st.session_state.messages)}")
                render_retrieval(data)
                st.session_state.messages.append(
                    {"role": "assistant", "content": answer, "meta": data}
                )
            except requests.exceptions.RequestException as e:
                err = (
                    f"⚠️ Could not reach n8n at `{WEBHOOK_URL}`.\n\n"
                    f"Make sure workflow **2** is **Published**, then check `.env`.\n\n"
                    f"Details: `{e}`"
                )
                st.error(err)
                st.session_state.messages.append(
                    {"role": "assistant", "content": err, "meta": None}
                )
