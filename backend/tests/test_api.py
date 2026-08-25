from __future__ import annotations

from io import BytesIO

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.main import app


def make_pdf(text: str) -> bytes:
    output = BytesIO()
    document = canvas.Canvas(output)
    text_object = document.beginText(48, 790)
    for line in text.splitlines() or [text]:
        text_object.textLine(line)
    document.drawText(text_object)
    document.save()
    return output.getvalue()


def test_single_pdf_upload_and_blast_radius_api() -> None:
    with TestClient(app) as client:
        workspace_id = client.post("/api/workspaces").json()["workspace_id"]
        upload = client.post(
            f"/api/workspaces/{workspace_id}/documents",
            files=[
                (
                    "files",
                    (
                        "company.pdf",
                        make_pdf(
                            "Atlas Platform depends on Billing System and generates EUR 2 million revenue.\n"
                            "Alice Johnson supports Atlas Platform for Northwind GmbH in Berlin."
                        ),
                        "application/pdf",
                    ),
                )
            ],
        )
        assert upload.status_code == 200, upload.text
        snapshot = upload.json()
        assert snapshot["ingestion"]["files_processed"] == 1
        assert snapshot["stats"]["nodes"] > 2

        result = client.post(
            f"/api/workspaces/{workspace_id}/chat",
            json={"question": "What happens if Atlas Platform shuts down?", "use_graph": True, "use_web": False},
        )
        assert result.status_code == 200, result.text
        body = result.json()
        assert "Atlas Platform" in body["answer"]
        assert "## Executive summary" in body["answer"]
        assert body["impact"] is not None
        assert body["impact"]["entities"]
        assert body["impact"]["affected_node_ids"]


def test_multiple_pdf_upload_and_stream_route() -> None:
    with TestClient(app) as client:
        workspace_id = client.post("/api/workspaces").json()["workspace_id"]
        upload = client.post(
            f"/api/workspaces/{workspace_id}/documents",
            files=[
                ("files", ("product.pdf", make_pdf("Atlas Platform depends on Billing System."), "application/pdf")),
                ("files", ("people.pdf", make_pdf("Alice Johnson supports Atlas Platform for Northwind GmbH."), "application/pdf")),
            ],
        )
        assert upload.status_code == 200, upload.text
        assert upload.json()["stats"]["documents"] == 2

        stream = client.post(
            f"/api/workspaces/{workspace_id}/chat/stream",
            json={"question": "What is the blast radius if Atlas Platform is removed?", "use_graph": True, "use_web": False},
        )
        assert stream.status_code == 200, stream.text
        assert '"type": "result"' in stream.text
        assert '"entities"' in stream.text
