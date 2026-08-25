# Backend

The FastAPI service powers document ingestion, Neo4j GraphRAG, streamed agent execution, read-only impact simulation, citations, and evidence validation.

Run:

~~~bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
uvicorn app.main:app --reload --port 8000
~~~

Important endpoints:

- POST /api/workspaces
- POST /api/workspaces/{id}/demo
- POST /api/workspaces/{id}/documents
- POST /api/workspaces/{id}/impact
- POST /api/workspaces/{id}/chat/stream
- GET /api/workspaces/{id}
- GET /api/health/dependencies

The impact endpoint matches a scenario to a graph entity, traverses incoming and outgoing relationships up to five hops, and returns typed affected entities, hop distance, severity, measurable exposure, evidence paths, confidence, and a before/after comparison without changing stored graph data. Every workspace is isolated. The Reviewer returns “not available in the uploaded sources” when retrieval finds no relevant evidence.

PDF ingestion is atomic across a multi-file upload. A malformed, encrypted, or image-only PDF returns an actionable error instead of leaving half of the files in the workspace. Large multi-PDF inputs are extracted in bounded batches so later files are not truncated from the LLM prompt.
