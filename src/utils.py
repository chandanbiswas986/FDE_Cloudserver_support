from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'been', 'being', 'but', 'by', 'can',
    'could', 'did', 'do', 'does', 'for', 'from', 'had', 'has', 'have', 'how', 'i',
    'if', 'in', 'into', 'is', 'it', 'its', 'just', 'me', 'more', 'my', 'no', 'not',
    'of', 'on', 'or', 'our', 'please', 'same', 'should', 'so', 'than', 'that', 'the',
    'their', 'them', 'there', 'they', 'this', 'to', 'us', 'very', 'was', 'we', 'were',
    'what', 'when', 'where', 'which', 'while', 'who', 'why', 'will', 'with', 'would',
    'you', 'your'
}
TOKEN_RE = re.compile(r"[a-z0-9_']+")
SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])\s+')


def load_json(path: Path | str) -> Any:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def dump_json(path: Path | str, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')


def ensure_directory(path: Path | str) -> Path:
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    return target


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def normalize_whitespace(text: Any) -> str:
    text = '' if text is None else str(text)
    text = text.replace('\u00a0', ' ')
    text = text.replace('\r', '\n')
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    return text.strip()


def normalize_token(token: str) -> str:
    token = token.lower().strip("'_")
    if len(token) <= 2:
        return token
    if token.endswith('ies') and len(token) > 4:
        token = token[:-3] + 'y'
    elif token.endswith('ing') and len(token) > 5:
        token = token[:-3]
    elif token.endswith('ed') and len(token) > 4:
        token = token[:-2]
    elif token.endswith('s') and len(token) > 4:
        token = token[:-1]
    return token


def tokenize(text: Any) -> list[str]:
    raw = normalize_whitespace(text).lower()
    words = [normalize_token(match.group(0)) for match in TOKEN_RE.finditer(raw)]
    return [word for word in words if word and word not in STOPWORDS and len(word) > 1]


def humanize_label(label: str) -> str:
    return label.replace('_', ' ').strip()


def slugify(text: str) -> str:
    text = re.sub(r'[^a-zA-Z0-9]+', '-', text).strip('-').lower()
    return text or 'section'


def strip_markdown(text: str) -> str:
    text = normalize_whitespace(text)
    text = re.sub(r'^#+\s*', '', text)
    text = re.sub(r'^[-*]\s*', '', text)
    text = re.sub(r'^\d+\.\s*', '', text)
    text = text.replace('**', '').replace('`', '')
    return normalize_whitespace(text)


def sentence_split(text: str) -> list[str]:
    cleaned = strip_markdown(text)
    if not cleaned:
        return []
    pieces = [piece.strip() for piece in SENTENCE_SPLIT_RE.split(cleaned) if piece.strip()]
    return pieces or [cleaned]


def to_instruction(text: str, max_len: int = 220) -> str:
    candidates = sentence_split(text)
    chosen = candidates[0] if candidates else strip_markdown(text)
    chosen = chosen.rstrip(' .') + '.'
    if len(chosen) <= max_len:
        return chosen
    return chosen[: max_len - 3].rstrip() + '...'


def clip(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, value))


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * pct) - 1))
    return ordered[index]


@dataclass
class IndexRow:
    row_id: str
    text: str
    payload: Any
    vector: dict[str, float]


class SparseTextIndex:
    def __init__(self, items: Iterable[dict[str, Any]]) -> None:
        prepared = list(items)
        self._rows: list[IndexRow] = []
        self._idf: dict[str, float] = {}
        if not prepared:
            return

        documents = []
        doc_freq: dict[str, int] = {}
        for item in prepared:
            tokens = tokenize(item['text'])
            documents.append((item['id'], item['text'], item.get('payload'), tokens))
            for token in set(tokens):
                doc_freq[token] = doc_freq.get(token, 0) + 1

        total_docs = len(documents)
        self._idf = {token: math.log((1 + total_docs) / (1 + freq)) + 1 for token, freq in doc_freq.items()}
        for row_id, text, payload, tokens in documents:
            vector = self._vectorize_tokens(tokens)
            self._rows.append(IndexRow(row_id=row_id, text=text, payload=payload, vector=vector))

    def _vectorize_tokens(self, tokens: list[str]) -> dict[str, float]:
        if not tokens:
            return {}
        counts: dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1
        vector = {
            token: (count / len(tokens)) * self._idf.get(token, 1.0)
            for token, count in counts.items()
        }
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        return {token: value / norm for token, value in vector.items()}

    @staticmethod
    def cosine_similarity(left: dict[str, float], right: dict[str, float]) -> float:
        if len(left) > len(right):
            left, right = right, left
        return sum(value * right.get(token, 0.0) for token, value in left.items())

    def rank(self, query: str, *, limit: int = 5, exclude_id: str | None = None) -> list[dict[str, Any]]:
        query_vector = self._vectorize_tokens(tokenize(query))
        if not query_vector:
            return []
        matches: list[dict[str, Any]] = []
        for row in self._rows:
            if exclude_id and row.row_id == exclude_id:
                continue
            score = self.cosine_similarity(query_vector, row.vector)
            if score <= 0:
                continue
            matches.append({
                'id': row.row_id,
                'score': score,
                'text': row.text,
                'payload': row.payload,
            })
        matches.sort(key=lambda item: item['score'], reverse=True)
        return matches[:limit]
