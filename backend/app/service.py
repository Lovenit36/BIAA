from __future__ import annotations

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from .documents import ParsedChunk, parse_document
from .extractor import EntityExtractor
from .graph_store import GraphStore
from .models import (
    GraphComparison,
    GraphEdge,
    GraphNode,
    ImpactedEntity,
    ImpactMetric,
    ImpactPath,
    ImpactResult,
    Insight,
    IngestionStatus,
    SourceDocument,
    WorkspaceSnapshot,
    WorkspaceStats,
)


GENERIC_QUERY_TERMS = {
    "the", "and", "are", "was", "were", "has", "have", "does", "this", "that",
    "with", "where", "when", "how", "why", "who", "will", "would", "could",
    "should", "there", "what", "which", "show", "tell", "give", "summary", "summarize", "key",
    "insight", "insights", "risk", "risks", "opportunity", "opportunities",
    "connected", "evidence", "document", "documents", "report", "reports",
    "uploaded", "material", "across", "from", "about", "into", "their",
}


@dataclass
class WorkspaceState:
    id: str
    chunks: list[ParsedChunk] = field(default_factory=list)
    sources: dict[str, SourceDocument] = field(default_factory=dict)
    insights: list[Insight] = field(default_factory=list)
    ingestion: IngestionStatus = field(default_factory=IngestionStatus)


@dataclass
class EvidenceBundle:
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    sources: list[SourceDocument]
    context: str

    @property
    def found(self) -> bool:
        return bool(self.sources)


