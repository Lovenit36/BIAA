from __future__ import annotations

import re
import logging
import asyncio
from dataclasses import dataclass
from hashlib import sha1

from .documents import ParsedChunk
from .llm import LLMClient
from .models import GraphEdge, GraphNode, Insight


STOP_ENTITIES = {
    "The", "This", "That", "These", "A", "An", "In", "On", "For", "From",
    "Quarter", "Page", "Report", "Data", "Key", "Summary",
}

logger = logging.getLogger(__name__)


@dataclass
class ExtractionResult:
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    insights: list[Insight]
    mode: str
    warnings: list[str]


def slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return normalized[:64] or sha1(value.encode()).hexdigest()[:12]


class EntityExtractor:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def extract(self, chunks: list[ParsedChunk]) -> ExtractionResult:
        if not chunks:
            return ExtractionResult([], [], [], "fallback", ["No text chunks were available for extraction."])
        if not self.llm.available:
            nodes, edges, insights = self._extract_heuristically(chunks)
            return ExtractionResult(
                nodes,
                edges,
                insights,
                "fallback",
                ["LLM extraction is not configured; deterministic extraction was used."],
            )

        selected_chunks = self._balanced_chunks(chunks)
        results: list[tuple[list[GraphNode], list[GraphEdge], list[Insight]]] = []
        warnings: list[str] = []
        if len(selected_chunks) < len(chunks):
            warnings.append(
                f"The upload contained {len(chunks)} text chunks; {len(selected_chunks)} balanced chunks were used for bounded graph extraction."
            )
        batches = self._batch_chunks(selected_chunks)
        semaphore = asyncio.Semaphore(3)

        async def extract_batch(index: int, batch: list[ParsedChunk]):
            async with semaphore:
                try:
                    extracted = await self._extract_with_llm(batch)
                    if not extracted[0]:
                        raise ValueError("the model returned no grounded entities")
                    return extracted, None
                except Exception as exc:
                    logger.warning("LLM extraction batch %s failed: %s", index, type(exc).__name__)
                    return self._extract_heuristically(batch), f"Extraction batch {index} used deterministic fallback: {str(exc)[:240]}"

        batch_results = await asyncio.gather(
            *(extract_batch(index, batch) for index, batch in enumerate(batches, start=1))
        )
        llm_batches = 0
        for extracted, warning in batch_results:
            results.append(extracted)
            if warning:
                warnings.append(warning)
            else:
                llm_batches += 1
        nodes, edges, insights = self._merge_results(results)
        mode = "llm" if llm_batches == len(results) else "hybrid" if llm_batches else "fallback"
        return ExtractionResult(nodes, edges, insights, mode, warnings)

    @staticmethod
    def _batch_chunks(chunks: list[ParsedChunk], max_chars: int = 18000) -> list[list[ParsedChunk]]:
        batches: list[list[ParsedChunk]] = []
        current: list[ParsedChunk] = []
        size = 0
        for chunk in chunks:
            chunk_size = len(chunk.text) + 120
            if current and size + chunk_size > max_chars:
                batches.append(current)
                current, size = [], 0
            current.append(chunk)
            size += chunk_size
        if current:
            batches.append(current)
        return batches

    @staticmethod
    def _balanced_chunks(chunks: list[ParsedChunk], max_chars: int = 144000) -> list[ParsedChunk]:
        by_source: dict[str, list[ParsedChunk]] = {}
        for chunk in chunks:
            by_source.setdefault(chunk.source_id, []).append(chunk)
        selected: list[ParsedChunk] = []
        size = 0
        index = 0
        while by_source:
            progressed = False
            for source_id in list(by_source):
                source_chunks = by_source[source_id]
                if index >= len(source_chunks):
                    by_source.pop(source_id, None)
                    continue
                chunk = source_chunks[index]
                if selected and size + len(chunk.text) > max_chars:
                    return selected
                selected.append(chunk)
                size += len(chunk.text)
                progressed = True
            if not progressed:
                break
            index += 1
        return selected

    @staticmethod
    def _merge_results(
        results: list[tuple[list[GraphNode], list[GraphEdge], list[Insight]]],
    ) -> tuple[list[GraphNode], list[GraphEdge], list[Insight]]:
        nodes: dict[str, GraphNode] = {}
        edges: dict[str, GraphEdge] = {}
        insights: dict[str, Insight] = {}
        for batch_nodes, batch_edges, batch_insights in results:
            for node in batch_nodes:
                current = nodes.get(node.id)
                if current:
                    current.source_ids = sorted(set(current.source_ids + node.source_ids))
                    if len(node.detail) > len(current.detail):
                        current.detail = node.detail
                    if current.type == "Entity" and node.type != "Entity":
                        current.type = node.type
                else:
                    nodes[node.id] = node
            for edge in batch_edges:
                current = edges.get(edge.id)
                if current:
                    current.source_ids = sorted(set(current.source_ids + edge.source_ids))
                    if len(edge.evidence) > len(current.evidence):
                        current.evidence = edge.evidence
                else:
                    edges[edge.id] = edge
            for insight in batch_insights:
                insights.setdefault(insight.title.casefold(), insight)
        allowed_ids = list(nodes)[:80]
        allowed = set(allowed_ids)
        return (
            [nodes[node_id] for node_id in allowed_ids],
            [edge for edge in edges.values() if edge.source in allowed and edge.target in allowed][:140],
            list(insights.values())[:12],
        )

    async def _extract_with_llm(self, chunks: list[ParsedChunk]) -> tuple[list[GraphNode], list[GraphEdge], list[Insight]]:
        valid_source_ids = {chunk.source_id for chunk in chunks}
        evidence = "\n\n".join(
            f"[SOURCE:{chunk.source_id} | {chunk.name} | page {chunk.page or '-'}]\n{chunk.text}"
            for chunk in chunks
        )
        payload = await self.llm.complete_json(
            "You extract a compact factual knowledge graph. Return JSON only. Never add facts not present in evidence.",
            """Extract the most decision-useful entities, relationships, and insights.
Schema:
{
  "nodes": [{"name":"", "type":"Person|Organization|Product|Service|Team|Department|Customer|Supplier|Location|Region|Metric|Event|Asset|System|Contract|Project|Process|Topic", "description":"", "source_ids":[""]}],
  "relationships": [{"source":"exact node name", "target":"exact node name", "type":"UPPER_SNAKE_CASE", "evidence":"short quote or paraphrase", "source_ids":[""]}],
  "insights": [{"kind":"insight|risk|opportunity", "title":"", "description":"", "source_ids":[""], "relationship_count":1}]
}
Use only SOURCE ids shown below. Include people, companies, teams, products, services, systems, customers, suppliers, locations, assets, contracts, processes, and measurable values whenever present. Capture dependency verbs precisely (OWNS, EMPLOYED_BY, SUPPORTS, DEPENDS_ON, SUPPLIES, LOCATED_IN, GENERATES, SERVES, OPERATES, MANAGES). Merge duplicate names. Keep at most 30 nodes, 50 relationships, and 6 insights.

EVIDENCE:
""" + evidence,
        )
        nodes: dict[str, GraphNode] = {}
        for item in payload.get("nodes", [])[:30]:
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            source_ids = [str(value) for value in item.get("source_ids", []) if str(value) in valid_source_ids][:10]
            if not source_ids:
                continue
            node = GraphNode(
                id=slug(name),
                label=name,
                type=str(item.get("type", "Entity")),
                detail=str(item.get("description", ""))[:260],
                source_ids=source_ids,
            )
            nodes[node.id] = node
        edges: list[GraphEdge] = []
        for item in payload.get("relationships", [])[:50]:
            source, target = slug(str(item.get("source", ""))), slug(str(item.get("target", "")))
            if source not in nodes or target not in nodes or source == target:
                continue
            edge_type = re.sub(r"[^A-Z0-9_]+", "_", str(item.get("type", "RELATED_TO")).upper()).strip("_") or "RELATED_TO"
            edge_id = sha1(f"{source}|{edge_type}|{target}".encode()).hexdigest()[:16]
            source_ids = [str(value) for value in item.get("source_ids", []) if str(value) in valid_source_ids][:10]
            if not source_ids:
                source_ids = sorted(set(nodes[source].source_ids + nodes[target].source_ids))[:10]
            edges.append(GraphEdge(id=edge_id, source=source, target=target, type=edge_type, evidence=str(item.get("evidence", ""))[:320], source_ids=source_ids))
        insights = [
            Insight(
                kind=item.get("kind", "insight") if item.get("kind") in {"insight", "risk", "opportunity"} else "insight",
                title=str(item.get("title", "Connected finding"))[:100],
                description=str(item.get("description", ""))[:360],
                supporting_sources=len(set(item.get("source_ids", []))),
                relationships=int(item.get("relationship_count", 0) or 0),
            )
            for item in payload.get("insights", [])[:6]
            if item.get("title")
        ]
        return list(nodes.values()), edges, insights

    def _extract_heuristically(self, chunks: list[ParsedChunk]) -> tuple[list[GraphNode], list[GraphEdge], list[Insight]]:
        nodes: dict[str, GraphNode] = {}
        edges: dict[str, GraphEdge] = {}
        sentence_facts: list[tuple[str, str]] = []
        pattern = re.compile(r"\b(?:[A-Z][A-Za-z0-9+&-]*(?:\s+[A-Z][A-Za-z0-9+&-]*){0,3})\b")
        metric_pattern = re.compile(r"(?<![A-Za-z])(?:€|\$)?\d[\d,.]*\s?(?:%|percent|million|billion|k|K)?(?![A-Za-z])")
        for chunk in chunks:
            sentences = re.split(r"(?<=[.!?])\s+|\n+", chunk.text)
            for sentence in sentences:
                if len(sentence) < 12:
                    continue
                names = []
                for match in pattern.findall(sentence):
                    name = match.strip()
                    if name in STOP_ENTITIES or len(name) < 3 or name.isupper() and len(name) <= 2:
                        continue
                    if name not in names:
                        names.append(name)
                metrics = [value.strip() for value in metric_pattern.findall(sentence) if any(char.isdigit() for char in value)]
                for name in names[:5]:
                    node_id = slug(name)
                    current = nodes.get(node_id)
                    source_ids = sorted(set((current.source_ids if current else []) + [chunk.source_id]))
                    lower = name.casefold()
                    sentence_lower = sentence.casefold()
                    if lower in {"emea", "europe", "germany", "berlin", "america", "asia", "apac"}:
                        node_type = "Region"
                    elif re.search(r"\b(gmbh|inc|ltd|llc|corp|company|organization)\b", lower):
                        node_type = "Organization"
                    elif re.search(r"\b(team|department|operations|engineering|sales|marketing|finance)\b", lower):
                        node_type = "Team"
                    elif re.search(r"\b(customer|client|account)\b", lower):
                        node_type = "Customer"
                    elif len(name.split()) in {2, 3} and re.search(r"\b(employee|manager|director|lead|engineer|analyst|works|reports)\b", sentence_lower):
                        node_type = "Person"
                    elif re.search(r"\b(product|service|platform|application|system)\b", sentence_lower):
                        node_type = "Product"
                    else:
                        node_type = "Entity"
                    nodes[node_id] = GraphNode(id=node_id, label=name, type=node_type, detail=sentence[:220], source_ids=source_ids)
                for metric in metrics[:2]:
                    metric_id = slug(f"metric-{metric}")
                    nodes[metric_id] = GraphNode(id=metric_id, label=metric, type="Metric", detail=sentence[:220], source_ids=[chunk.source_id])
                    if names:
                        source = slug(names[0])
                        edge_id = sha1(f"{source}|HAS_METRIC|{metric_id}".encode()).hexdigest()[:16]
                        edges[edge_id] = GraphEdge(id=edge_id, source=source, target=metric_id, type="HAS_METRIC", evidence=sentence[:300], source_ids=[chunk.source_id])
                if len(names) >= 2:
                    source, target = slug(names[0]), slug(names[1])
                    lower_sentence = sentence.casefold()
                    edge_type = (
                        "DEPENDS_ON" if re.search(r"\b(depends? on|requires?|relies? on)\b", lower_sentence)
                        else "SUPPORTS" if re.search(r"\b(supports?|maintains?|enables?)\b", lower_sentence)
                        else "EMPLOYED_BY" if re.search(r"\b(works? (?:for|at)|employed by)\b", lower_sentence)
                        else "GENERATES" if re.search(r"\b(generates?|revenue|sales)\b", lower_sentence)
                        else "MANAGES" if re.search(r"\b(manages?|owns?|leads?)\b", lower_sentence)
                        else "SERVES" if re.search(r"\b(serves?|customers?|clients?)\b", lower_sentence)
                        else "LOCATED_IN" if re.search(r"\b(located|based|region)\b", lower_sentence)
                        else "RELATED_TO"
                    )
                    edge_id = sha1(f"{source}|{edge_type}|{target}".encode()).hexdigest()[:16]
                    edges[edge_id] = GraphEdge(id=edge_id, source=source, target=target, type=edge_type, evidence=sentence[:300], source_ids=[chunk.source_id])
                if metrics or re.search(r"\b(risk|increase|decrease|growth|opportunity|highest|lowest)\b", sentence, re.I):
                    sentence_facts.append((sentence[:280], chunk.source_id))
        ranked_nodes = sorted(nodes.values(), key=lambda item: (-len(item.source_ids), item.label))[:24]
        allowed = {node.id for node in ranked_nodes}
        ranked_edges = [edge for edge in edges.values() if edge.source in allowed and edge.target in allowed][:36]
        insights: list[Insight] = []
        for sentence, _source in sentence_facts[:3]:
            kind = "risk" if re.search(r"\b(risk|decrease|loss|cost|rising|increased)\b", sentence, re.I) else "opportunity" if re.search(r"\b(opportunity|growth|demand|potential)\b", sentence, re.I) else "insight"
            insights.append(Insight(kind=kind, title=sentence[:82].rstrip("., "), description=sentence, supporting_sources=1, relationships=sum(sentence[:40] in edge.evidence for edge in ranked_edges)))
        return ranked_nodes, ranked_edges, insights
