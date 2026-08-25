export type AgentName =
  | "Supervisor"
  | "Planner"
  | "Database/Graph Agent"
  | "Impact Simulator"
  | "Reviewer";

export type AgentStatus = "idle" | "running" | "completed" | "failed";

export interface AgentRun {
  agent: AgentName;
  status: AgentStatus;
  detail: string;
  elapsed_ms?: number;
}

export interface GraphNode {
  id: string;
  label: string;
  type: string;
  detail: string;
  source_ids: string[];
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  evidence: string;
  source_ids: string[];
}

export interface SourceDocument {
  id: string;
  name: string;
  mime_type: string;
  page: number | null;
  excerpt: string;
  pages: number[];
  chunk_count: number;
}

export interface Insight {
  kind: "insight" | "risk" | "opportunity";
  title: string;
  description: string;
  supporting_sources: number;
  relationships: number;
}

export interface WorkspaceSnapshot {
  workspace_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  sources: SourceDocument[];
  insights: Insight[];
  stats: {
    documents: number;
    datasets: number;
    nodes: number;
    edges: number;
  };
  ingestion: {
    state: "idle" | "completed" | "completed_with_warnings";
    extraction_mode: "none" | "llm" | "hybrid" | "fallback";
    files_processed: number;
    chunks_processed: number;
    warnings: string[];
  };
}

export interface ImpactMetric {
  label: string;
  value: string;
  category: string;
  source_ids: string[];
}

export interface ImpactPath {
  node_ids: string[];
  labels: string[];
  relationships: string[];
  evidence: string[];
  source_ids: string[];
}

export interface ImpactedEntity {
  node_id: string;
  label: string;
  type: string;
  hop: number;
  severity: "critical" | "high" | "medium" | "low";
  path_count: number;
  reason: string;
  source_ids: string[];
}

export interface ImpactResult {
  scenario: string;
  target_node_id: string;
  target_label: string;
  max_depth: number;
  affected_node_ids: string[];
  affected_edge_ids: string[];
  categories: Record<string, number>;
  metrics: ImpactMetric[];
  paths: ImpactPath[];
  entities: ImpactedEntity[];
  confidence: number;
  assumptions: string[];
  before: { nodes: number; edges: number };
  after: { nodes: number; edges: number };
}

export interface ChatResult {
  answer: string;
  grounded: boolean;
  citations: string[];
  insights: Insight[];
  snapshot: WorkspaceSnapshot;
  impact: ImpactResult | null;
  generation_mode: "llm" | "fallback";
}

export type StreamEvent =
  | { type: "agent_status"; run: AgentRun }
  | { type: "result"; result: ChatResult }
  | { type: "error"; message: string };