class WorkspaceService:
    def __init__(self, graph: GraphStore, extractor: EntityExtractor) -> None:
        self.graph = graph
        self.extractor = extractor
        self.workspaces: dict[str, WorkspaceState] = {}

    def create(self) -> WorkspaceState:
        workspace_id = str(uuid.uuid4())
        state = WorkspaceState(id=workspace_id)
        self.workspaces[workspace_id] = state
        return state

    def get(self, workspace_id: str) -> WorkspaceState:
        state = self.workspaces.get(workspace_id)
        if not state:
            raise KeyError(workspace_id)
        return state

    async def ingest(self, workspace_id: str, files: list[tuple[str, str, bytes]]) -> WorkspaceSnapshot:
        state = self.get(workspace_id)
        new_chunks: list[ParsedChunk] = []
        new_sources: dict[str, SourceDocument] = {}
        warnings: list[str] = []
        for name, mime_type, payload in files:
            parsed = parse_document(name, mime_type, payload)
            if not parsed:
                raise ValueError(f"No readable text found in {name}")
            source_id = parsed[0].source_id
            if source_id in state.sources or source_id in new_sources:
                warnings.append(f"Skipped duplicate file: {name}")
                continue
            new_chunks.extend(parsed)
            pages = sorted({chunk.page for chunk in parsed if chunk.page is not None})
            first = parsed[0]
            new_sources[source_id] = SourceDocument(
                id=source_id,
                name=name,
                mime_type=mime_type or first.mime_type,
                page=first.page,
                excerpt=first.text[:360].replace("\n", " "),
                pages=pages,
                chunk_count=len(parsed),
            )
        if not new_chunks:
            state.ingestion = IngestionStatus(
                state="completed_with_warnings",
                extraction_mode="none",
                files_processed=0,
                chunks_processed=0,
                warnings=warnings or ["No new readable files were ingested."],
            )
            return self.snapshot(workspace_id)

        extraction = await self.extractor.extract(new_chunks)
        warnings.extend(extraction.warnings)
        if not extraction.nodes:
            raise ValueError("No grounded entities could be extracted from the uploaded files.")
        await self.graph.upsert(workspace_id, extraction.nodes, extraction.edges)

        # Commit workspace state only after every file parsed and graph extraction completed.
        state.sources.update(new_sources)
        state.chunks.extend(new_chunks)
        if extraction.insights:
            known = {item.title for item in state.insights}
            state.insights.extend(item for item in extraction.insights if item.title not in known)
            state.insights = state.insights[-12:]
        state.ingestion = IngestionStatus(
            state="completed_with_warnings" if warnings else "completed",
            extraction_mode=extraction.mode,
            files_processed=len(new_sources),
            chunks_processed=len(new_chunks),
            warnings=warnings[:8],
        )
        return self.snapshot(workspace_id)

    def snapshot(self, workspace_id: str) -> WorkspaceSnapshot:
        state = self.get(workspace_id)
        nodes, edges = self.graph.snapshot(workspace_id)
        sources = list(state.sources.values())
        datasets = sum(source.mime_type in {"text/csv", "application/json"} or source.name.lower().endswith((".csv", ".json")) for source in sources)
        return WorkspaceSnapshot(
            workspace_id=workspace_id,
            nodes=nodes,
            edges=edges,
            sources=sources,
            insights=state.insights,
            stats=WorkspaceStats(documents=len(sources) - datasets, datasets=datasets, nodes=len(nodes), edges=len(edges)),
            ingestion=state.ingestion,
        )

    def retrieve(
        self,
        workspace_id: str,
        question: str,
        use_graph: bool = True,
        preferred_source_ids: set[str] | None = None,
    ) -> EvidenceBundle:
        state = self.get(workspace_id)
        terms = {
            term for term in re.findall(r"[a-z0-9]+", question.casefold())
            if len(term) > 2 and term not in GENERIC_QUERY_TERMS
        }
        ranked: list[tuple[int, ParsedChunk]] = []
        for chunk in state.chunks:
            haystack = chunk.text.casefold()
            score = sum(1 + min(haystack.count(term), 3) for term in terms if term in haystack)
            ranked.append((score, chunk))
        if preferred_source_ids:
            ranked = [
                (score + (12 if chunk.source_id in preferred_source_ids else 0), chunk)
                for score, chunk in ranked
            ]
        if terms and not preferred_source_ids and (not ranked or max(score for score, _ in ranked) == 0):
            return EvidenceBundle([], [], [], "")
        ordered = sorted(ranked, key=lambda item: -item[0])
        selected_chunks: list[ParsedChunk] = []
        selected_ids: set[str] = set()
        # First take the strongest chunk from every relevant file so multi-PDF evidence is not starved.
        for score, chunk in ordered:
            if chunk.source_id in selected_ids:
                continue
            if score <= 0 and terms:
                continue
            selected_chunks.append(chunk)
            selected_ids.add(chunk.source_id)
            if len(selected_chunks) >= 8:
                break
        for score, chunk in ordered:
            if chunk in selected_chunks or (score <= 0 and terms and chunk.source_id not in (preferred_source_ids or set())):
                continue
            selected_chunks.append(chunk)
            if len(selected_chunks) >= 16:
                break
        source_ids = list(dict.fromkeys(chunk.source_id for chunk in selected_chunks))
        sources = [state.sources[source_id] for source_id in source_ids if source_id in state.sources]
        nodes, edges = self.graph.search(workspace_id, question) if use_graph else ([], [])
        context_parts = []
        for index, source in enumerate(sources, start=1):
            chunks = [chunk.text for chunk in selected_chunks if chunk.source_id == source.id]
            context_parts.append(f"[S{index}] {source.name}{f' page {source.page}' if source.page else ''}\n" + "\n".join(chunks)[:5000])
        if nodes:
            context_parts.append("GRAPH NODES:\n" + "\n".join(f"- {node.label} ({node.type}): {node.detail}" for node in nodes))
        if edges:
            labels = {node.id: node.label for node in nodes}
            context_parts.append("GRAPH RELATIONSHIPS:\n" + "\n".join(f"- {labels.get(edge.source, edge.source)} -[{edge.type}]-> {labels.get(edge.target, edge.target)}: {edge.evidence}" for edge in edges))
        return EvidenceBundle(nodes, edges, sources, "\n\n".join(context_parts))

    async def simulate_impact(
        self,
        workspace_id: str,
        scenario: str,
        max_depth: int = 3,
    ) -> ImpactResult:
        nodes, edges = self.graph.snapshot(workspace_id)
        target = self._select_impact_target(nodes, scenario)
        if target is None:
            raise ValueError("I could not match the scenario to an entity in the knowledge graph.")
        traversed = await self.graph.impact_paths(
            workspace_id,
            target.id,
            max_depth=max_depth,
        )
        node_by_id = {node.id: node for node in nodes}
        edge_by_id = {edge.id: edge for edge in edges}
        impact_paths: list[ImpactPath] = []
        affected_node_ids: set[str] = set()
        affected_edge_ids: set[str] = set()
        hop_by_node: dict[str, int] = {}
        reasons_by_node: dict[str, list[str]] = defaultdict(list)
        path_count_by_node: dict[str, int] = defaultdict(int)
        source_ids: set[str] = set(target.source_ids)
        for node_ids, edge_ids in sorted(traversed, key=lambda item: len(item[1])):
            path_nodes = [node_by_id[node_id] for node_id in node_ids if node_id in node_by_id]
            path_edges = [edge_by_id[edge_id] for edge_id in edge_ids if edge_id in edge_by_id]
            if len(path_nodes) < 2:
                continue
            affected_node_ids.update(node.id for node in path_nodes[1:])
            affected_edge_ids.update(edge.id for edge in path_edges)
            affected_id = path_nodes[-1].id
            hop_by_node[affected_id] = min(hop_by_node.get(affected_id, max_depth), len(path_edges))
            path_count_by_node[affected_id] += 1
            if path_edges and path_edges[-1].evidence:
                reasons_by_node[affected_id].append(path_edges[-1].evidence)
            path_sources = {
                source_id
                for item in [*path_nodes, *path_edges]
                for source_id in item.source_ids
            }
            source_ids.update(path_sources)
            impact_paths.append(
                ImpactPath(
                    node_ids=[node.id for node in path_nodes],
                    labels=[node.label for node in path_nodes],
                    relationships=[edge.type for edge in path_edges],
                    evidence=[edge.evidence for edge in path_edges if edge.evidence],
                    source_ids=sorted(path_sources),
                )
            )
        impacted_nodes = [
            node_by_id[node_id]
            for node_id in affected_node_ids
            if node_id in node_by_id
        ]
        categories: dict[str, int] = {}
        for node in impacted_nodes:
            category = self._impact_category(node.type)
            categories[category] = categories.get(category, 0) + 1
        impacted_entities = []
        for node in sorted(impacted_nodes, key=lambda item: (hop_by_node.get(item.id, max_depth), item.type, item.label)):
            hop = hop_by_node.get(node.id, max_depth)
            severity = "critical" if hop == 1 else "high" if hop == 2 else "medium" if hop == 3 else "low"
            reason = (reasons_by_node.get(node.id) or [node.detail or f"Connected to {target.label}"])[0]
            impacted_entities.append(
                ImpactedEntity(
                    node_id=node.id,
                    label=node.label,
                    type=self._impact_category(node.type),
                    hop=hop,
                    severity=severity,
                    path_count=path_count_by_node.get(node.id, 1),
                    reason=reason[:360],
                    source_ids=node.source_ids,
                )
            )
        metrics = self._impact_metrics(target, impacted_nodes, impact_paths)
        incident_edges = sum(
            edge.source == target.id or edge.target == target.id
            for edge in edges
        )
        confidence = round(
            min(
                0.96,
                0.52
                + min(len(source_ids), 5) * 0.065
                + min(len(impact_paths), 8) * 0.018,
            ),
            2,
        )
        return ImpactResult(
            scenario=scenario,
            target_node_id=target.id,
            target_label=target.label,
            max_depth=max_depth,
            affected_node_ids=sorted(affected_node_ids),
            affected_edge_ids=sorted(affected_edge_ids),
            categories=dict(sorted(categories.items(), key=lambda item: (-item[1], item[0]))),
            metrics=metrics[:10],
            paths=impact_paths[:12],
            entities=impacted_entities[:60],
            confidence=confidence,
            assumptions=[
                "Read-only simulation: no graph data was deleted or changed.",
                f"Blast radius follows incoming and outgoing relationships up to {max_depth} hops.",
                "A graph connection indicates exposure or dependency, not guaranteed causation.",
            ],
            before=GraphComparison(nodes=len(nodes), edges=len(edges)),
            after=GraphComparison(
                nodes=max(0, len(nodes) - 1),
                edges=max(0, len(edges) - incident_edges),
            ),
        )

    @staticmethod
    def _impact_category(node_type: str) -> str:
        value = (node_type or "Entity").casefold()
        if value in {"person", "people", "employee"}:
            return "People"
        if value in {"organization", "company", "business", "supplier", "customer"}:
            return "Organizations"
        if value in {"team", "department", "function"}:
            return "Teams"
        if value in {"product", "service", "platform", "system", "asset"}:
            return "Products & systems"
        if value in {"location", "region", "country", "city"}:
            return "Locations"
        if value in {"metric", "revenue", "cost", "kpi"}:
            return "Metrics"
        if value in {"project", "campaign", "event", "process", "contract"}:
            return "Operations"
        return node_type or "Entity"

    @staticmethod
    def _select_impact_target(
        nodes: list[GraphNode],
        scenario: str,
    ) -> GraphNode | None:
        normalized = scenario.casefold()
        scenario_terms = {
            term
            for term in re.findall(r"[a-z0-9]+", normalized)
            if len(term) > 2
            and term
            not in {
                "what", "happens", "happen", "impact", "affected", "affect",
                "discontinued", "discontinue", "removed", "remove", "closes",
                "closed", "close", "shuts", "shutdown", "fails", "failed",
                "disappears", "without", "would", "were", "from", "the",
            }
        }
        scored: list[tuple[int, int, GraphNode]] = []
        for node in nodes:
            label = node.label.casefold()
            label_terms = set(re.findall(r"[a-z0-9]+", label))
            score = len(scenario_terms & label_terms) * 4
            if label and label in normalized:
                score += 12
            scored.append((score, len(node.source_ids), node))
        if not scored:
            return None
        best = max(scored, key=lambda item: (item[0], item[1]))
        return best[2] if best[0] > 0 else None

    @staticmethod
    def _impact_metrics(
        target: GraphNode,
        impacted_nodes: list[GraphNode],
        paths: list[ImpactPath],
    ) -> list[ImpactMetric]:
        pattern = re.compile(
            r"(?:(?:€|\$|£)|(?:EUR|USD|GBP)\s?)\s?\d[\d,.]*(?:\s?(?:m|k|million|billion))?"
            r"|\d[\d,.]*\s?%"
            r"|\d[\d,.]*\s+(?:employees|people|customers|campaigns|teams|regions)",
            re.IGNORECASE,
        )
        candidates: list[tuple[str, str, list[str]]] = [
            (node.label, f"{node.label} {node.detail}", node.source_ids)
            for node in [target, *impacted_nodes]
        ]
        candidates.extend(
            (
                path.labels[-1] if path.labels else target.label,
                " ".join(path.evidence),
                path.source_ids,
            )
            for path in paths
        )
        metrics: list[ImpactMetric] = []
        seen: set[str] = set()
        for label, text, sources in candidates:
            for match in pattern.findall(text):
                value = match.strip()
                key = value.casefold()
                if key in seen:
                    continue
                seen.add(key)
                lower = value.casefold()
                category = (
                    "People"
                    if any(word in lower for word in ("employee", "people", "team"))
                    else "Customers"
                    if "customer" in lower
                    else "Revenue"
                    if value.startswith(("€", "$", "£", "EUR", "USD", "GBP"))
                    else "Performance"
                )
                metrics.append(
                    ImpactMetric(
                        label=label,
                        value=value,
                        category=category,
                        source_ids=sorted(set(sources)),
                    )
                )
        return metrics
