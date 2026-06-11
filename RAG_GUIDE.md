# RAG Study Guide — what this project actually does

This is the learning companion. It maps every RAG concept to the **exact n8n node**
where it lives, tells you the **current setting**, and gives you **experiments** to
run. The whole RAG pipeline is in n8n so you can poke each stage.

The RAG pipeline has two halves:

```
INDEXING (workflow 1, run once)                 QUERYING (workflows 2 & 3, every request)
raw docs ─▶ chunk ─▶ embed ─▶ store              query ─▶ embed ─▶ search (top-k, cosine) ─▶ [rerank] ─▶ LLM
           │        │       │                            │                │                    │
        splitter  OpenAI  Pinecone                    OpenAI           Pinecone            Cohere
```

---

## 1. Chunking — *how documents are split before embedding*

**Where:** `n8n/1_ingest_pinecone.json` → **Recursive Text Splitter** node, feeding
the **Default Data Loader**.

**Current strategy (two layers):**

1. **Document design (the important one).** `prep_knowledge_base.py` writes **one
   markdown file per historic test case**. So a "document" = a whole, self-contained
   test case (header + all its steps). This is deliberate: in RAG, your chunk is your
   unit of retrieval. By making each chunk ≈ one test case, a search returns *whole
   coherent test cases*, never half a login flow glued to half of another case.
2. **Character splitter (the safety net).** `RecursiveCharacterTextSplitter`,
   `chunkSize = 1800`, `chunkOverlap = 150`. Most test-case files are < 1800 chars,
   so they stay as a single chunk. The few long ones split into ~2 chunks, and the
   150-char overlap keeps a step from being cut in half across the boundary.

**Why "recursive"?** It tries to split on the biggest natural boundary first
(paragraphs `\n\n`), then lines, then sentences, then characters — so it breaks at
meaningful seams instead of mid-word.

**Concepts to know:**
- *chunk size* — bigger = more context per chunk but blurrier embeddings (one vector
  must represent more meaning). Smaller = sharper match but may lose context.
- *overlap* — repeated text at chunk edges so meaning isn't lost at the cut.
- *embedding granularity* — one vector per chunk. Retrieval quality is capped by how
  well a single vector represents a chunk's meaning.

**Experiments:**
- Drop `chunkSize` to 400 and re-ingest. Ask for a full "create a lead" flow — notice
  retrieval now returns step fragments instead of whole cases. That's *over-chunking*.
- Raise to 6000 — whole multi-case files collapse into one vague vector; relevance drops.
- Keep the current per-test-case design; it's the sweet spot for this data.

---

## 2. Embeddings — *turning text into vectors*

**Where:** **Cohere Embeddings** node (present in workflows 1, 2, 3).

**Current:** Cohere `embed-english-v3.0` → **1024-dimensional** vectors. Same model
**must** be used for indexing *and* querying — a query vector is only comparable to
document vectors from the same model/space.

> Cohere v3 models also take an `input_type`: documents are embedded as
> `search_document`, queries as `search_query`. The n8n Cohere Embeddings node handles
> this automatically; in the raw-REST filter demo (workflow 5) you can see it set
> explicitly in the HTTP body.

**Concepts:**
- An embedding maps text to a point in 1024-D space; similar meaning ⇒ nearby points.
- Model choice sets the dimension. Cohere `embed-english-v3.0` = 1024,
  OpenAI `text-embedding-3-small` = 1536, `all-MiniLM-L6-v2` = 384. If you switch
  models, your Pinecone index dimension must match, so you'd recreate the index.

**Experiment:** swap to a different embedding model (recreate the index at its
dimension) and compare retrieval scores for the same queries.

---

## 3. Vector store + similarity search — *Pinecone, top-k, cosine*

**Where:** **Pinecone** nodes. Index: `testcases`, **dimension 1024**, **metric
cosine**, serverless.

**top-k:** how many nearest chunks to return.
- Generate workflow (`2_...json`) → **Pinecone (Retrieve)** node, `topK` (currently 6).
- RAG Lab (`3_...json`) → `topK` is driven by the `topN` you pass in.

**Cosine similarity:** the metric used to rank "nearness". It's the cosine of the
angle between the query vector and each document vector — `1.0` = identical direction
(most similar), `0` = unrelated, `< 0` = opposite. Pinecone returns a `score` per
match; with cosine, **higher = more relevant**. That score is what the *Retrieval
quality* panel shows, and what the `weakGrounding = topScore < 0.75` check uses.

**Why cosine here?** It compares *direction* (meaning) and ignores magnitude, which
suits text embeddings. Alternatives Pinecone supports: `dotproduct`, `euclidean`.

**Inspect Pinecone directly:** run `n8n/4_pinecone_explorer.json` — it calls the
Pinecone REST API to show your index's **metric, dimension, host**, and the live
**vector count / namespaces**. Good for confirming "is my data actually in there,
and what metric am I really using".

**Concepts:**
- *ANN (approximate nearest neighbour)* — Pinecone doesn't scan every vector; it uses
  an index to find near-neighbours fast, trading a little accuracy for speed.
