# Salesforce Test Case Generator — n8n RAG + Streamlit

Type a one-liner ("create a lead from the New button") into a chat UI. The system
retrieves your **historic test cases + requirement docs** from a vector store
(RAG) and an AI Agent drafts new test cases in your team's exact style — with
**retrieval-quality scores** and **failure analysis** shown alongside.

```
Streamlit chat  ──HTTP──▶  n8n Webhook ─▶ Pinecone (retrieve + scores) ─▶ AI Agent (gpt-4o) ─▶ response
   (this UI)                                       ▲
                                            OpenAI Embeddings
                                                   ▲
Ingest workflow:  your .docx/.xlsx ─▶ prep_knowledge_base.py ─▶ knowledge_base/*.md ─▶ Pinecone
```

**Stack:** Cohere (embeddings `embed-english-v3.0` + reranker) · OpenAI `gpt-4o` (generation) · Pinecone · n8n · Streamlit/uv.

---

## 0. What's in this folder

| File | Purpose |
| --- | --- |
| `prep_knowledge_base.py` | Converts your 4 source files into `knowledge_base/*.md` (one doc per test case). |
| `knowledge_base/` | Generated. This is what Pinecone ingests. |
| `n8n/1_ingest_pinecone.json` | n8n workflow: Read files → Data Loader → OpenAI Embeddings → Pinecone. |
| `n8n/2_generate_testcases.json` | n8n workflow: Webhook → Pinecone retrieve → AI Agent → respond. |
| `n8n/3_rag_lab.json` | **RAG learning** workflow: one query → cosine vs cosine+rerank, side by side. |
| `n8n/4_pinecone_explorer.json` | **RAG learning** workflow: raw Pinecone REST → index config + vector stats. |
| `n8n/5_metadata_filter_demo.json` | **RAG learning** workflow: filtered vs unfiltered retrieval (raw REST). |
| `streamlit_app.py` | The chat UI (home page). |
| `pages/1_RAG_Lab.py` | **RAG learning** Streamlit page driving `3_rag_lab.json`. |
| `pages/2_Metadata_Filter.py` | **RAG learning** Streamlit page driving `5_metadata_filter_demo.json`. |
| `RAG_GUIDE.md` | **Study guide:** every RAG concept mapped to its n8n node + experiments. |
| `.env.example` | Copy to `.env`; set the webhook URLs. |

> 📚 **Studying RAG?** Read [`RAG_GUIDE.md`](RAG_GUIDE.md) and jump to section 8 below.

---

## 1. One-time setup

### a) Python side (this project)
```powershell
# from this folder
python -m uv sync                     # creates .venv + installs deps
python -m uv run python prep_knowledge_base.py   # builds knowledge_base/
Copy-Item .env.example .env           # then edit .env if needed
```
> `uv` is installed here as a module, so commands are prefixed with `python -m uv`.
> If you put `uv` on your PATH you can just type `uv sync`, `uv run ...`.

### b) Pinecone index
1. Create a Pinecone account → **Create index**.
2. Name: **`testcases`**  ·  Dimension: **`1024`**  ·  Metric: **`cosine`**
   (1024 matches Cohere `embed-english-v3.0`.)
3. Copy your **Pinecone API key**.

### c) n8n credentials
In n8n → **Credentials → New**:
- **Cohere** → paste your Cohere API key (free trial key from dashboard.cohere.com). Used for embeddings + reranking.
- **Pinecone** → paste your Pinecone API key.
- **OpenAI** → paste your OpenAI API key (only the *generation* step in workflow 2 uses this; needs a funded account).

---

## 2. Import & run the INGEST workflow (load your test cases into Pinecone)

1. n8n → **Workflows → Import from File** → choose `n8n/1_ingest_pinecone.json`.
2. Click each highlighted node and pick the credential / value:
   - **Cohere Embeddings** → select your Cohere credential. Model: `embed-english-v3.0`.
   - **Pinecone (Insert)** → select your Pinecone credential + the `testcases` index.
   - **Read Knowledge Base Files** → confirm the path points at this folder's
     `knowledge_base/` (already set to the absolute path; fix it if you moved the folder).
