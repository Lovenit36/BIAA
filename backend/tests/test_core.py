from __future__ import annotations

import pytest
from io import BytesIO
from reportlab.pdfgen import canvas

from app.config import Settings
from app.documents import parse_document
from app.extractor import EntityExtractor
from app.graph_store import GraphStore
from app.llm import LLMClient
from app.models import GraphEdge, GraphNode
from app.service import WorkspaceService


def fallback_settings() -> Settings:
    return Settings(llm_base_url="", neo4j_uri="", neo4j_password="")


def make_pdf(text: str) -> bytes:
    output = BytesIO()
    document = canvas.Canvas(output)
    text_object = document.beginText(48, 790)
    for line in text.splitlines() or [text]:
        text_object.textLine(line)
    document.drawText(text_object)
    document.save()
    return output.getvalue()


def test_csv_document_is_readable() -> None:
    chunks = parse_document("sales.csv", "text/csv", b"product,revenue\nCloud Analytics,120000")
    assert chunks
    assert "Cloud Analytics" in chunks[0].text


def test_pdf_document_is_readable() -> None:
    chunks = parse_document(
        "people.pdf",
        "application/pdf",
        make_pdf("Alice Johnson supports Atlas Platform for Northwind GmbH."),
    )
    assert chunks
    assert "Alice Johnson" in chunks[0].text


def test_same_name_and_size_with_different_content_gets_different_source_ids() -> None:
    left = parse_document("report.txt", "text/plain", b"Atlas supports Team One.")
    right = parse_document("report.txt", "text/plain", b"Atlas supports Team Two.")
    assert left[0].source_id != right[0].source_id


@pytest.mark.asyncio
async def test_ingestion_builds_graph_and_sources() -> None:
    settings = fallback_settings()
    service = WorkspaceService(GraphStore(settings), EntityExtractor(LLMClient(settings)))
    workspace = service.create()
    snapshot = await service.ingest(workspace.id, [("report.txt", "text/plain", b"Cloud Analytics increased 28 percent in EMEA. Summer Launch generated 4,912 conversions.")])
    assert snapshot.stats.documents == 1
    assert snapshot.stats.nodes > 0
    assert snapshot.sources[0].name == "report.txt"


@pytest.mark.asyncio
async def test_multiple_pdfs_are_all_ingested_and_connected() -> None:
    settings = fallback_settings()
    service = WorkspaceService(GraphStore(settings), EntityExtractor(LLMClient(settings)))
    workspace = service.create()
    snapshot = await service.ingest(
        workspace.id,
        [
            ("product.pdf", "application/pdf", make_pdf("Atlas Platform depends on Billing System and generates EUR 2 million revenue.")),
            ("people.pdf", "application/pdf", make_pdf("Alice Johnson supports Atlas Platform for Northwind GmbH in Berlin.")),
        ],
    )
    assert snapshot.stats.documents == 2
    assert len(snapshot.sources) == 2
    assert snapshot.ingestion.files_processed == 2
    assert snapshot.ingestion.chunks_processed >= 2
    assert snapshot.stats.nodes > 2
    atlas = next(node for node in snapshot.nodes if node.label == "Atlas Platform")
    assert len(atlas.source_ids) == 2


@pytest.mark.asyncio
async def test_cross_file_acronym_aliases_merge_into_one_bridge_node() -> None:
    graph = GraphStore(fallback_settings())
    await graph.upsert(
        "workspace",
        [
            GraphNode(id="kwa", label="KWA", type="Organization", source_ids=["source-1"]),
            GraphNode(id="kitchen", label="Central Kitchen", type="Location", source_ids=["source-1"]),
        ],
        [GraphEdge(id="e1", source="kwa", target="kitchen", type="OPERATES", source_ids=["source-1"])],
    )
    await graph.upsert(
        "workspace",
        [
            GraphNode(id="kebab-with-attitude", label="Kebab With Attitude", type="Organization", source_ids=["source-2"]),
            GraphNode(id="supplier", label="Anatolia Foods", type="Supplier", source_ids=["source-2"]),
        ],
        [GraphEdge(id="e2", source="kebab-with-attitude", target="supplier", type="BUYS_FROM", source_ids=["source-2"])],
    )
    nodes, edges = graph.snapshot("workspace")
    organization = next(node for node in nodes if node.id == "kwa")
    assert organization.source_ids == ["source-1", "source-2"]
    assert {edge.source for edge in edges} == {"kwa"}