- *namespace* — a partition inside one index (e.g. per project). Empty = default.
- *metadata* — extra fields stored with each vector. The ingest workflow stores
  `source` (filename) **and `docType`** (`testcase` / `requirement` / `reference`,
  derived from the filename). You can **filter** on metadata at query time so only
  matching vectors are even considered.

**Metadata filtering (precision via filtering):** a filter is a hard pre-condition
applied *before* similarity ranking — Pinecone only scores vectors that match it.
Syntax is JSON, e.g. `{"docType": {"$eq": "testcase"}}` (operators: `$eq`, `$ne`,
`$in`, `$gt`, …). This trades **recall** (you might exclude a relevant doc) for
**precision** (everything returned is the right kind).

> Note for this dataset: every test case is `module = Lead Management` /
> `domain = Salesforce`, so filtering on those wouldn't narrow anything. `docType`
> is the field that actually varies, so that's what the demo filters on.

**See it live:** `n8n/5_metadata_filter_demo.json` (+ the **Metadata Filter** Streamlit
page) runs the same query twice — unfiltered (any docType) vs `docType = testcase` —
using the **raw Pinecone REST API**, so you can read the exact `filter` JSON it sends.

> ⚠️ Metadata filters only work on metadata that exists on the vectors. The `docType`
> field was added to the ingest workflow — **re-run `1_ingest_pinecone.json`** so your
> vectors carry it, otherwise the filtered query returns nothing.

**Experiments:**
- In the RAG Lab, raise `topN` from 6 → 15 and watch lower-relevance cases appear with
  smaller cosine scores — you can literally see relevance decay down the list.
- In the Metadata Filter page, run a broad query ("acceptance criteria and steps for
  creating a lead") unfiltered → see requirement + reference docs mixed in; then filter
  to `testcase` → only real test cases remain.

---

## 4. Reranking — *a second, smarter pass*

**Where:** **Cohere Reranker** node, wired into the Pinecone node's `ai_reranker`
input. Used in the RAG Lab (`3_...json`), and optional in the generate workflow.

**The problem it solves:** embedding search (a *bi-encoder*) embeds the query and the
documents *separately*, then compares vectors. It's fast and great for a first pass,
but it can't deeply compare query↔document together, so the top-k order is sometimes
"good but not perfectly ordered".

**Two-stage retrieval:**
1. **Retrieve** a larger candidate set (e.g. top-12) by cosine — cheap, recall-focused.
2. **Rerank** those 12 with a **cross-encoder** (Cohere `rerank-v3.5`) that reads the
   query and each document *together* and scores true relevance — accurate,
   precision-focused. Keep the new top few.

This is *recall then precision*: cast a wide net cheaply, then sort it carefully.

**Score scale caveat:** the rerank score is a **relevance score (≈0–1)**, *not* a
cosine similarity — don't compare the two numbers directly, only the **ordering** they
produce. The RAG Lab shows both side by side and a `movement` column (how many places
each case moved up/down after reranking).

**Cohere key:** the reranker needs a Cohere credential. Cohere's free trial key
includes rerank — create one at dashboard.cohere.com and add a **Cohere** credential
in n8n. (No OpenAI reranker exists; cross-encoder reranking is a separate model.)

**Experiment:** in the RAG Lab, run "create a lead without entering a company" at
`topN = 12`. Watch a negative/validation case that sat at cosine rank 8 jump to rerank
rank 2 — that's the cross-encoder catching intent the bi-encoder missed.

---

## 5. The full querying pipeline, node by node (generate workflow)

| Stage | Node | Key setting |
| --- | --- | --- |
| Receive query | Webhook | POST `/testcase-chat` |
| Embed query | Cohere Embeddings | `embed-english-v3.0` (1024) |
| Search | Pinecone (Retrieve) | `topK = 6`, cosine |
| (optional) Rerank | Cohere Reranker → `ai_reranker` | `rerank-v3.5` |
| Score / failure check | Build Context + Confidence (Code) | `weakGrounding = topScore < 0.75` |
| Generate | AI Agent + OpenAI Chat Model | `gpt-4o`, grounded on retrieved context |
| Structure output | Structured Output Parser | JSON `testCases[]` |
| Return | Respond to Webhook | answer + scores + test cases |

**Mental model:** RAG = *retrieval* (stages 2–4, the part you're studying) + *augmented
generation* (stage 6, the LLM writes using only what retrieval found). Better retrieval
⇒ better, less-hallucinated generation. The *Retrieval quality* panel and the RAG Lab
let you measure the retrieval half independently of the LLM.

---

## 6. Suggested study path

1. Run `4_pinecone_explorer.json` → confirm index metric/dimension/vector count.
2. Open the **RAG Lab** Streamlit page → run a query, read cosine scores top-to-bottom.
3. Compare the **cosine** vs **rerank** columns → see the reordering.
4. Change `chunkSize` in workflow 1, re-ingest, repeat steps 2–3 → feel how chunking
   changes everything downstream.
5. Add a metadata filter → learn precision via filtering, not just similarity.
