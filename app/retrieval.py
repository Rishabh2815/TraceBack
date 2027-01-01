import math
import re
from collections import Counter
from pathlib import Path
from .config import RUNBOOK_DIR

STOP = {"the", "and", "for", "with", "from", "that", "this", "are", "was", "were", "into", "then", "when", "your", "have", "has"}
TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    """Return normalized terms, retaining repetitions for term-frequency weights."""
    return [word for word in TOKEN_RE.findall(text.lower()) if len(word) > 2 and word not in STOP]


def retrieve(query: str, limit: int = 3) -> list[dict]:
    if limit <= 0:
        return []

    documents = []
    for path in sorted(RUNBOOK_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        chunks = [part.strip() for part in re.split(r"\n(?=## )", text) if part.strip()]
        for index, chunk in enumerate(chunks):
            title = chunk.splitlines()[0].lstrip("# ")
            terms = tokens(chunk)
            if terms:
                documents.append({
                    "id": f"{path.stem}-{index}",
                    "title": title,
                    "text": chunk,
                    "source": path.name,
                    "terms": terms,
                    "title_terms": set(tokens(title)) if chunk.startswith("## ") else set(),
                })

    if not documents:
        return []

    # Smoothed inverse-document-frequency over the current runbook corpus.
    document_frequency = Counter(term for doc in documents for term in set(doc["terms"]))
    for doc in documents:
        frequencies = Counter(doc.pop("terms"))
        weighted = {
            term: (1 + math.log(count)) * (math.log((1 + len(documents)) / (1 + document_frequency[term])) + 1)
            for term, count in frequencies.items()
        }
        norm = math.sqrt(sum(value * value for value in weighted.values())) or 1.0
        doc["vector"] = {term: value / norm for term, value in weighted.items()}

    query_frequency = Counter(tokens(query))
    query_terms = set(query_frequency)
    query_weights = {
        term: (1 + math.log(count)) * (math.log((1 + len(documents)) / (1 + document_frequency[term])) + 1)
        for term, count in query_frequency.items() if term in document_frequency
    }
    if not query_weights:
        return []
    query_norm = math.sqrt(sum(value * value for value in query_weights.values())) or 1.0
    query_vector = {term: value / query_norm for term, value in query_weights.items()}

    ranked = []
    for doc in documents:
        score = sum(weight * doc["vector"].get(term, 0.0) for term, weight in query_vector.items())
        title_overlap = query_terms & doc["title_terms"]
        rank_score = score + 0.2 * len(title_overlap)
        doc.pop("vector")
        doc.pop("title_terms")
        doc["score"] = score
        doc["rank_score"] = rank_score
        ranked.append(doc)

    ranked.sort(key=lambda item: (-item["rank_score"], item["source"], item["id"]))
    for doc in ranked:
        doc.pop("rank_score")
    return ranked[:limit]
