# Book RAG Lambda

The Flask app calls API Gateway; semantic search runs in `lambda_deploy/lambda_function_semantic.py` with embeddings and chunks on **S3** (not in this repo).

## Deploy

1. Build/deploy the container or zip from `lambda_deploy/` (`Dockerfile`, `requirements-container.txt`, `buildspec.yml` as needed for your AWS setup).
2. Point `STOCKWELLNESS_SEMANTIC_API_URL` at the API Gateway stage (optional override; code has a default URL).
3. Ensure the S3 objects referenced in the Lambda function are present in the target bucket.

The web app on Render only needs the Gateway URL and standard API keys from `env_template.txt`.