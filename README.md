# GraphRAG Assistant

A finished event-demo project that converts uploaded documents and datasets into a Neo4j knowledge graph, then answers questions through a grounded five-agent workflow.

Supervisor → Planner → Database/Graph Agent → Impact Simulator → Reviewer

## What works

- Upload PDF, CSV, JSON, Markdown, and text files.
- Extract entities, metrics, relationships, and decision insights.
- Store and query the graph in Neo4j Aura or local Neo4j.
- Run the multi-agent pipeline with live streamed statuses.
- Simulate “what if” decisions with a read-only, multi-hop graph blast radius.
- Compare before/after graph counts, exposed entities, metrics, evidence paths, and confidence.
- Answer only from retrieved evidence with source citations.
- Reject unknown facts instead of hallucinating.
- Use OpenAI, an OpenAI-compatible Microsoft Foundry endpoint, or Ollama.
- Run without credentials in fallback mode for a safe demo.

## Start on your Mac

Terminal 1 — backend:

~~~bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
uvicorn app.main:app --reload --port 8000
~~~

Terminal 2 — frontend:

~~~bash
cp .env.local.example .env.local
npm install
npm run dev
~~~

Open http://localhost:3000. The backend API documentation is at http://localhost:8000/docs.

## Real event configuration

Edit backend/.env and add the LLM credentials supplied at the event plus your Neo4j Aura connection:

~~~env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=your-key
LLM_MODEL=gpt-4.1-mini

NEO4J_URI=neo4j+s://your-instance.databases.neo4j.io
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your-password
~~~

If no Neo4j or LLM credentials are present, the same app continues with an in-memory graph and deterministic extraction. That gives you a dependable fallback if event infrastructure fails.

## Best demo flow

1. Start both services and show the existing marketing workspace.
2. Ask: “What are the key insights, risks, and opportunities?”
3. Ask: “What happens if Cloud Analytics is discontinued?”
4. Open Impact to show €1.2M revenue, 18 employees, and the three-hop dependency paths.
5. Open Knowledge Graph to show the highlighted blast radius; the original graph is unchanged.
6. Open Workflow and Sources to show all five agents and their evidence.
7. Ask: “What is the population of Munich in 2026?” and show the evidence boundary refusal.

## Structure

- app — responsive React frontend and live backend client.
- backend/app/main.py — FastAPI routes and SSE streaming.
- backend/app/agents.py — the five-agent pipeline.
- backend/app/documents.py — safe document parsing and chunking.
- backend/app/extractor.py — LLM extraction with deterministic fallback.
- backend/app/graph_store.py — Neo4j store, memory mirror, and bounded graph traversal.
- backend/app/service.py — workspace isolation, retrieval, impact simulation, and snapshots.
- backend/tests — ingestion, simulation immutability, and hallucination-boundary tests.

The frontend shows demo data when no backend URL is configured. Copying .env.local.example activates the real backend.
