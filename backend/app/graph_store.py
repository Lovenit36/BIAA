from __future__ import annotations

import logging
import re
from collections import defaultdict
from hashlib import sha1

from neo4j import AsyncGraphDatabase

from .config import Settings
from .models import GraphEdge, GraphNode

logger = logging.getLogger(__name__)

LEGAL_SUFFIXES = {
    "ag", "co", "company", "corp", "corporation", "gmbh", "inc", "limited",
    "llc", "ltd", "plc", "ug",
}
LEADING_ARTICLES = {"a", "an", "the"}


def _entity_alias_tokens(label: str) -> tuple[str, ...]:
    tokens = re.findall(r"[a-z0-9]+", label.casefold())
    while tokens and tokens[0] in LEADING_ARTICLES:
        tokens.pop(0)
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return tuple(tokens)


def _entity_alias_key(label: str) -> str:
    return "".join(_entity_alias_tokens(label))


def _entity_acronym(label: str) -> str:
    tokens = _entity_alias_tokens(label)
    return "".join(token[0] for token in tokens if token) if len(tokens) > 1 else ""


def _looks_like_acronym(label: str) -> bool:
    compact = re.sub(r"[^A-Za-z0-9]", "", label)
    return 2 <= len(compact) <= 8 and compact.upper() == compact


def _compatible_types(left: str, right: str) -> bool:
    if left == "Entity" or right == "Entity":
        return True
    organization_types = {"Organization", "Company", "Customer", "Supplier"}
    return left == right or {left, right}.issubset(organization_types)