3. Click **Execute Workflow**. It reads ~118 markdown files, embeds them, and
   upserts to Pinecone. Re-run any time you regenerate `knowledge_base/`.
   > Re-running inserts again. To avoid duplicates, either delete/recreate the
   > index, or set a Pinecone **namespace** and clear it first.

✅ Verify in the Pinecone console that the index now has vectors.

---

## 3. Import & run the GENERATE workflow (the chat brain)

1. n8n → **Import from File** → `n8n/2_generate_testcases.json`.
2. Set credentials on the highlighted nodes:
   - **OpenAI Chat Model** → OpenAI credential, model `gpt-4o` (the generation step; needs a funded OpenAI account — or swap for a free LLM, see note below).
   - **Cohere Embeddings** → Cohere credential, `embed-english-v3.0` (same as ingest!).
   - **Pinecone (Retrieve)** → Pinecone credential + `testcases` index.
   - **Structured Output Parser** → no credential; it forces the agent to return
     JSON (`testCases[]` with `steps`), which powers the **.xlsx download**.
3. Open the **Webhook** node → copy the **Production URL**
   (looks like `http://localhost:5678/webhook/testcase-chat`).
4. **Activate** the workflow (toggle top-right) so the production URL is live.
   - For quick testing instead, click **Test workflow** and use the **Test URL**
     (`/webhook-test/...`) — but it only accepts one call per click.

---

## 4. Run the chat UI

1. Put the webhook URL in `.env`:
   ```
   N8N_WEBHOOK_URL=http://localhost:5678/webhook/testcase-chat
   ```
2. Launch:
   ```powershell
   python -m uv run streamlit run streamlit_app.py
   ```
3. Browser opens at `http://localhost:8501`. Try:
   - *Create a lead from the New button with all fields filled*
   - *Negative test: create a lead without a company name*
   - *Edit an existing lead's industry to Communications*

Each answer shows the generated test case(s) **plus**:
- a **⬇️ Download .xlsx** button — exports the test cases in your repository's exact
  column layout (`Requirement ID | test_case_id | test_scenario | Test Step |
  Expected Result | module | Domain`), ready to drop into your test repository.
- a *Retrieval quality* panel: top/avg similarity, the historic cases used as
  grounding, and a 🔴/🟢 grounding verdict (failure analysis fires when the best
  match scores below 0.75).

---

## 5. How the RAG quality / failure analysis works

- The generate workflow retrieves the **top 6** historic test cases by cosine
  similarity (the **Pinecone (Retrieve)** node).
- A **Code node** computes `topScore`, `avgScore`, and flags
  `weakGrounding = topScore < 0.75`.
- That metadata is returned to Streamlit next to the answer, and the AI Agent is
  told to prepend a warning when grounding is weak — so a request the KB can't
  support is visibly flagged instead of silently hallucinated.
- Tune the `0.75` threshold and `topK` in the workflow's Code / Pinecone nodes.

---

## 6. Multi-hop retrieval (Pinecone as an agent tool) — optional

By default retrieval happens **once**, before the agent (the *Pinecone (Retrieve)*
node). That deterministic pass is what produces the similarity **scores** for the
failure-analysis panel. If you instead want the agent to decide *when* and *how
often* to search the vector store (multi-hop / follow-up queries):

1. In the generate workflow, add a node **Vector Store Question Answer Tool** (or
   set a Pinecone node to **mode = `retrieve-as-tool`**), give it a name like
   `search_historic_test_cases` and a description telling the agent when to use it.
2. Wire that Pinecone-as-tool node's **`ai_tool`** output into the **AI Agent**.
3. Connect an **OpenAI Embeddings** node to that Pinecone node's `ai_embedding`.

**Trade-off:** with retrieve-as-tool the agent controls retrieval, so the explicit
top-K similarity scores are no longer surfaced for the *Retrieval quality* panel.
Keep the current **Pinecone (Retrieve)** branch if you want the scores **and** add
the tool for multi-hop — the agent then has both grounded context and a search tool.

