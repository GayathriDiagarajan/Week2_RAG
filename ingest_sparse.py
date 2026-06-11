"""
ingest_sparse.py - build the SPARSE half of hybrid retrieval.

Creates a Pinecone sparse index (integrated `pinecone-sparse-english-v0`) and
upserts every knowledge_base/*.md doc as a text record. Pinecone embeds the text
to sparse vectors server-side (no local BM25 needed). Your existing dense index
(`testcases`) stays as-is; the n8n retriever sub-workflow queries BOTH the dense
and sparse indexes and fuses them with Reciprocal Rank Fusion (RRF) + rerank.

Run once (re-run whenever the corpus changes):
  python -m uv run python ingest_sparse.py

Requires PINECONE_API_KEY in .env (same key you use in n8n).
Optional: PINECONE_CLOUD / PINECONE_REGION (defaults: aws / us-east-1).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from dotenv import load_dotenv
from pinecone import Pinecone

load_dotenv()

ROOT = Path(__file__).parent
KB = ROOT / "knowledge_base"
INDEX = "testcases-sparse"
NAMESPACE = "__default__"
CLOUD = os.getenv("PINECONE_CLOUD", "aws")
REGION = os.getenv("PINECONE_REGION", "us-east-1")
BATCH = 90


def main() -> None:
    key = os.getenv("PINECONE_API_KEY")
    if not key:
        raise SystemExit("Set PINECONE_API_KEY in .env (the same key you use in n8n).")
    if not KB.exists():
        raise SystemExit("knowledge_base/ not found. Run prep_knowledge_base.py first.")

    pc = Pinecone(api_key=key)

    if not pc.has_index(INDEX):
        print(f"Creating sparse index '{INDEX}' with pinecone-sparse-english-v0 ...")
        pc.create_index_for_model(
            name=INDEX,
            cloud=CLOUD,
            region=REGION,
            embed={"model": "pinecone-sparse-english-v0", "field_map": {"text": "chunk_text"}},
        )
        while not pc.describe_index(INDEX).status["ready"]:
            time.sleep(2)
        print("  index ready.")
    else:
        print(f"Sparse index '{INDEX}' already exists - upserting into it.")

    index = pc.Index(host=pc.describe_index(INDEX).host)

    files = sorted(KB.glob("*.md"))
    records = [
        {
            "_id": f.name,
            "chunk_text": f.read_text(encoding="utf-8"),
            "source": f.name,
            "docType": f.name.split("_")[0],  # testcase / requirement / reference
        }
        for f in files
    ]

    print(f"Upserting {len(records)} records (Pinecone embeds each server-side) ...")
    for i in range(0, len(records), BATCH):
        index.upsert_records(namespace=NAMESPACE, records=records[i : i + BATCH])
        print(f"  upserted {min(i + BATCH, len(records))}/{len(records)}")
        time.sleep(0.5)

    time.sleep(3)  # let stats settle
    print("\nDone. Sparse index populated.")
    try:
        print("Stats:", index.describe_index_stats())
    except Exception:
        pass
    print(f"\nIndex host (you may need it in n8n): {pc.describe_index(INDEX).host}")


if __name__ == "__main__":
    main()
