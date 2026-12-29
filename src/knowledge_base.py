"""Local product document loading and lightweight TF-IDF matching."""
from __future__ import annotations

import re
from pathlib import Path
from collections import Counter
from math import log, sqrt
from uuid import uuid4

from src.models import ProductKnowledge

ROOT = Path(__file__).resolve().parent.parent / "knowledge_base"


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{2,}", text.lower())


def parse_document(text: str, name_hint: str = "Offer") -> ProductKnowledge:
    fields: dict[str, str] = {}
    body: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\s*(?:[-*]\s*)?(Name|Type|Audience|CTA|Link|Pain points|Benefits):\s*(.*)$", line, re.I)
        if match:
            fields[match.group(1).lower()] = match.group(2).strip()
        else:
            body.append(line.strip())
    typ = fields.get("type", "Free Lead Magnet")
    typ = "Paid Product/Service" if "paid" in typ.lower() or "service" in typ.lower() else "Free Lead Magnet"
    split = lambda value: [x.strip() for x in re.split(r"[,;|]", value) if x.strip()]
    return ProductKnowledge(id="prod_" + uuid4().hex[:10], name=fields.get("name", name_hint), type=typ,
                            description=" ".join(x for x in body if x), pain_points=split(fields.get("pain points", "")),
                            target_audience=fields.get("audience", ""), benefits=split(fields.get("benefits", "")),
                            cta_link=fields.get("cta", fields.get("link", "")))


def load_documents(directory: Path = ROOT) -> list[ProductKnowledge]:
    result = []
    if directory.exists():
        for path in sorted(directory.glob("*")):
            if path.suffix.lower() in {".md", ".txt"}:
                try:
                    result.append(parse_document(path.read_text(encoding="utf-8"), path.stem.replace("_", " ").title()))
                except (OSError, ValueError):
                    continue
    return result


def _tfidf(text: str, docs: list[str]) -> dict[str, float]:
    words = _terms(text)
    counts = Counter(words)
    n = max(1, len(docs))
    return {w: (1 + log(c)) * log(1 + n / (1 + sum(w in set(_terms(d)) for d in docs))) for w, c in counts.items()}


def similarity(query: str, document: str, corpus: list[str]) -> float:
    a, b = _tfidf(query, corpus), _tfidf(document, corpus)
    denom = sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return sum(a.get(k, 0) * b.get(k, 0) for k in a) / denom if denom else 0.0


def match_products(snippet: str, products: list[ProductKnowledge]) -> tuple[ProductKnowledge | None, ProductKnowledge | None]:
    corpus = [" ".join([p.name, p.description, *p.pain_points, *p.benefits, p.target_audience]) for p in products]
    ranked = sorted(((similarity(snippet, doc, corpus), product) for doc, product in zip(corpus, products)), key=lambda x: x[0], reverse=True)
    pick = lambda typ: next((p for score, p in ranked if p.type == typ and score > 0), None)
    return pick("Free Lead Magnet"), pick("Paid Product/Service")
