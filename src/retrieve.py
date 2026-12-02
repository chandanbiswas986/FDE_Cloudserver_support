from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .models import NormalizedTicket, RetrievedPassage
from .utils import SparseTextIndex, humanize_label, load_json, normalize_whitespace, slugify, strip_markdown


class DocumentationRetriever:
    def __init__(self, documents: list[dict[str, Any]], *, top_k: int = 4, min_score: float = 0.08) -> None:
        self.documents = documents
        self.top_k = top_k
        self.min_score = min_score
        self.passages = self._build_passages(documents)
        self.index = SparseTextIndex(
            {
                'id': passage['passage_id'],
                'text': f"{passage['title']} {passage['section']} {passage['text']}",
                'payload': passage,
            }
            for passage in self.passages
        )

    @classmethod
    def from_path(cls, documentation_path: Path, *, top_k: int = 4, min_score: float = 0.08) -> 'DocumentationRetriever':
        return cls(load_json(documentation_path), top_k=top_k, min_score=min_score)

    def _build_passages(self, documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        passages: list[dict[str, Any]] = []
        for document in documents:
            current_section = 'overview'
            counter = 0
            buffer: list[str] = []

            def flush_buffer() -> None:
                nonlocal counter, buffer
                if not buffer:
                    return
                text = normalize_whitespace(' '.join(buffer))
                if text:
                    counter += 1
                    passages.append({
                        'passage_id': f"{document['doc_id']}:p{counter:02d}",
                        'doc_id': document['doc_id'],
                        'title': document['title'],
                        'section': current_section,
                        'text': strip_markdown(text),
                    })
                buffer = []

            for raw_line in document['content'].splitlines():
                line = raw_line.strip()
                if not line:
                    flush_buffer()
                    continue
                if line.startswith('# '):
                    continue
                if line.startswith('## '):
                    flush_buffer()
                    current_section = slugify(line[3:])
                    continue
                if re.match(r'^\d+\.\s+', line):
                    flush_buffer()
                    counter += 1
                    passages.append({
                        'passage_id': f"{document['doc_id']}:p{counter:02d}",
                        'doc_id': document['doc_id'],
                        'title': document['title'],
                        'section': current_section,
                        'text': strip_markdown(line),
                    })
                    continue
                if line.startswith('- '):
                    flush_buffer()
                    counter += 1
                    passages.append({
                        'passage_id': f"{document['doc_id']}:p{counter:02d}",
                        'doc_id': document['doc_id'],
                        'title': document['title'],
                        'section': current_section,
                        'text': strip_markdown(line),
                    })
                    continue
                buffer.append(line)
            flush_buffer()
        return passages

    def search(self, ticket: NormalizedTicket, predicted_intent: str | None = None) -> list[RetrievedPassage]:
        query = ' '.join(part for part in [ticket.subject, ticket.body, humanize_label(predicted_intent or '')] if part)
        matches = self.index.rank(query, limit=max(self.top_k * 3, self.top_k))
        results: list[RetrievedPassage] = []
        seen: set[str] = set()
        for match in matches:
            if match['score'] < self.min_score:
                continue
            payload = match['payload']
            if payload['passage_id'] in seen:
                continue
            seen.add(payload['passage_id'])
            results.append(
                RetrievedPassage(
                    passage_id=payload['passage_id'],
                    doc_id=payload['doc_id'],
                    title=payload['title'],
                    section=payload['section'],
                    score=float(match['score']),
                    text=payload['text'],
                )
            )
            if len(results) >= self.top_k:
                break
        return results
