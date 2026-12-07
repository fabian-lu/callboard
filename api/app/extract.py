"""Turn an uploaded paper (PDF, Word, plain text, Markdown, LaTeX) into text the assistant can read."""
from __future__ import annotations

import base64
import binascii
import io
import re

from fastapi import HTTPException

MAX_BYTES = 25 * 1024 * 1024
MAX_CHARS = 60_000          # ~15k tokens: title, abstract, introduction, methods and usually the conclusion
TEXT_EXT = (".txt", ".md", ".markdown", ".tex", ".rst")


def _clean(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"-\n(?=[a-z])", "", text)          # join words hyphenated across lines
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_bytes(filename: str, raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 25 MB.")
    name = (filename or "").lower()
    pages = None
    try:
        if name.endswith(".pdf") or raw[:5] == b"%PDF-":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            pages = len(reader.pages)
            chunks: list[str] = []
            total = 0
            # Stop decoding pages once MAX_CHARS is reached so figure-heavy PDFs extract in <1s
            for p in reader.pages[:60]:
                chunk = p.extract_text() or ""
                if chunk:
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= MAX_CHARS + 4000:
                        break
            text = "\n\n".join(chunks)
        elif name.endswith(".docx"):
            import docx
            d = docx.Document(io.BytesIO(raw))
            text = "\n".join(p.text for p in d.paragraphs)
        elif name.endswith(TEXT_EXT) or not name.rsplit(".", 1)[-1:] or "." not in name:
            text = raw.decode("utf-8", errors="replace")
        else:
            raise HTTPException(415, "Please upload a PDF, Word (.docx), text, Markdown or LaTeX file.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "No text could be extracted from this file.")
    text = _clean(text)
    if len(text) < 40:
        raise HTTPException(422, "No text could be extracted. Is it a scanned PDF? Try pasting the abstract instead.")
    truncated = len(text) > MAX_CHARS
    return {"text": text[:MAX_CHARS], "chars": len(text), "truncated": truncated, "pages": pages}


def extract(filename: str, data_b64: str) -> dict:
    try:
        raw = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "The file could not be read.")
    return extract_bytes(filename, raw)
