from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from hashlib import sha1, sha256

from pypdf import PdfReader


SUPPORTED_EXTENSIONS = {".pdf", ".csv", ".json", ".txt", ".md"}


@dataclass(frozen=True)
class ParsedChunk:
    id: str
    source_id: str
    name: str
    mime_type: str
    page: int | None
    text: str


def _stable_id(*parts: str) -> str:
    return sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def _chunks(source_id: str, name: str, mime_type: str, text: str, page: int | None) -> list[ParsedChunk]:
    cleaned = re.sub(r"\r\n?", "\n", text).strip()
    if not cleaned:
        return []
    size, overlap = 2400, 280
    output: list[ParsedChunk] = []
    start, index = 0, 0
    while start < len(cleaned):
        end = min(start + size, len(cleaned))
        if end < len(cleaned):
            boundary = max(cleaned.rfind("\n", start, end), cleaned.rfind(". ", start, end))
            if boundary > start + 600:
                end = boundary + 1
        value = cleaned[start:end].strip()
        if value:
            output.append(ParsedChunk(_stable_id(source_id, str(page), str(index)), source_id, name, mime_type, page, value))
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
        index += 1
    return output


def parse_document(name: str, mime_type: str, payload: bytes) -> list[ParsedChunk]:
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix or 'unknown'}")
    if not payload:
        raise ValueError(f"{name} is empty")
    source_id = sha256(payload).hexdigest()[:16]
    if suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(payload), strict=False)
            if reader.is_encrypted:
                try:
                    unlocked = reader.decrypt("")
                except Exception as exc:
                    raise ValueError(f"{name} is password-protected and cannot be read") from exc
                if not unlocked:
                    raise ValueError(f"{name} is password-protected and cannot be read")
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"{name} is not a readable PDF: {exc}") from exc
        parsed: list[ParsedChunk] = []
        try:
            for number, page in enumerate(reader.pages, start=1):
                parsed.extend(_chunks(source_id, name, mime_type or "application/pdf", page.extract_text() or "", number))
        except Exception as exc:
            raise ValueError(f"Text extraction failed for {name}: {exc}") from exc
        if not parsed:
            raise ValueError(
                f"No readable text found in {name}. It may be scanned or image-only; run OCR and upload the searchable PDF."
            )
        return parsed
    text = payload.decode("utf-8-sig", errors="replace")
    text = text.replace("\x00", "")
    if suffix == ".json":
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON: {exc.msg}") from exc
    elif suffix == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        text = "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)
    return _chunks(source_id, name, mime_type or "text/plain", text, None)
