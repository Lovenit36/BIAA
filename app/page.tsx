"use client";

import { FormEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import Icon, { type IconName } from "./components/icon";
import { bootstrapWorkspace, checkDependencies, isDemoMode, streamQuestion, uploadDocuments } from "./lib/api";
import { demoResult, demoSnapshot } from "./lib/demo-data";
import type { AgentName, AgentRun, AgentStatus, GraphNode, ImpactResult, Insight, SourceDocument, StreamEvent, WorkspaceSnapshot } from "./lib/types";

const conversations = [
  { id: "marketing", title: "Marketing Insights Q2", prompt: "What are the key insights, risks, and opportunities across the uploaded Q2 material?" },
  { id: "launch", title: "Product Launch Analysis", prompt: "Compare product launch performance and identify the strongest connected signals." },
  { id: "growth", title: "Growth Strategy Review", prompt: "What connected evidence should shape the next growth strategy?" },
  { id: "investor", title: "Investor Update Summary", prompt: "Summarize the most important grounded metrics for our investor update." },
  { id: "feedback", title: "Customer Feedback Trends", prompt: "Which feedback themes connect most strongly to product performance?" },
];

const agents: { name: AgentName; description: string; icon: IconName }[] = [
  { name: "Supervisor", description: "Orchestrates workflow", icon: "star" },
  { name: "Planner", description: "Understands objectives", icon: "plan" },
  { name: "Database/Graph Agent", description: "Queries knowledge graph", icon: "database" },
  { name: "Impact Simulator", description: "Traces decision blast radius", icon: "brain" },
  { name: "Reviewer", description: "Validates result", icon: "shield" },
];

const stages = [
  { title: "Data Upload", subtitle: "Files ingested", icon: "upload" as const },
  { title: "Graph Creation / Neo4j", subtitle: "Entities & relations", icon: "network" as const },
  { title: "Agent Orchestration", subtitle: "Workflow running", icon: "network" as const },
  { title: "GraphRAG Reasoning", subtitle: "Context retrieval", icon: "brain" as const },
  { title: "Insights / Answers", subtitle: "Actionable view", icon: "chart" as const },
];

const initialDetails = ["Request classified", "Graph query planned", "9 nodes · 8 relationships", "No counterfactual requested", "Grounding verified"];
const defaultRuns = Object.fromEntries(agents.map((agent, index) => [agent.name, {
  agent: agent.name, status: "completed" as AgentStatus, detail: initialDetails[index],
}])) as Record<AgentName, AgentRun>;
const idleRuns = Object.fromEntries(agents.map((agent) => [agent.name, {
  agent: agent.name, status: "idle" as AgentStatus, detail: "Waiting for the backend",
}])) as Record<AgentName, AgentRun>;

type PositionedNode = GraphNode & { x: number; y: number; r: number; className: string; lines: [string, string] };

const emptySnapshot: WorkspaceSnapshot = {
  workspace_id: "",
  nodes: [], edges: [], sources: [], insights: [],
  stats: { documents: 0, datasets: 0, nodes: 0, edges: 0 },
  ingestion: { state: "idle", extraction_mode: "none", files_processed: 0, chunks_processed: 0, warnings: [] },
};

function positionNodes(nodes: GraphNode[], impact: ImpactResult | null): PositionedNode[] {
  const entityById = new Map(impact?.entities.map((entity) => [entity.node_id, entity]) ?? []);
  const ordered = impact
    ? [...nodes].sort((a, b) => (a.id === impact.target_node_id ? -1 : b.id === impact.target_node_id ? 1 : (entityById.get(a.id)?.hop ?? 9) - (entityById.get(b.id)?.hop ?? 9)))
    : [...nodes].sort((a, b) => b.source_ids.length - a.source_ids.length);
  const visible = ordered.slice(0, 30);
  const remaining = Math.max(0, visible.length - 1);
  const innerCount = remaining > 12 ? Math.min(8, remaining) : 0;
  const outerCount = remaining - innerCount;
  return visible.map((node, index) => {
    const hop = index === 0 ? 0 : entityById.get(node.id)?.hop ?? (impact ? 4 : 1);
    const isInner = index > 0 && index <= innerCount;
    const ringIndex = isInner ? index - 1 : index - 1 - innerCount;
    const ringCount = isInner ? innerCount : outerCount;
    const angle = -Math.PI / 2 + (ringIndex * Math.PI * 2) / Math.max(1, ringCount);
    const radius = isInner ? 108 : remaining <= 12 ? 190 : 226;
    const verticalScale = isInner ? 0.7 : remaining <= 12 ? 0.57 : 0.52;
    const words = node.label.split(/\s+/);
    const middle = Math.ceil(words.length / 2);
    const type = node.type.toLowerCase();
    const className = type.includes("metric") ? "green" : type.includes("region") || type.includes("location") ? "orange" : type.includes("campaign") || type.includes("project") ? "violet" : type.includes("product") || type.includes("system") || type.includes("service") ? "primary" : type.includes("organization") || type.includes("company") || type.includes("customer") ? "blue" : type.includes("person") || type.includes("people") || type.includes("employee") ? "person" : "teal";
    return {
      ...node,
      x: index === 0 ? 280 : 280 + Math.cos(angle) * radius,
      y: index === 0 ? 150 : 150 + Math.sin(angle) * radius * verticalScale,
      r: index === 0 ? 40 : (isInner ? 24 : 21) + Math.min(node.source_ids.length, 3),
      className,
      lines: [words.slice(0, middle).join(" "), words.slice(middle).join(" ")],
    };
  });
}

type AnswerSection = { title: string; paragraphs: string[]; bullets: string[] };

function parseAnswer(answer: string): AnswerSection[] {
  const sections: AnswerSection[] = [];
  let current: AnswerSection = { title: "Answer", paragraphs: [], bullets: [] };
  for (const rawLine of answer.replace(/```(?:markdown)?/gi, "").split("\n")) {
    const line = rawLine.trim();
    if (!line) continue;
    const heading = line.match(/^#{1,3}\s+(.+)$/);
    if (heading) {
      if (current.paragraphs.length || current.bullets.length) sections.push(current);
      current = { title: heading[1].replace(/\*\*/g, ""), paragraphs: [], bullets: [] };
    } else if (/^[-*]\s+/.test(line)) {
      current.bullets.push(line.replace(/^[-*]\s+/, ""));
    } else {
      current.paragraphs.push(line);
    }
  }
  if (current.paragraphs.length || current.bullets.length) sections.push(current);
  return sections.length ? sections : [{ title: "Answer", paragraphs: [answer], bullets: [] }];
}

function renderAnswerLine(line: string): ReactNode[] {
  return line.split(/(\*\*[^*]+\*\*|\[S\d+\])/g).filter(Boolean).map((part, index) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={`${part}-${index}`}>{part.slice(2, -2)}</strong>;
    if (/^\[S\d+\]$/.test(part)) return <span className="answer-citation" key={`${part}-${index}`}>{part}</span>;
    return part;
  });
}

function StructuredAnswer({ answer }: { answer: string }) {
  return <div className="structured-answer">{parseAnswer(answer).map((section, index) => <section key={`${section.title}-${index}`}>
    <h3>{section.title}</h3>
    {section.paragraphs.map((paragraph, paragraphIndex) => <p key={paragraphIndex}>{renderAnswerLine(paragraph)}</p>)}
    {!!section.bullets.length && <ul>{section.bullets.map((bullet, bulletIndex) => <li key={bulletIndex}>{renderAnswerLine(bullet)}</li>)}</ul>}
  </section>)}</div>;
}

export default function Home() {
  const [activeChat, setActiveChat] = useState(isDemoMode ? "marketing" : "");
  const [activeTab, setActiveTab] = useState("Knowledge Graph");
  const [expandedAgent, setExpandedAgent] = useState<number | null>(null);
  const [selectedNode, setSelectedNode] = useState<PositionedNode | null>(null);
  const [graphZoom, setGraphZoom] = useState(0.92);
  const [graphExpanded, setGraphExpanded] = useState(false);
  const [composer, setComposer] = useState("");
  const [sentPrompt, setSentPrompt] = useState(isDemoMode ? conversations[0].prompt : "");
  const [answer, setAnswer] = useState<string | null>(isDemoMode ? demoResult.answer : null);
  const [impact, setImpact] = useState<ImpactResult | null>(null);
  const [generationMode, setGenerationMode] = useState<"llm" | "fallback">(isDemoMode ? "llm" : "fallback");
  const [snapshot, setSnapshot] = useState<WorkspaceSnapshot>(isDemoMode ? demoSnapshot : emptySnapshot);
  const [agentRuns, setAgentRuns] = useState<Record<AgentName, AgentRun>>(isDemoMode ? defaultRuns : idleRuns);
  const [thinking, setThinking] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [fileNames, setFileNames] = useState<string[]>([]);
  const [graphEnabled, setGraphEnabled] = useState(true);
  const [webEnabled, setWebEnabled] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [runtimeStatus, setRuntimeStatus] = useState<"checking" | "connected" | "degraded" | "offline">(isDemoMode ? "connected" : "checking");
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let active = true;
    bootstrapWorkspace().then(async (next) => {
      if (!active) return;
      setSnapshot(next);
      setRuntimeStatus("connected");
      const dependencies = await checkDependencies().catch(() => null);
      if (active && dependencies?.status === "degraded") {
        setRuntimeStatus("degraded");
        const problems = [dependencies.llm, dependencies.graph].filter((item) => !item.healthy).map((item) => item.detail);
        setNotice(`Connected with fallback: ${problems.join(" · ")}`);
      }
    }).catch((error: Error) => {
      if (!active) return;
      setRuntimeStatus("offline");
      setNotice(`Backend unavailable: ${error.message}`);
    });
    return () => { active = false; };
  }, []);

  const activeTitle = conversations.find((item) => item.id === activeChat)?.title ?? "New conversation";
  const positionedNodes = useMemo(() => positionNodes(snapshot.nodes, impact), [snapshot.nodes, impact]);
  const positionedById = useMemo(() => new Map(positionedNodes.map((node) => [node.id, node])), [positionedNodes]);
  const visibleEdges = snapshot.edges.filter((edge) => positionedById.has(edge.source) && positionedById.has(edge.target)).slice(0, 18);

  function startNewChat() {
    setActiveChat(""); setSentPrompt(""); setAnswer(null); setImpact(null); setGenerationMode("fallback"); setComposer(""); setNotice(null);
  }

  function selectConversation(id: string) {
    const conversation = conversations.find((item) => item.id === id);
    setActiveChat(id); setSentPrompt(conversation?.prompt ?? ""); setAnswer(isDemoMode ? demoResult.answer : null); setImpact(null); setGenerationMode(isDemoMode ? "llm" : "fallback"); setNotice(null);
  }

  function handleAgentEvent(event: StreamEvent) {
    if (event.type === "agent_status") setAgentRuns((current) => ({ ...current, [event.run.agent]: event.run }));
    if (event.type === "result") { setSnapshot(event.result.snapshot); setImpact(event.result.impact); setGenerationMode(event.result.generation_mode); }
    if (event.type === "error") setNotice(event.message);
  }

  async function submitMessage(event: FormEvent) {
    event.preventDefault();
    const question = composer.trim();
    if (!question || thinking) return;
    setSentPrompt(question); setComposer(""); setAnswer(null); setThinking(true); setNotice(null);
    setAgentRuns(Object.fromEntries(agents.map((agent) => [agent.name, { agent: agent.name, status: "idle", detail: "Waiting" }])) as Record<AgentName, AgentRun>);
    try {
      const result = await streamQuestion(snapshot.workspace_id, question, { use_graph: graphEnabled, use_web: webEnabled }, handleAgentEvent);
      setAnswer(result.answer); setSnapshot(result.snapshot); setImpact(result.impact); setGenerationMode(result.generation_mode);
      if (result.impact) setActiveTab("Impact");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "The agent run failed.");
    } finally {
      setThinking(false);
    }
  }

  async function chooseFiles(files?: FileList | null) {
    if (!files?.length || uploading) return;
    const selected = Array.from(files);
    setUploading(true); setNotice(null); setFileNames(selected.map((file) => file.name));
    try {
      const next = await uploadDocuments(snapshot.workspace_id, selected);
      setSnapshot(next); setActiveTab("Knowledge Graph");
      if (isDemoMode) setNotice("Demo mode is active. Start the included FastAPI backend for real file extraction.");
      else if (next.ingestion.warnings.length) setNotice(next.ingestion.warnings.join(" · "));
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Upload failed.");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  return (
    <main className="graphrag-app">
      <header className="app-brand">
        <div className="brand-mark"><Icon name="network" size={21}/></div><h1>BIAA</h1>
        <span className={`runtime-mode ${isDemoMode ? "demo" : runtimeStatus}`}>{isDemoMode ? "Demo data" : runtimeStatus === "checking" ? "Checking backend" : runtimeStatus === "degraded" ? "Fallback active" : runtimeStatus === "offline" ? "Backend offline" : "Backend connected"}</span>
      </header>

      <div className="workspace-grid">
        <aside className="panel chat-sidebar" aria-label="Chat history">
          <div className="new-chat-row">
            <button className="new-chat-button" onClick={startNewChat}><Icon name="plus" size={18}/><span>New chat</span></button>
            <button className="square-button" aria-label="Compose new chat" onClick={startNewChat}><Icon name="compose" size={18}/></button>
          </div>
          <div className="history-group"><p className="eyebrow">Today</p><nav className="conversation-list">
            {conversations.map((conversation) => <button key={conversation.id} className={`conversation-item ${activeChat === conversation.id ? "active" : ""}`} onClick={() => selectConversation(conversation.id)}>{conversation.title}</button>)}
          </nav></div>
          <p className="eyebrow yesterday">Yesterday</p>
        </aside>

        <section className="panel pipeline-panel" aria-labelledby="pipeline-title">
          <div className="pipeline-header"><h2 id="pipeline-title">Agent Pipeline</h2><span className="live-status"><i/>{thinking ? "Running" : "Live"}</span></div>
          <div className="agent-timeline"><div className="timeline-line" aria-hidden="true"/>
            {agents.map((agent, index) => {
              const run = agentRuns[agent.name];
              const open = expandedAgent === index;
              return <div className="agent-step" key={agent.name}>
                <div className={`step-number ${run.status}`}>{run.status === "completed" ? "✓" : index + 1}</div>
                <button className={`agent-card ${run.status} ${open ? "open" : ""}`} onClick={() => setExpandedAgent(open ? null : index)} aria-expanded={open}>
                  <span className="agent-icon"><Icon name={agent.icon} size={19}/></span>
                  <span className="agent-copy"><strong>{agent.name}</strong><small>{agent.description}</small>{open && <em>{run.detail}{run.elapsed_ms ? ` · ${run.elapsed_ms}ms` : ""}</em>}</span>
                </button>
              </div>;
            })}
          </div>
          <button className="optional-agents" onClick={() => setNotice("Optional domain agents can be added after the core GraphRAG flow.")}><span><i/>Optional agents available</span><Icon name="chevron" size={16}/></button>
        </section>

        <section className="panel chat-workspace" aria-label="Conversation">
          <header className="chat-header"><h2>{activeTitle}</h2><button className="icon-button more-button" aria-label="More conversation options">•••</button></header>
          <div className="messages" aria-live="polite">
            {!sentPrompt ? <div className="empty-chat"><span className="assistant-avatar large"><Icon name="spark" size={22}/></span><h3>Start with your knowledge</h3><p>Attach documents or ask a connected question.</p></div> : <>
              <div className="user-message-block"><div className="message-meta user-meta"><span>You</span><time>now</time></div><div className="user-bubble">{sentPrompt}</div></div>
              <div className="assistant-message-block">
                <div className="message-meta assistant-meta"><span className="assistant-avatar"><Icon name="spark" size={13}/></span><strong>BIAA</strong><time>{thinking ? "working now" : `grounded answer · ${generationMode}`}</time></div>
                {thinking ? <div className="thinking-state"><span className="thinking-dot"/><span className="thinking-dot"/><span className="thinking-dot"/><p>Connecting evidence across your knowledge graph…</p></div> : answer ? <div className="assistant-answer">
                  <StructuredAnswer answer={answer}/>
                  {snapshot.insights.slice(0, 3).map((insight) => <div className="answer-point" key={insight.title}><span className="point-icon"><Icon name={insight.kind === "risk" ? "shield" : insight.kind === "opportunity" ? "chart" : "insight"} size={15}/></span><div><strong>{insight.kind === "insight" ? "Key insight" : insight.kind[0].toUpperCase() + insight.kind.slice(1)}</strong><p>{insight.title}</p></div></div>)}
                  {impact && <button className="answer-impact-link" onClick={() => setActiveTab("Impact")}><Icon name="network" size={15}/>View {impact.affected_node_ids.length}-entity impact map</button>}
                  <p className="follow-up-copy">Every claim is restricted to retrieved source evidence.</p>
                </div> : null}
                {!thinking && answer && <div className="message-actions"><button aria-label="Helpful"><Icon name="thumb-up" size={17}/></button><button aria-label="Not helpful"><Icon name="thumb-down" size={17}/></button><button aria-label="Copy answer" onClick={() => navigator.clipboard?.writeText(answer)}><Icon name="copy" size={17}/></button><button aria-label="Run again" onClick={() => setComposer(sentPrompt)}><Icon name="refresh" size={17}/></button></div>}
              </div>
            </>}
          </div>
          {notice && <div className="app-notice" role="status"><span>{notice}</span><button onClick={() => setNotice(null)} aria-label="Dismiss message">×</button></div>}
          <form className="composer" onSubmit={submitMessage}>
            {!!fileNames.length && <div className="file-chip"><Icon name="source" size={15}/><span>{fileNames.length > 1 ? `${fileNames.length} files · ${fileNames.join(", ")}` : fileNames[0]}</span><small>{uploading ? "Building one combined graph…" : snapshot.ingestion.extraction_mode === "llm" ? "Combined graph ready · AI extracted ✓" : snapshot.ingestion.extraction_mode === "hybrid" ? "Combined graph ready · partial fallback" : "Combined graph ready · fallback"}</small><button type="button" onClick={() => setFileNames([])} aria-label="Clear attachment label">×</button></div>}
            <div className="composer-main"><input aria-label="Ask a follow-up question" placeholder="Ask a follow-up question..." value={composer} onChange={(event) => setComposer(event.target.value)} disabled={thinking || uploading || runtimeStatus === "offline"}/><button className="send-button" type="submit" aria-label="Send message" disabled={thinking || uploading || !composer.trim()}><Icon name="send" size={19}/></button></div>
            <div className="composer-tools">
              <input ref={fileInput} className="hidden-file-input" type="file" multiple accept=".pdf,.csv,.json,.txt,.md" onChange={(event) => chooseFiles(event.target.files)}/>
              <button type="button" onClick={() => fileInput.current?.click()} disabled={uploading || (!isDemoMode && !snapshot.workspace_id)}><Icon name="paperclip" size={15}/>{uploading ? "Processing" : "Attach files"}</button>
              <button type="button" className={webEnabled ? "selected" : ""} onClick={() => setWebEnabled(!webEnabled)}><Icon name="globe" size={15}/>Web Search</button>
              <button type="button" className={`graph-toggle ${graphEnabled ? "selected" : ""}`} onClick={() => setGraphEnabled(!graphEnabled)}><i/>Use graph context</button>
            </div>
          </form>
          <p className="chat-disclaimer">Answers are grounded in uploaded evidence. Verify critical decisions.</p>
        </section>

        <section className={`panel knowledge-workspace ${graphExpanded ? "expanded" : ""}`} aria-label="Knowledge workspace">
          <header className="knowledge-tabs" role="tablist">
            {["Knowledge Graph", "Impact", "Workflow", "Sources", "Insights"].map((tab) => <button key={tab} role="tab" aria-selected={activeTab === tab} className={activeTab === tab ? "active" : ""} onClick={() => setActiveTab(tab)}>{tab}</button>)}
          </header>
          {activeTab === "Knowledge Graph" && <div className="knowledge-content">
            <div className="stage-row">{stages.map((stage, index) => <div className="stage-card" key={stage.title}><span className="stage-number">{index + 1}</span><span className="stage-icon"><Icon name={stage.icon} size={27}/></span><strong>{stage.title}</strong><small>{stage.subtitle}</small>{index < stages.length - 1 && <span className="stage-arrow">›</span>}</div>)}</div>
            <section className="graph-preview">
              <div className="graph-heading"><h3>Knowledge Graph Preview <span>i</span></h3><div><span>{snapshot.stats.nodes} nodes&nbsp; · &nbsp;{snapshot.stats.edges} edges</span><button onClick={() => setGraphExpanded(!graphExpanded)} aria-label="Toggle expanded graph"><Icon name="expand" size={15}/></button></div></div>
              <div className="graph-canvas" onClick={() => selectedNode && setSelectedNode(null)}>
                <svg viewBox="0 0 560 300" preserveAspectRatio="xMidYMin meet" role="img" aria-label="Interactive knowledge graph">
                  <defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 Z" fill="#7d888d"/></marker><filter id="nodeGlow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="5" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
                  <g className="graph-scene" style={{ transform: `scale(${graphZoom})`, transformOrigin: "50% 50%" }}>
                    <g className="graph-edges">{visibleEdges.map((edge) => { const source = positionedById.get(edge.source)!; const target = positionedById.get(edge.target)!; return <g className={impact?.affected_edge_ids.includes(edge.id) ? "impact-edge" : ""} key={edge.id}><line x1={source.x} y1={source.y} x2={target.x} y2={target.y} markerEnd="url(#arrow)"/><text x={(source.x + target.x) / 2} y={(source.y + target.y) / 2 - 5}>{edge.type}</text></g>; })}</g>
                    {positionedNodes.map((node) => <g key={node.id} className={`graph-node ${node.className} ${impact?.target_node_id === node.id ? "impact-target" : impact?.affected_node_ids.includes(node.id) ? "impact-affected" : ""}`} onMouseEnter={() => setSelectedNode(node)} onFocus={() => setSelectedNode(node)} onClick={(event) => { event.stopPropagation(); setSelectedNode(node); }} role="button" tabIndex={0} aria-label={`${node.label}: ${node.detail}`}><circle cx={node.x} cy={node.y} r={node.r}/><text x={node.x} y={node.y - 3} textAnchor="middle"><tspan x={node.x}>{node.lines[0].slice(0, 14)}</tspan><tspan x={node.x} dy="13">{node.lines[1].slice(0, 14)}</tspan></text></g>)}
                  </g>
                </svg>
                <div className="graph-legend" aria-label="Graph legend"><span><i className="product"/>Product / system</span><span><i className="person"/>People</span><span><i className="company"/>Organization</span><span><i className="metric"/>Metric</span><span><i className="location"/>Location</span></div>
                {selectedNode && <div className="node-popover" onClick={(event) => event.stopPropagation()}><button onClick={() => setSelectedNode(null)} aria-label="Close node details">×</button><strong>{selectedNode.label}</strong><span>{selectedNode.type} · {selectedNode.detail}</span><small>{selectedNode.source_ids.length} supporting source{selectedNode.source_ids.length === 1 ? "" : "s"}</small></div>}
                <div className="zoom-controls"><button disabled={graphZoom >= 1.08} onClick={() => setGraphZoom(Math.min(1.08, graphZoom + 0.08))} aria-label="Zoom in">+</button><button disabled={graphZoom <= 0.76} onClick={() => setGraphZoom(Math.max(0.76, graphZoom - 0.08))} aria-label="Zoom out">−</button></div>
              </div>
            </section>
            <div className="summary-grid">
              <button className="summary-card" onClick={() => setActiveTab("Sources")}><h4><span><Icon name="source" size={21}/></span>Sources</h4><dl><div><dt>Documents</dt><dd>{snapshot.stats.documents}</dd></div><div><dt>Datasets</dt><dd>{snapshot.stats.datasets}</dd></div></dl></button>
              <button className="summary-card" onClick={() => setActiveTab("Workflow")}><h4><span><Icon name="link" size={21}/></span>Linked Relationships</h4><dl><div><dt>Entities</dt><dd>{snapshot.stats.nodes}</dd></div><div><dt>Relationships</dt><dd>{snapshot.stats.edges}</dd></div></dl></button>
              <button className="summary-card" onClick={() => setActiveTab("Insights")}><h4><span><Icon name="insight" size={21}/></span>Insights</h4><dl><div><dt>Generated</dt><dd>{snapshot.insights.length}</dd></div><div><dt>Grounding</dt><dd>Verified</dd></div></dl></button>
            </div>
          </div>}
          {activeTab === "Impact" && <ImpactView impact={impact} onTryScenario={() => setComposer("What happens if Cloud Analytics is discontinued?")}/>}
          {activeTab === "Workflow" && <WorkflowView runs={agentRuns} question={sentPrompt}/>}
          {activeTab === "Sources" && <SourcesView documents={snapshot.sources}/>}
          {activeTab === "Insights" && <InsightsView insights={snapshot.insights}/>}
        </section>
      </div>
    </main>
  );
}

function ImpactView({ impact, onTryScenario }: { impact: ImpactResult | null; onTryScenario: () => void }) {
  if (!impact) return <div className="tab-view impact-view impact-empty"><span className="view-icon"><Icon name="network" size={24}/></span><h3>Simulate a decision before making it</h3><p>Ask a “what if” question. The simulator will traverse the graph, expose affected entities and metrics, and keep the original graph unchanged.</p><button onClick={onTryScenario}>Try: discontinue Cloud Analytics</button></div>;
  const confidence = Math.round(impact.confidence * 100);
  return <div className="tab-view impact-view">
    <div className="tab-view-heading"><span className="view-icon"><Icon name="network" size={21}/></span><div><h3>Impact simulation</h3><p>{impact.scenario}</p></div><span className="read-only-badge">Read-only</span></div>
    <div className="impact-hero"><div><small>Target</small><strong>{impact.target_label}</strong><span>{impact.max_depth}-hop blast radius</span></div><div className="confidence-ring"><strong>{confidence}%</strong><small>confidence</small></div></div>
    <div className="impact-comparison"><article><small>Before</small><strong>{impact.before.nodes} nodes</strong><span>{impact.before.edges} relationships</span></article><span className="impact-arrow">→</span><article className="after"><small>Scenario view</small><strong>{impact.after.nodes} nodes</strong><span>{impact.after.edges} relationships remain</span></article></div>
    <div className="impact-stats"><article><strong>{impact.affected_node_ids.length}</strong><span>Affected entities</span></article><article><strong>{impact.affected_edge_ids.length}</strong><span>Exposed links</span></article><article><strong>{Object.keys(impact.categories).length}</strong><span>Entity types</span></article></div>
    <section className="impact-section"><h4>Exposure by type</h4><div className="impact-categories">{Object.entries(impact.categories).map(([name, count]) => <span key={name}><strong>{count}</strong>{name}</span>)}</div></section>
    <section className="impact-section"><h4>Affected people, organizations and assets</h4>{impact.entities.length ? <div className="impact-entities">{impact.entities.map((entity) => <article className={`severity-${entity.severity}`} key={entity.node_id}><div><span className="severity-dot"/><small>{entity.severity} · hop {entity.hop}</small></div><strong>{entity.label}</strong><em>{entity.type}</em><p>{entity.reason}</p></article>)}</div> : <p className="impact-no-paths">No connected dependencies were found for this target. Add documents that name its owners, users, revenue, systems, suppliers or locations.</p>}</section>
    {!!impact.metrics.length && <section className="impact-section"><h4>Measurable exposure</h4><div className="impact-metrics">{impact.metrics.map((metric) => <article key={`${metric.label}-${metric.value}`}><small>{metric.category}</small><strong>{metric.value}</strong><span>{metric.label}</span></article>)}</div></section>}
    {!!impact.paths.length && <section className="impact-section"><h4>Evidence paths</h4><div className="impact-paths">{impact.paths.slice(0, 8).map((path, index) => <article key={`${path.node_ids.join("-")}-${index}`}><span>{index + 1}</span><div><strong>{path.labels.join(" → ")}</strong><small>{path.relationships.join(" · ")}</small><p>{path.evidence[path.evidence.length - 1]}</p></div></article>)}</div></section>}
    <section className="impact-assumptions"><h4>Simulation boundary</h4>{impact.assumptions.map((assumption) => <p key={assumption}><Icon name="shield" size={14}/>{assumption}</p>)}</section>
  </div>;
}

function WorkflowView({ runs, question }: { runs: Record<AgentName, AgentRun>; question: string }) {
  return <div className="tab-view workflow-view">
    <div className="tab-view-heading"><span className="view-icon"><Icon name="network" size={21}/></span><div><h3>Agent workflow</h3><p>How the current answer was created and verified.</p></div></div>
    <div className="workflow-question"><small>User question</small><p>{question || "Waiting for a question"}</p></div>
    <div className="workflow-list">{agents.map((agent, index) => { const run = runs[agent.name]; return <div className="workflow-row" key={agent.name}><span className={`workflow-status ${run.status}`}>{run.status === "completed" ? "✓" : index + 1}</span><span className="agent-icon"><Icon name={agent.icon} size={18}/></span><div><strong>{agent.name}</strong><p>{run.detail}</p></div><small>{run.status}</small></div>; })}</div>
    <div className="grounded-banner"><Icon name="shield" size={19}/><span><strong>Evidence boundary active</strong>The reviewer rejects unsupported claims.</span></div>
  </div>;
}

function SourcesView({ documents }: { documents: SourceDocument[] }) {
  const [selected, setSelected] = useState(0);
  const safeSelected = Math.min(selected, Math.max(0, documents.length - 1));
  const document = documents[safeSelected];
  return <div className="tab-view sources-view">
    <div className="tab-view-heading"><span className="view-icon"><Icon name="source" size={21}/></span><div><h3>Grounded sources</h3><p>{documents.length} uploaded sources connected to this workspace.</p></div></div>
    {!document ? <EmptyTab title="No sources yet" copy="Attach a PDF, CSV, JSON, Markdown, or text file to build the graph."/> : <div className="sources-layout"><div className="source-list">{documents.map((item, index) => <button className={safeSelected === index ? "active" : ""} key={item.id} onClick={() => setSelected(index)}><span className="file-type">{item.name.split(".").pop()?.toUpperCase()}</span><span><strong>{item.name}</strong><small>{item.mime_type}</small></span><b>›</b></button>)}</div>
      <article className="source-preview"><div><small>Source preview</small><strong>{document.name}</strong></div><span className="page-label">{document.pages.length ? `${document.pages.length} readable page${document.pages.length === 1 ? "" : "s"} · ${document.chunk_count} chunk${document.chunk_count === 1 ? "" : "s"}` : "Structured data"}</span><blockquote>“{document.excerpt}”</blockquote><p><Icon name="link" size={15}/> Available to the Graph Agent</p></article>
    </div>}
  </div>;
}

function InsightsView({ insights }: { insights: Insight[] }) {
  return <div className="tab-view insights-view">
    <div className="tab-view-heading"><span className="view-icon"><Icon name="insight" size={21}/></span><div><h3>Connected insights</h3><p>Patterns found across documents, entities, and metrics.</p></div></div>
    {!insights.length ? <EmptyTab title="No insights yet" copy="Upload evidence and ask a question to generate connected insights."/> : <div className="large-insight-grid">{insights.map((item) => <article key={item.title}><span className={`insight-label ${item.kind === "insight" ? "positive" : item.kind}`}>{item.kind === "insight" ? "Key insight" : item.kind}</span><h4>{item.title}</h4><p>{item.description}</p><small>{item.supporting_sources} supporting sources · {item.relationships} relationships</small></article>)}</div>}
  </div>;
}

function EmptyTab({ title, copy }: { title: string; copy: string }) {
  return <div className="empty-tab"><h4>{title}</h4><p>{copy}</p></div>;
}
