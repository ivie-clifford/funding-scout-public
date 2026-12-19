"""Deterministic cleanup for untrusted extracted web evidence."""
from __future__ import annotations

import re


_TAIL_HEADINGS = re.compile(
    r"^#{1,6}\s*(?:top stories|related(?: posts)?|post navigation|latest news|author)\s*$",
    re.I,
)
_IMAGE_ONLY = re.compile(r"^\s*!\[[^\]]*\]\([^\n]*\)\s*$")


def clean_evidence_text(raw: str) -> str:
    """Remove obvious extraction chrome while preserving visible body wording."""
    text = str(raw).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    first_h1 = next((index for index, line in enumerate(lines) if re.match(r"^#\s+\S", line)), None)
    if first_h1 is not None:
        lines = lines[first_h1:]

    kept: list[str] = []
    visible_chars = 0
    for line in lines:
        if kept and _TAIL_HEADINGS.match(line.strip()):
            break
        if "data:image/" in line or _IMAGE_ONLY.match(line):
            continue
        line = re.sub(r"!\[([^\]]*)\]\([^\n]*?\)", r"\1", line)
        kept.append(line.rstrip())
        visible_chars += len(line.strip())

    result = "\n".join(kept).strip()
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result
