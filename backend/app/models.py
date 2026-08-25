from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


AgentName = Literal[
    "Supervisor",
    "Planner",
    "Database/Graph Agent",
    "Impact Simulator",
    "Reviewer",
]
AgentStatus = Literal["idle", "running", "completed", "failed"]


class AgentRun(BaseModel):
    agent: AgentName
    status: AgentStatus
    detail: str
    elapsed_ms: int | None = None


class GraphNode(BaseModel):
    id: str
    label: str
    type: str = "Entity"
    detail: str = ""
    source_ids: list[str] = Field(default_factory=list)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    type: str = "RELATED_TO"
    evidence: str = ""
    source_ids: list[str] = Field(default_factory=list)


class SourceDocument(BaseModel):
    id: str
    name: str
    mime_type: str
    page: int | None = None
    excerpt: str
    pages: list[int] = Field(default_factory=list)
    chunk_count: int = 0


class IngestionStatus(BaseModel):
    state: Literal["idle", "completed", "completed_with_warnings"] = "idle"
    extraction_mode: Literal["none", "llm", "hybrid", "fallback"] = "none"
    files_processed: int = 0
    chunks_processed: int = 0
    warnings: list[str] = Field(default_factory=list)


class Insight(BaseModel):
    kind: Literal["insight", "risk", "opportunity"] = "insight"
    title: str
    description: str
    supporting_sources: int = 0
    relationships: int = 0


class WorkspaceStats(BaseModel):
    documents: int = 0
    datasets: int = 0
    nodes: int = 0
    edges: int = 0


class WorkspaceSnapshot(BaseModel):
    workspace_id: str
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    sources: list[SourceDocument] = Field(default_factory=list)
    insights: list[Insight] = Field(default_factory=list)
    stats: WorkspaceStats = Field(default_factory=WorkspaceStats)
    ingestion: IngestionStatus = Field(default_factory=IngestionStatus)


class ImpactMetric(BaseModel):
    label: str
    value: str
    category: str
    source_ids: list[str] = Field(default_factory=list)


class ImpactPath(BaseModel):
    node_ids: list[str]
    labels: list[str]
    relationships: list[str]
    evidence: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class ImpactedEntity(BaseModel):
    node_id: str
    label: str
    type: str
    hop: int = Field(ge=1, le=5)
    severity: Literal["critical", "high", "medium", "low"]
    path_count: int = 1
    reason: str
    source_ids: list[str] = Field(default_factory=list)


class GraphComparison(BaseModel):
    nodes: int
    edges: int


class ImpactResult(BaseModel):
    scenario: str
    target_node_id: str
    target_label: str
    max_depth: int
    affected_node_ids: list[str]
    affected_edge_ids: list[str]
    categories: dict[str, int]
    metrics: list[ImpactMetric]
    paths: list[ImpactPath]
    entities: list[ImpactedEntity] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    assumptions: list[str]
    before: GraphComparison
    after: GraphComparison


class CreateWorkspaceResponse(BaseModel):
    workspace_id: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    use_graph: bool = True
    use_web: bool = False


class ImpactRequest(BaseModel):
    scenario: str = Field(min_length=4, max_length=2000)
    max_depth: int = Field(default=3, ge=1, le=5)


class ChatResult(BaseModel):
    answer: str
    grounded: bool
    citations: list[str]
    insights: list[Insight]
    snapshot: WorkspaceSnapshot
    impact: ImpactResult | None = None
    generation_mode: Literal["llm", "fallback"] = "fallback"


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["graphrag-assistant"] = "graphrag-assistant"
    api_version: str = "1.1.0"
    graph_store: Literal["neo4j", "memory"]
    llm: Literal["configured", "fallback"]
    llm_model: str | None = None
    neo4j_detail: str | None = None


class DependencyStatus(BaseModel):
    configured: bool
    healthy: bool
    detail: str


class DependencyHealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    llm: DependencyStatus
    graph: DependencyStatus
