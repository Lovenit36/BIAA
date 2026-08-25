from __future__ import annotations

import json
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .agents import AgentPipeline
from .config import settings
from .demo import (
    DEMO_FILES,
    DEMO_GRAPH_EDGES,
    DEMO_GRAPH_NODES,
    DEMO_INSIGHTS,
)
from .extractor import EntityExtractor
from .graph_store import GraphStore
from .llm import LLMClient
from .llm import LLMRequestError
from .models import (
    ChatRequest,
    ChatResult,
    CreateWorkspaceResponse,
    DependencyHealthResponse,
    DependencyStatus,
    GraphEdge,
    GraphNode,
    HealthResponse,
    ImpactRequest,
    ImpactResult,
    Insight,
    WorkspaceSnapshot,
)
from .service import WorkspaceService


llm = LLMClient(settings)
graph = GraphStore(settings)
workspaces = WorkspaceService(graph, EntityExtractor(llm))
pipeline = AgentPipeline(settings, llm, workspaces)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await graph.initialize()
    yield
    await graph.close()


app = FastAPI(title="BIAA API", version="1.1.0", description="Document ingestion, Neo4j knowledge graphs, and a grounded multi-agent business-impact pipeline.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


def require_workspace(workspace_id: str):
    try:
        return workspaces.get(workspace_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Workspace not found") from exc


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        graph_store=graph.mode,
        llm="configured" if llm.available else "fallback",
        llm_model=settings.llm_model if llm.available else None,
        neo4j_detail=graph.last_error,
    )


@app.get("/api/health/dependencies", response_model=DependencyHealthResponse)
async def dependency_health() -> DependencyHealthResponse:
    llm_ok, llm_detail = await llm.check()
    graph_ok, graph_detail = await graph.check()
    return DependencyHealthResponse(
        status="ok" if llm_ok and graph_ok else "degraded",
        llm=DependencyStatus(configured=llm.available, healthy=llm_ok, detail=llm_detail),
        graph=DependencyStatus(configured=settings.neo4j_enabled, healthy=graph_ok, detail=graph_detail),
    )


@app.post("/api/workspaces", response_model=CreateWorkspaceResponse, status_code=201)
async def create_workspace() -> CreateWorkspaceResponse:
    state = workspaces.create()
    return CreateWorkspaceResponse(workspace_id=state.id)


@app.get("/api/workspaces/{workspace_id}", response_model=WorkspaceSnapshot)
async def get_workspace(workspace_id: str) -> WorkspaceSnapshot:
    require_workspace(workspace_id)
    return workspaces.snapshot(workspace_id)


@app.post("/api/workspaces/{workspace_id}/demo", response_model=WorkspaceSnapshot)
async def load_demo(workspace_id: str) -> WorkspaceSnapshot:
    state = require_workspace(workspace_id)
    if state.sources:
        return workspaces.snapshot(workspace_id)
    await workspaces.ingest(workspace_id, DEMO_FILES)
    source_by_name = {source.name: source.id for source in state.sources.values()}
    await graph.reset(workspace_id)
    demo_nodes = [
        GraphNode(
            id=item["id"],
            label=item["label"],
            type=item["type"],
            detail=item["detail"],
            source_ids=[
                source_by_name[name]
                for name in item["source_names"]
                if name in source_by_name
            ],
        )
        for item in DEMO_GRAPH_NODES
    ]
    demo_edges = [
        GraphEdge(
            id=item["id"],
            source=item["source"],
            target=item["target"],
            type=item["type"],
            evidence=item["evidence"],
            source_ids=[
                source_by_name[name]
                for name in item["source_names"]
                if name in source_by_name
            ],
        )
        for item in DEMO_GRAPH_EDGES
    ]
    await graph.upsert(workspace_id, demo_nodes, demo_edges)
    state.insights = [Insight.model_validate(item) for item in DEMO_INSIGHTS]
    return workspaces.snapshot(workspace_id)


@app.post("/api/workspaces/{workspace_id}/documents", response_model=WorkspaceSnapshot)
async def upload_documents(workspace_id: str, files: list[UploadFile] = File(...)) -> WorkspaceSnapshot:
    require_workspace(workspace_id)
    if not files or len(files) > 12:
        raise HTTPException(status_code=400, detail="Upload between 1 and 12 files")
    prepared: list[tuple[str, str, bytes]] = []
    total = 0
    limit = settings.max_upload_mb * 1024 * 1024
    for file in files:
        payload = await file.read()
        total += len(payload)
        if total > limit:
            raise HTTPException(status_code=413, detail=f"Combined upload exceeds {settings.max_upload_mb} MB")
        raw_name = (file.filename or "upload.txt").replace("\\", "/").rsplit("/", 1)[-1]
        safe_name = re.sub(r"[^A-Za-z0-9._() -]+", "_", raw_name).strip(". ") or "upload.txt"
        prepared.append((safe_name[:180], file.content_type or "application/octet-stream", payload))
    try:
        return await workspaces.ingest(workspace_id, prepared)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/workspaces/{workspace_id}/chat", response_model=ChatResult)
async def chat(workspace_id: str, request: ChatRequest) -> ChatResult:
    require_workspace(workspace_id)
    result: ChatResult | None = None
    async for event in pipeline.stream(workspace_id, request):
        if event["type"] == "result":
            result = ChatResult.model_validate(event["result"])
    if result is None:
        raise HTTPException(status_code=500, detail="Pipeline returned no result")
    return result


@app.post("/api/workspaces/{workspace_id}/impact", response_model=ImpactResult)
async def simulate_impact(
    workspace_id: str,
    request: ImpactRequest,
) -> ImpactResult:
    require_workspace(workspace_id)
    try:
        return await workspaces.simulate_impact(
            workspace_id,
            request.scenario,
            request.max_depth,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/workspaces/{workspace_id}/chat/stream")
async def chat_stream(workspace_id: str, request: ChatRequest) -> StreamingResponse:
    require_workspace(workspace_id)

    async def events():
        try:
            async for event in pipeline.stream(workspace_id, request):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.exception("Agent stream failed")
            message = str(exc) if isinstance(exc, (ValueError, LLMRequestError)) else "The analysis pipeline failed unexpectedly. Check backend logs and dependency health."
            yield f"data: {json.dumps({'type': 'error', 'message': message})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
