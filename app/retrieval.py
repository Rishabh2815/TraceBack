import re
from pathlib import Path
from .config import RUNBOOK_DIR

STOP = {"the", "and", "for", "with", "from", "that", "this", "are", "was", "were", "into", "then", "when", "your", "have", "has"}


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in STOP}


def retrieve(query: str, limit: int = 3) -> list[dict]:
    docs = []
    for path in RUNBOOK_DIR.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        chunks = [part.strip() for part in re.split(r"\n(?=## )", text) if part.strip()]
        for i, chunk in enumerate(chunks):
            overlap = tokens(query) & tokens(chunk)
            score = len(overlap) / max(len(tokens(query)) ** 0.5, 1)
            if score:
                docs.append({"id": f"{path.stem}-{i}", "title": chunk.splitlines()[0].lstrip("# "),
                             "text": chunk, "score": score, "source": path.name})
    return sorted(docs, key=lambda x: x["score"], reverse=True)[:limit]
