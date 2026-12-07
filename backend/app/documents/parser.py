"""Text extraction from uploaded requirement documents."""
from __future__ import annotations

import html
import io
import re
from pathlib import Path

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown", ".rst", ".csv", ".json", ".html", ".htm", ".yaml", ".yml", ".xml"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class DocumentError(Exception):
    pass


def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise DocumentError(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError("File exceeds the 25 MB upload limit")
    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [p.extract_text() or "" for p in reader.pages]
        except Exception as exc:  # noqa: BLE001 - pypdf raises many types
            raise DocumentError(f"Could not read PDF: {exc}") from exc
        text = "\n\n".join(pages).strip()
        if not text:
            raise DocumentError("The PDF contains no extractable text (scanned images need OCR, which is not supported)")
        return text
    if ext == ".docx":
        import docx

        try:
            d = docx.Document(io.BytesIO(data))
        except Exception as exc:  # noqa: BLE001
            raise DocumentError(f"Could not read DOCX: {exc}") from exc
        parts = []
        for p in d.paragraphs:
            if not p.text.strip():
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith("heading"):
                level = re.sub(r"\D", "", style) or "1"
                parts.append("#" * int(level) + " " + p.text)
            elif "list" in style:
                parts.append("- " + p.text)
            else:
                parts.append(p.text)
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts).strip()
    text = data.decode("utf-8", errors="replace")
    if ext in (".html", ".htm", ".xml"):
        text = re.sub(r"(?is)<(script|style).*?</\1>", "", text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = html.unescape(re.sub(r"[ \t]+", " ", text))
    return text.strip()
