import { demoImpact, demoResult, demoSnapshot } from "./demo-data";
import type { AgentName, AgentRun, ChatResult, StreamEvent, WorkspaceSnapshot } from "./types";

const apiBase = (process.env.NEXT_PUBLIC_GRAPHRAG_API_URL ?? "").replace(/\/$/, "");
export const isDemoMode = !apiBase;

async function errorMessage(response: Response): Promise<string> {
  const body = await response.text();
  try {
    const parsed = JSON.parse(body) as { detail?: string | { msg?: string }[]; message?: string };
    if (typeof parsed.detail === "string") return parsed.detail;
    if (Array.isArray(parsed.detail)) return parsed.detail.map((item) => item.msg ?? "Invalid request").join("; ");
    if (parsed.message) return parsed.message;
  } catch { /* Keep the plain response below. */ }
  return body || `Request failed (${response.status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json() as Promise<T>;
}

export async function bootstrapWorkspace(): Promise<WorkspaceSnapshot> {
  if (isDemoMode) return structuredClone(demoSnapshot);
  const health = await request<{ service?: string; api_version?: string }>("/api/health");
  if (health.service !== "graphrag-assistant") {
    throw new Error("Port 8000 is responding, but it is not the BIAA backend. Stop the other process and start backend/app/main.py.");
  }
  const created = await request<{ workspace_id: string }>("/api/workspaces", { method: "POST" });
  return request<WorkspaceSnapshot>(`/api/workspaces/${created.workspace_id}`);
}

export async function checkDependencies(): Promise<{ status: "ok" | "degraded"; llm: { healthy: boolean; detail: string }; graph: { healthy: boolean; detail: string } } | null> {
  if (isDemoMode) return null;
  return request("/api/health/dependencies");
}

export async function uploadDocuments(workspaceId: string, files: File[]): Promise<WorkspaceSnapshot> {
  if (isDemoMode) {
    const snapshot = structuredClone(demoSnapshot);
    const names = new Set(snapshot.sources.map((source) => source.name));
    for (const file of files) {
      if (names.has(file.name)) continue;
      snapshot.sources.push({
        id: `demo-${file.name}`,
        name: file.name,
        mime_type: file.type || "application/octet-stream",
        page: null,
        pages: [],
        chunk_count: 0,
        excerpt: "Connect the local FastAPI backend to extract this file into the knowledge graph.",
      });
    }
    snapshot.stats.documents = snapshot.sources.filter((source) => !source.mime_type.includes("csv") && !source.mime_type.includes("json")).length;
    snapshot.stats.datasets = snapshot.sources.length - snapshot.stats.documents;
    snapshot.ingestion = { state: "completed_with_warnings", extraction_mode: "fallback", files_processed: files.length, chunks_processed: 0, warnings: ["Demo mode does not parse uploaded files."] };
    return snapshot;
  }
  const form = new FormData();
  files.forEach((file) => form.append("files", file));
  return request<WorkspaceSnapshot>(`/api/workspaces/${workspaceId}/documents`, { method: "POST", body: form });
}

const demoAgents: AgentName[] = ["Supervisor", "Planner", "Database/Graph Agent", "Impact Simulator", "Reviewer"];

export async function streamQuestion(
  workspaceId: string,
  question: string,
  options: { use_graph: boolean; use_web: boolean },
  onEvent: (event: StreamEvent) => void,
): Promise<ChatResult> {
  if (isDemoMode) {
    const impactQuestion = /what if|what happens if|impact if|blast radius|discontinued|shutdown|closes|removed|disappears|fails|without/i.test(question);
    for (const [index, agent] of demoAgents.entries()) {
      const running: AgentRun = { agent, status: "running", detail: "Working with connected evidence…" };
      onEvent({ type: "agent_status", run: running });
      await new Promise((resolve) => window.setTimeout(resolve, 220 + index * 35));
      onEvent({ type: "agent_status", run: { agent, status: "completed", detail: [impactQuestion ? "Counterfactual classified" : "Request classified", impactQuestion ? "Three-hop traversal planned" : "Graph query planned", "9 nodes · 8 relationships", impactQuestion ? "8 entities · 3 evidence paths · 88% confidence" : "No counterfactual requested", "Grounding verified"][index], elapsed_ms: 42 + index * 37 } });
    }
    const result = impactQuestion
      ? { ...structuredClone(demoResult), answer: "## Executive summary\nIf **Cloud Analytics** is discontinued, the graph exposes **8 connected entities** across campaigns, revenue, people, customers, region, capability, and operations.\n\n## Direct impact\n- **€1.2M quarterly revenue** is exposed [S3]\n- **18 assigned employees** are connected to the product [S3]\n\n## Downstream impact\n- **Partner Operations** is a second-hop dependency through Partner Integrations [S4]\n\n## Evidence and confidence\n- **88% evidence confidence**\n\n## Decision boundary\nThis is a read-only exposure simulation, not a causal forecast.", impact: structuredClone(demoImpact) }
      : { ...structuredClone(demoResult), answer: question.toLowerCase().includes("munich") ? "## Answer\nThat information is not available in the uploaded sources.\n\n## Evidence boundary\nBIAA will not guess beyond the evidence." : demoResult.answer };
    onEvent({ type: "result", result });
    return result;
  }

  const response = await fetch(`${apiBase}/api/workspaces/${workspaceId}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, ...options }),
  });
  if (!response.ok || !response.body) throw new Error(await errorMessage(response));

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult: ChatResult | null = null;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.replace(/\r\n/g, "\n").split("\n\n");
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      const line = frame.split("\n").find((part) => part.startsWith("data:"));
      if (!line) continue;
      const event = JSON.parse(line.slice(5).trim()) as StreamEvent;
      onEvent(event);
      if (event.type === "result") finalResult = event.result;
      if (event.type === "error") throw new Error(event.message);
    }
  }
  if (buffer.trim()) {
    const line = buffer.split(/\r?\n/).find((part) => part.startsWith("data:"));
    if (line) {
      const event = JSON.parse(line.slice(5).trim()) as StreamEvent;
      onEvent(event);
      if (event.type === "result") finalResult = event.result;
      if (event.type === "error") throw new Error(event.message);
    }
  }
  if (!finalResult) throw new Error("The agents finished without returning an answer.");
  return finalResult;
}