## 7. More ideas for v2

- **More history** → drop more `.xlsx`/`.docx` in this folder, extend
  `prep_knowledge_base.py`, re-run ingest. Retrieval gets better automatically.
- **Eval loop** → add a workflow that runs a set of one-liners and logs retrieval
  scores to spot coverage gaps.
- **Auto-numbering** → query Pinecone/the repo for the highest existing `TC` number
  so suggested IDs never collide.

---

## 8. RAG learning lab 🔬

This project is also a RAG study kit. Start with [`RAG_GUIDE.md`](RAG_GUIDE.md) — it
explains chunking, embeddings, top-k, cosine similarity, and reranking, and points to
the exact n8n node for each. Then use these two tools:

### a) Pinecone Explorer — inspect the vector DB directly
1. In n8n create a **Header Auth** credential: **Name = `Api-Key`**, **Value = your
   Pinecone API key**.
2. Import `n8n/4_pinecone_explorer.json`, select that credential on both HTTP nodes,
   **Execute**. You get your index's **metric, dimension, host, region** and the live
   **totalVectors + namespaces** — straight from the Pinecone REST API.

### b) RAG Lab — cosine vs reranking, side by side
1. **Cohere key** (for the reranker): get a free trial key at dashboard.cohere.com →
   in n8n add a **Cohere** credential.
2. Import `n8n/3_rag_lab.json`. Set credentials: OpenAI Embeddings, both Pinecone
   nodes (`testcases` index), and the **Cohere Reranker**. **Activate** it, copy the
   Webhook Production URL into `.env` as `N8N_RAGLAB_WEBHOOK_URL`.
3. Run `python -m uv run streamlit run streamlit_app.py` and pick **RAG Lab** in the
   sidebar. Type a query, set **top-N**, and watch how the cross-encoder reorders the
   cosine results (the `movement` column).

> The RAG Lab has **no LLM/generation** — it isolates the *retrieval* half of RAG so
> you can study it directly. The reranker is also documented as an optional add-on to
> the main generate workflow in `RAG_GUIDE.md` §4.

### c) Metadata Filter — precision via filtering
1. **Re-run the ingest** workflow first — `1_ingest_pinecone.json` now tags each vector
   with a `docType` metadata field (`testcase` / `requirement` / `reference`). Filtering
   only works on metadata that's actually stored, so existing vectors need re-ingesting.
2. Import `n8n/5_metadata_filter_demo.json`. It uses the **raw Pinecone REST API**, so
   set the **Header Auth** (Pinecone `Api-Key`) credential on the Pinecone HTTP nodes
   and your **OpenAI** credential on the *OpenAI Embed* node. **Activate** it and copy
   the Webhook URL into `.env` as `N8N_FILTER_WEBHOOK_URL`.
3. Open the **Metadata Filter** Streamlit page. Run a broad query unfiltered (you'll see
   requirement + reference docs mixed in), then filtered to `docType = testcase` (only
   real test cases remain). You can read the exact `{"docType":{"$eq":"testcase"}}`
   filter in the workflow's HTTP node.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Streamlit: "Could not reach n8n" | Workflow must be **Active** (production URL) or use the **Test URL** after clicking *Test workflow*. Check `.env`. |
| Empty / no retrieved docs | Run the **ingest** workflow first; confirm vectors exist in Pinecone. |
| Dimension mismatch error | Pinecone index must be **1024** and all workflows must use Cohere `embed-english-v3.0`. |
| OpenAI 429 "exceeded your current quota" | Your OpenAI account has no credit. Embeddings are now Cohere (free), but workflow 2's `gpt-4o` generation still needs a funded OpenAI account — or swap the Chat Model node for a free LLM (Groq / Google Gemini). |
| Node shows "needs update" on import | Open the node, re-select credential/model from the dropdown, save. Versions differ slightly across n8n releases — the wiring is intact. |
| Duplicate results after re-ingest | Recreate the index or use a namespace and clear it before re-inserting. |
