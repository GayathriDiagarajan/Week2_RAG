"""Generate a filled copy of the RAG Framework overview as a .docx."""
from pathlib import Path
from docx import Document
from docx.shared import Pt

OUT = Path(r"C:\Users\a823415\OneDrive - ATOS\2026\Study\VC\week 2\Submit\Overview_filled.docx")

ONE_LINER = (
    "My RAG app helps QA engineers generate new, executable test cases (it generates, "
    "it does not just answer) from ~308 historic test cases across two domains "
    "(Salesforce Lead Management + Zurich Commercial Property Owners insurance) plus "
    "requirement/reference docs, in a Streamlit chat, grounding every generated step on "
    "hybrid (dense + sparse) reranked retrieval — measured at retrieval hit@3 = 100% / "
    "hit@1 = 82% (hybrid+rerank), and refusing when top rerank relevance < 0.15."
)

RULES = [
    ("Name the corpus specifically",
     "~308 historic test cases: 115 Salesforce Lead Management (Salesforce_testrepository.xlsx) + "
     "193 Zurich Commercial Property Owners insurance (BPTR 'Generic Test Cases'), plus requirement / "
     "functional-flow / test-data / locator docs. English. Source of truth = the QA team's Excel "
     "test repositories; ~311 clean markdown docs after prep (one test case per doc)."),
    ("Faithfulness, not just relevance",
     "Faithfulness is enforced structurally: the LLM is instructed to ground ONLY on retrieved cases "
     "and to return empty + a note if context does not cover the request; a hard refusal fires when "
     "the cross-encoder's top relevance < 0.15 (no LLM call, no fabrication). Target: ≥90% of generated "
     "steps traceable to a retrieved case. Retrieval relevance measured: hit@3 = 100%, hit@1 = 82% (hybrid+rerank)."),
    ("Latency is a first-class constraint",
     "Target ≤ ~12s end-to-end per generation: retrieval (embed + dense + sparse + RRF + Cohere rerank) "
     "≈ 1–3s, generation (Nebius Llama-3.3-70B) ≈ 5–9s. top-k kept small (6) so we do not over-retrieve."),
]

FIELDS = [
    ("Use case",
     "A QA engineer types a one-line requirement in the 'Test Design - RAG' Streamlit chat and gets a full, "
     "executable test case (header + numbered Step / Expected Result table) in the team's house style, "
     "downloadable as .xlsx in the repository's exact column layout. Surface: Streamlit chat (calls n8n webhooks)."),
    ("Corpus",
     "~308 historic test cases in two domains — Salesforce Lead Management (115) and Zurich Commercial "
     "Property Owners insurance (193) — plus requirement/reference docs. Formats: .xlsx + .docx. Language: English. "
     "Owner: QA team's Excel test repositories (source of truth)."),
    ("Ingestion + cleaning",
     "prep_knowledge_base.py parses the .xlsx/.docx, groups rows into ONE coherent doc per test case "
     "(scenario header + ordered steps table), strips markup, decodes HTML entities, escapes table pipes, "
     "and tags a docType (testcase/requirement/reference) from the filename."),
    ("Ingestion + freshness",
     "Batch / on-demand: re-run prep + the n8n dense-ingest workflow + ingest_sparse.py when the source "
     "repositories change (per sprint/release — they change infrequently). A re-ingest fully refreshes both "
     "Pinecone indexes; no live streaming SLA needed for a test-design corpus."),
    ("Chunking + embedding",
     "Document-level chunking: one test case = one chunk (the unit of retrieval), with a recursive splitter "
     "fallback (chunkSize 1800 / overlap 150) so long cases stay whole or split cleanly. Dense: Cohere "
     "embed-english-v3.0 (1024-dim; search_document for docs, search_query for queries). Chosen because test "
     "cases are short, self-contained and jargon-dense — keeping each case intact maximises coherent retrieval, "
     "and 1024-dim v3 matches corpus size + budget."),
    ("Retrieve",
     "Pinecone, two serverless indexes: dense (testcases, cosine, 1024) + sparse (testcases-sparse, integrated "
     "pinecone-sparse-english-v0). HYBRID: dense top-30 + sparse top-30 → Reciprocal Rank Fusion (k=60) → "
     "Cohere rerank-v3.5 → top-6 (cascading retrieval). Optional docType metadata filter; refusal if top "
     "rerank relevance < 0.15. Retrieval is a single reusable n8n service consumed by every workflow."),
    ("Generation",
     "LLM: Nebius Token Factory (OpenAI-compatible) meta-llama/Llama-3.3-70B-Instruct (temperature 0.2), "
     "run via an n8n AI Agent with window-buffer memory (8 turns) for multi-turn refinement. The prompt grounds "
     "ONLY on the retrieved cases, reuses the house-style phrasing, and returns strict JSON (a testCases schema "
     "with numbered Step/Expected rows). Output is rendered as a table and exported to .xlsx in the repository's "
     "exact layout. A deterministic refusal gate runs BEFORE the LLM (no call when top rerank relevance < 0.15), "
     "so the system says 'no relevant historic test cases found' instead of fabricating."),
    ("Evaluation",
     "Offline eval harness (eval_set.json — labeled queries across both domains) measures retrieval at every "
     "stage: dense / sparse / hybrid (RRF) / hybrid+rerank, with hit@1/@3/@5, MRR, and a hit@1-by-query-type "
     "breakdown (normal / semantic / keyword). Headline: vs a dense-only baseline, hybrid+rerank lifted hit@1 "
     "55% → 82% and MRR 0.64 → 0.82, with exact-term/ID queries going 25% → 100%. Faithfulness is enforced by "
     "grounding + the refusal gate."),
]