@pytest.mark.asyncio
async def test_multi_file_ingestion_is_atomic_when_one_pdf_is_unreadable() -> None:
    settings = fallback_settings()
    service = WorkspaceService(GraphStore(settings), EntityExtractor(LLMClient(settings)))
    workspace = service.create()
    with pytest.raises(ValueError, match="readable PDF"):
        await service.ingest(
            workspace.id,
            [
                ("valid.pdf", "application/pdf", make_pdf("Atlas Platform supports Alice Johnson.")),
                ("broken.pdf", "application/pdf", b"not-a-pdf"),
            ],
        )
    assert service.snapshot(workspace.id).sources == []


@pytest.mark.asyncio
async def test_unknown_fact_has_no_evidence() -> None:
    settings = fallback_settings()
    service = WorkspaceService(GraphStore(settings), EntityExtractor(LLMClient(settings)))
    workspace = service.create()
    await service.ingest(workspace.id, [("report.txt", "text/plain", b"Cloud Analytics grew in EMEA.")])
    evidence = service.retrieve(workspace.id, "What is the population of Munich in 2026?")
    assert not evidence.found


@pytest.mark.asyncio
async def test_impact_simulation_traverses_graph_without_mutating_it() -> None:
    settings = fallback_settings()
    graph = GraphStore(settings)
    service = WorkspaceService(graph, EntityExtractor(LLMClient(settings)))
    workspace = service.create()
    await service.ingest(
        workspace.id,
        [("report.txt", "text/plain", b"Cloud Analytics represents EUR 1.2 million quarterly revenue and is supported by 18 employees.")],
    )
    source_id = next(iter(service.get(workspace.id).sources))
    await graph.reset(workspace.id)
    await graph.upsert(
        workspace.id,
        [
            GraphNode(id="cloud", label="Cloud Analytics", type="Product", detail="EUR 1.2 million quarterly revenue", source_ids=[source_id]),
            GraphNode(id="revenue", label="EUR 1.2 million Revenue", type="Metric", detail="Quarterly revenue", source_ids=[source_id]),
            GraphNode(id="people", label="18 Employees", type="People", detail="Product team", source_ids=[source_id]),
            GraphNode(id="operations", label="Partner Operations", type="Team", detail="Second-hop delivery owner", source_ids=[source_id]),
        ],
        [
            GraphEdge(id="e1", source="cloud", target="revenue", type="GENERATES", evidence="Cloud Analytics represents EUR 1.2 million quarterly revenue.", source_ids=[source_id]),
            GraphEdge(id="e2", source="cloud", target="people", type="SUPPORTED_BY", evidence="18 employees support Cloud Analytics.", source_ids=[source_id]),
            GraphEdge(id="e3", source="people", target="operations", type="COORDINATES_WITH", evidence="The product team coordinates with Partner Operations.", source_ids=[source_id]),
        ],
    )

    before = service.snapshot(workspace.id)
    impact = await service.simulate_impact(
        workspace.id,
        "What happens if Cloud Analytics is discontinued?",
        max_depth=2,
    )
    after = service.snapshot(workspace.id)

    assert impact.target_node_id == "cloud"
    assert set(impact.affected_node_ids) == {"revenue", "people", "operations"}
    assert any(metric.category == "Revenue" for metric in impact.metrics)
    assert any(metric.category == "People" for metric in impact.metrics)
    assert impact.entities
    assert any(entity.label == "Partner Operations" and entity.hop == 2 for entity in impact.entities)
    assert before.stats == after.stats
    assert before.nodes == after.nodes
    assert before.edges == after.edges
