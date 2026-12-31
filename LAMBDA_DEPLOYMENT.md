# Book RAG Lambda

The Flask app calls API Gateway; semantic search runs in `lambda_deploy/lambda_function_semantic.py` with embeddings and chunks on **S3** (not in this repo).

### Corpus quality (filler pages)

Local copy of the index usually lives at `cache/rag/chunks.json` (see Portfolio `StockWellness/cache/rag/`). Regenerate filters after corpus changes:

```bash
STOCKWELLNESS_CHUNKS_PATH=~/Desktop/Portfolio/StockWellness/cache/rag/chunks.json \
  python scripts/build_book_rag_manifest.py
```

This writes `data/book_rag_manifest.json` with **`filler_excerpt_ids`** and **`filler_excerpt_fingerprints`** (every useless excerpt from the corpus). Flask drops retrieval rows that match that blocklist. Optional: upload `cache/rag/chunks_annotated.json` to S3 as `rag/chunks.json` so Lambda skips `quality: filler` at source and returns `chunk_id`.

## Deploy

1. Build/deploy the container or zip from `lambda_deploy/` (`Dockerfile`, `requirements-container.txt`, `buildspec.yml` as needed for your AWS setup).
2. Point `STOCKWELLNESS_SEMANTIC_API_URL` at the API Gateway stage (optional override; code has a default URL).
3. Ensure the S3 objects referenced in the Lambda function are present in the target bucket.

The web app on Render only needs the Gateway URL and standard API keys from `env_template.txt`.