class GraphStore:
    """Neo4j-backed graph with an always-available in-memory mirror."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._nodes: dict[str, dict[str, GraphNode]] = defaultdict(dict)
        self._edges: dict[str, dict[str, GraphEdge]] = defaultdict(dict)
        self._driver = None
        self.mode = "memory"
        self.last_error: str | None = None
        if settings.neo4j_enabled:
            try:
                self._driver = AsyncGraphDatabase.driver(
                    settings.neo4j_uri,
                    auth=(settings.neo4j_username, settings.neo4j_password),
                )
                self.mode = "neo4j"
            except Exception:
                self.last_error = "Neo4j driver initialization failed"
                logger.exception("Neo4j driver initialization failed; using memory")

    async def initialize(self) -> None:
        if not self._driver:
            return
        try:
            await self._driver.verify_connectivity()
            async with self._driver.session(database=self.settings.neo4j_database) as session:
                await session.run("CREATE CONSTRAINT entity_key IF NOT EXISTS FOR (n:Entity) REQUIRE (n.workspace_id, n.id) IS UNIQUE")
        except Exception:
            self.last_error = "Neo4j connectivity or database configuration failed"
            logger.exception("Neo4j unavailable; continuing with memory graph")
            await self._driver.close()
            self._driver = None
            self.mode = "memory"

    async def close(self) -> None:
        if self._driver:
            await self._driver.close()

    async def reset(self, workspace_id: str) -> None:
        self._nodes.pop(workspace_id, None)
        self._edges.pop(workspace_id, None)
        if not self._driver:
            return
        try:
            async with self._driver.session(database=self.settings.neo4j_database) as session:
                await session.run(
                    "MATCH (n:Entity {workspace_id: $workspace_id}) DETACH DELETE n",
                    workspace_id=workspace_id,
                )
        except Exception:
            logger.exception("Neo4j workspace reset failed")

    async def upsert(self, workspace_id: str, nodes: list[GraphNode], edges: list[GraphEdge]) -> None:
        nodes, edges = self._resolve_aliases(workspace_id, nodes, edges)
        for node in nodes:
            current = self._nodes[workspace_id].get(node.id)
            if current:
                node.source_ids = sorted(set(current.source_ids + node.source_ids))
                if len(current.detail) > len(node.detail):
                    node.detail = current.detail
                if len(current.label) > len(node.label):
                    node.label = current.label
                if node.type == "Entity" and current.type != "Entity":
                    node.type = current.type
            self._nodes[workspace_id][node.id] = node
        for edge in edges:
            current = self._edges[workspace_id].get(edge.id)
            if current:
                edge.source_ids = sorted(set(current.source_ids + edge.source_ids))
                if len(current.evidence) > len(edge.evidence):
                    edge.evidence = current.evidence
            self._edges[workspace_id][edge.id] = edge
        if not self._driver:
            return
        try:
            async with self._driver.session(database=self.settings.neo4j_database) as session:
                await session.run(
                    """UNWIND $nodes AS item
                    MERGE (n:Entity {workspace_id: $workspace_id, id: item.id})
                    SET n.label=item.label, n.type=item.type, n.detail=item.detail, n.source_ids=item.source_ids""",
                    workspace_id=workspace_id,
                    nodes=[node.model_dump() for node in nodes],
                )
                await session.run(
                    """UNWIND $edges AS item
                    MATCH (a:Entity {workspace_id: $workspace_id, id: item.source})
                    MATCH (b:Entity {workspace_id: $workspace_id, id: item.target})
                    MERGE (a)-[r:RELATED {workspace_id: $workspace_id, id: item.id}]->(b)
                    SET r.type=item.type, r.evidence=item.evidence, r.source_ids=item.source_ids""",
                    workspace_id=workspace_id,
                    edges=[edge.model_dump() for edge in edges],
                )
        except Exception:
            self.last_error = "Neo4j write failed; memory mirror is active"
            logger.exception("Neo4j write failed; in-memory mirror remains available")

    def _resolve_aliases(
        self,
        workspace_id: str,
        nodes: list[GraphNode],
        edges: list[GraphEdge],
    ) -> tuple[list[GraphNode], list[GraphEdge]]:
        """Conservatively merge cross-file aliases before writing the graph."""
        known = list(self._nodes[workspace_id].values())
        key_index: dict[str, GraphNode] = {}
        acronym_index: dict[str, GraphNode | None] = {}

        def index(node: GraphNode) -> None:
            key = _entity_alias_key(node.label)
            if key:
                key_index.setdefault(key, node)
            acronym = _entity_acronym(node.label)
            if acronym:
                current = acronym_index.get(acronym)
                acronym_index[acronym] = node if current is None and acronym not in acronym_index else None

        for node in known:
            index(node)

        id_map: dict[str, str] = {}
        merged: dict[str, GraphNode] = {}
        for original in nodes:
            key = _entity_alias_key(original.label)
            match = key_index.get(key) if key else None
            compact = re.sub(r"[^A-Za-z0-9]", "", original.label).casefold()
            if match is None and _looks_like_acronym(original.label):
                match = acronym_index.get(compact)
            if match is None:
                acronym = _entity_acronym(original.label)
                candidate = key_index.get(acronym) if acronym else None
                if candidate and _looks_like_acronym(candidate.label):
                    match = candidate
            if match and not _compatible_types(match.type, original.type):
                match = None

            target_id = match.id if match else original.id
            id_map[original.id] = target_id
            node = original.model_copy(update={"id": target_id})
            current = merged.get(target_id)
            if current:
                current.source_ids = sorted(set(current.source_ids + node.source_ids))
                if len(node.detail) > len(current.detail):
                    current.detail = node.detail
                if len(node.label) > len(current.label):
                    current.label = node.label
                if current.type == "Entity" and node.type != "Entity":
                    current.type = node.type
            else:
                merged[target_id] = node
                index(node)

        remapped_edges: dict[str, GraphEdge] = {}
        for original in edges:
            source = id_map.get(original.source, original.source)
            target = id_map.get(original.target, original.target)
            if source == target:
                continue
            edge_id = original.id
            if source != original.source or target != original.target:
                edge_id = sha1(f"{source}|{original.type}|{target}".encode()).hexdigest()[:16]
            edge = original.model_copy(update={"id": edge_id, "source": source, "target": target})
            current = remapped_edges.get(edge_id)
            if current:
                current.source_ids = sorted(set(current.source_ids + edge.source_ids))
                if len(edge.evidence) > len(current.evidence):
                    current.evidence = edge.evidence
            else:
                remapped_edges[edge_id] = edge
        return list(merged.values()), list(remapped_edges.values())

    def snapshot(self, workspace_id: str) -> tuple[list[GraphNode], list[GraphEdge]]:
        return list(self._nodes[workspace_id].values()), list(self._edges[workspace_id].values())

    async def check(self) -> tuple[bool, str]:
        if not self.settings.neo4j_enabled:
            return True, "In-memory graph is active (Neo4j is not configured)"
        if not self._driver:
            return False, self.last_error or "Neo4j is configured but unavailable"
        try:
            await self._driver.verify_connectivity()
            return True, f"Connected to Neo4j database {self.settings.neo4j_database}"
        except Exception as exc:
            self.last_error = f"Neo4j check failed: {type(exc).__name__}"
            return False, self.last_error

    def search(self, workspace_id: str, query: str, limit: int = 14) -> tuple[list[GraphNode], list[GraphEdge]]:
        terms = {term for term in re.findall(r"[a-z0-9]+", query.casefold()) if len(term) > 2}
        nodes = list(self._nodes[workspace_id].values())
        scored = []
        for node in nodes:
            haystack = f"{node.label} {node.type} {node.detail}".casefold()
            score = sum(3 if term in node.label.casefold() else 1 for term in terms if term in haystack)
            scored.append((score, len(node.source_ids), node))
        selected = [item[2] for item in sorted(scored, key=lambda item: (-item[0], -item[1]))[:limit]]
        selected_ids = {node.id for node in selected}
        edges = [edge for edge in self._edges[workspace_id].values() if edge.source in selected_ids or edge.target in selected_ids]
        for edge in edges:
            if edge.source not in selected_ids and edge.source in self._nodes[workspace_id]:
                selected.append(self._nodes[workspace_id][edge.source])
                selected_ids.add(edge.source)
            if edge.target not in selected_ids and edge.target in self._nodes[workspace_id]:
                selected.append(self._nodes[workspace_id][edge.target])
                selected_ids.add(edge.target)
        return selected[: limit + 8], edges[:32]

    async def impact_paths(
        self,
        workspace_id: str,
        target_id: str,
        max_depth: int = 3,
    ) -> list[tuple[list[str], list[str]]]:
        """Return shortest undirected dependency paths without mutating the graph."""
        depth = max(1, min(max_depth, 5))
        if self._driver:
            try:
                query = f"""
                    MATCH p=(start:Entity {{workspace_id: $workspace_id, id: $target_id}})
                      -[:RELATED*1..{depth}]-(affected:Entity)
                    WHERE all(n IN nodes(p) WHERE n.workspace_id = $workspace_id)
                    RETURN [n IN nodes(p) | n.id] AS node_ids,
                           [r IN relationships(p) | r.id] AS edge_ids
                    LIMIT 120
                """
                async with self._driver.session(database=self.settings.neo4j_database) as session:
                    result = await session.run(
                        query,
                        workspace_id=workspace_id,
                        target_id=target_id,
                    )
                    records = [
                        (list(record["node_ids"]), list(record["edge_ids"]))
                        async for record in result
                    ]
                if records:
                    shortest: dict[str, tuple[list[str], list[str]]] = {}
                    for node_ids, edge_ids in records:
                        if not node_ids:
                            continue
                        affected_id = node_ids[-1]
                        if affected_id not in shortest or len(edge_ids) < len(shortest[affected_id][1]):
                            shortest[affected_id] = (node_ids, edge_ids)
                    return list(shortest.values())
            except Exception:
                logger.exception("Neo4j impact traversal failed; using memory mirror")
        return self._memory_impact_paths(workspace_id, target_id, depth)

    def _memory_impact_paths(
        self,
        workspace_id: str,
        target_id: str,
        max_depth: int,
    ) -> list[tuple[list[str], list[str]]]:
        if target_id not in self._nodes[workspace_id]:
            return []
        adjacency: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for edge in self._edges[workspace_id].values():
            adjacency[edge.source].append((edge.target, edge.id))
            adjacency[edge.target].append((edge.source, edge.id))
        queue: list[tuple[str, list[str], list[str]]] = [(target_id, [target_id], [])]
        visited = {target_id}
        paths: list[tuple[list[str], list[str]]] = []
        while queue:
            current, node_path, edge_path = queue.pop(0)
            if len(edge_path) >= max_depth:
                continue
            for neighbor, edge_id in adjacency[current]:
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                next_nodes = node_path + [neighbor]
                next_edges = edge_path + [edge_id]
                paths.append((next_nodes, next_edges))
                queue.append((neighbor, next_nodes, next_edges))
        return paths
