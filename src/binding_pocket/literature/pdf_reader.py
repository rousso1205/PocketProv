from __future__ import annotations

import fitz


def extract_text_from_upload(upload) -> str:
    name = upload.name.lower()
    content = upload.getvalue()

    if name.endswith(".txt"):
        return content.decode("utf-8", errors="replace")

    if name.endswith(".pdf"):
        text_parts: list[str] = []
        with fitz.open(stream=content, filetype="pdf") as document:
            for page in document:
                text_parts.append(page.get_text())
        return "\n".join(text_parts)

    raise ValueError(f"Unsupported paper format: {upload.name}")
