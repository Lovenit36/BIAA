# GraphRAG Robustness Audit

## Why the screenshot showed no real result

The browser was configured for live mode but kept `demoSnapshot` as its initial state. When workspace bootstrap failed, the UI displayed the raw backend error while continuing to show the nine-node Cloud Analytics demo graph and a misleading “Backend connected” badge. The provided backend does not contain the text `route is not part of the product API`, which means the process answering on port 8000 was not this backend build (or was a stale build).

The repaired client now verifies `/api/health` identifies itself as `graphrag-assistant` before creating a workspace. Live mode starts empty and never calls the demo loader. A wrong or stale backend produces a direct port/process explanation instead of fake graph data.

## Fixed failure points

1. Live bootstrap no longer loads or preserves demo graph data.
2. The client validates that port 8000 is the correct API before uploading.
3. FastAPI JSON errors are rendered as useful messages instead of raw JSON.
4. GPT-5-class requests omit `temperature`, which can be incompatible with reasoning models, and use configurable reasoning effort.
5. Transient LLM errors retry with bounded exponential backoff.
6. Model access and Neo4j connectivity can be checked independently at `/api/health/dependencies`.
7. LLM extraction errors are no longer silent; uploads report `llm`, `hybrid`, or `fallback` mode plus warnings.
8. Multi-PDF text is balanced across sources and processed in bounded concurrent batches instead of truncating everything after the first 30,000 characters.
9. Multi-file ingestion is atomic: one broken, encrypted, scanned, or image-only PDF cannot leave half-ingested workspace state.
10. Content hashes prevent same-name/same-size documents from colliding and prevent duplicate ingestion.
11. Retrieval takes strong evidence from each relevant PDF before filling remaining context slots.
12. Impact questions re-retrieve the sources attached to the discovered blast-radius paths.
13. The deterministic fallback now generates a complete blast-radius narrative with direct exposure, downstream exposure, metrics, paths, citations, and confidence.
14. Impact output includes affected entity type, hop distance, severity, reason, path count, and source IDs.
15. Neo4j and memory-graph upserts merge evidence and source IDs instead of overwriting them.
16. The graph centers the scenario target, lays out affected entities by hop, highlights the blast radius, and distinguishes people, organizations, products/systems, metrics, and locations.
17. The Impact view lists affected people, organizations, teams, products/systems, metrics, and locations with severity and evidence reasons.
18. SSE parsing handles CRLF framing and a final event without a trailing blank line.
19. The UI blocks questions during ingestion and distinguishes AI answers from fallback synthesis.
20. Credentials are excluded from the repaired archive; configure them locally using the example files.

## Verification completed

- Production frontend build: passed.
- Frontend lint: passed.
- Python compile check: passed.
- Single-PDF ingestion through the FastAPI API: passed.
- Multiple-PDF ingestion through the FastAPI API: passed.
- Impact target matching and multi-hop blast radius: passed.
- Typed affected-entity output and deterministic blast-radius text: passed.
- SSE result route: passed.
- Atomic rollback when one PDF is invalid: passed.
- GPT-5.6 payload compatibility check: passed.

## Local configuration reminder

Copy the example environment files, then use the given API key locally. For a standard Neo4j Aura database, `NEO4J_USERNAME` and `NEO4J_DATABASE` are normally both `neo4j`; the Aura instance ID is not normally used for either field. Confirm with `/api/health/dependencies` before the demo.