TIPS = [
    "Chunk size + embedding matched: one short, self-contained test case per chunk on Cohere v3 (1024-dim) "
    "— no wasted capacity, no signal loss across cases.",
    "Hybrid + rerank implemented (dense + sparse + RRF + Cohere rerank). Evidence: vs a dense-only baseline, "
    "hybrid+rerank lifted hit@1 from 55% → 82% and MRR 0.64 → 0.82; on exact-term/ID queries dense was 25% "
    "but hybrid+rerank 100%. (We also observed RRF can de-rank single-retriever hits — a known fusion tradeoff.)",
    "Refusal designed first: a deterministic IF gate returns 'No relevant historic test cases found' (no LLM call) "
    "when top rerank relevance < 0.15 — e.g. 'book a flight' is refused instead of hallucinated.",
]


WHY = [
    ("Free / near-zero to run",
     "Cohere free trial (embeddings + reranker) + Pinecone Starter (dense + sparse serverless) + Nebius Token "
     "Factory trial for the LLM + self-hosted n8n + Streamlit ≈ $0 for learning. No OpenAI billing required."),
    ("Model- and provider-agnostic",
     "Every model sits behind an n8n node + credential. Swapping the LLM (Nebius → OpenAI / Claude) is one node's "
     "base-URL + key; embeddings/reranker swap the same way. We literally migrated OpenAI → Cohere → Nebius "
     "mid-build with no re-engineering."),
    ("Scalable with zero architecture change",
     "Adding documents or a whole new domain = drop files → run the ingestion pipeline (prep + dense ingest + "
     "sparse ingest). Proven: we added a second domain (insurance, +193 cases) without touching any workflow. "
     "docType metadata flows through for filtering."),
    ("Grounded + refusal-first (no silent hallucination)",
     "Generation is grounded only on retrieved cases, and a deterministic gate refuses when top rerank relevance "
     "< 0.15 (no LLM call) — e.g. 'book a flight' is refused, not fabricated. The 'I don't know' path was designed "
     "before the happy path."),
    ("Provenance built in",
     "Every answer returns the exact source docs it was grounded on, with dense / sparse / rerank scores, shown in "
     "the UI's 'grounding used' panel; generated cases inherit module/domain from the retrieved cases — so outputs "
     "are traceable, not opaque."),
    ("Measured, not vibes",
     "A labeled eval set quantifies retrieval across dense / sparse / hybrid / rerank (hit@k, MRR). Result: vs a "
     "dense-only baseline, hybrid + rerank lifted hit@1 55% → 82% and MRR 0.64 → 0.82, with exact-term/ID queries "
     "going 25% → 100%. Most RAG demos cannot show this."),
]


def main() -> None:
    doc = Document()
    doc.add_heading("Part 1: The RAG Framework — Test Design RAG", 0)

    doc.add_heading("The Primer: one-liner", level=1)
    p = doc.add_paragraph()
    r = p.add_run(ONE_LINER)
    r.bold = True

    doc.add_heading("Three rules for the one-liner", level=2)
    for title, body in RULES:
        para = doc.add_paragraph(style="List Bullet")
        para.add_run(title + ": ").bold = True
        para.add_run(body)

    doc.add_heading("The Framework", level=1)
    table = doc.add_table(rows=1, cols=2)
    table.style = "Light Grid Accent 1"
    hdr = table.rows[0].cells
    hdr[0].paragraphs[0].add_run("Field").bold = True
    hdr[1].paragraphs[0].add_run("Fill in").bold = True
    for field, val in FIELDS:
        row = table.add_row().cells
        row[0].paragraphs[0].add_run(field).bold = True
        row[1].text = val

    doc.add_heading("Tips — how this build addresses them", level=1)
    for t in TIPS:
        doc.add_paragraph(t, style="List Bullet")

    doc.add_heading("Why this architecture wins for this project", level=1)
    for title, body in WHY:
        para = doc.add_paragraph(style="List Bullet")
        para.add_run(title + ": ").bold = True
        para.add_run(body)

    doc.save(OUT)
    print(f"Saved: {OUT}")


if __name__ == "__main__":
    main()
