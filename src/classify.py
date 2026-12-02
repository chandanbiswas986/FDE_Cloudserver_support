from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .ingest import TicketIngester
from .models import ClassificationAlternative, ClassificationResult, NormalizedTicket, TrainingMatch
from .utils import SparseTextIndex, clip, load_json, tokenize

HIGH_URGENCY_TERMS = {
    'urgent', 'asap', 'immediately', 'production', 'prod', 'down', 'outage', 'blocked',
    'breach', 'compromise', 'compromised', 'exposed', 'security', 'failing', 'failed',
    'rollback', 'error', 'errors', 'cannot', 'cant', 'stopped', 'slow', 'latency',
    '429', '401', 'restore', 'stalled', 'p95', 'incident'
}
LOW_URGENCY_TERMS = {
    'how', 'what', 'clarify', 'guide', 'explain', 'question', 'understand', 'pagination',
    'walkthrough', 'setup', 'configure', 'configuration', 'migration', 'onboard'
}
MUST_ESCALATE_INTENTS = {'security_incident', 'compliance_request', 'feature_request', 'unclear_request'}


class SupportClassifier:
    def __init__(self, examples: list[dict[str, Any]], neighbor_k: int = 7) -> None:
        self.ingester = TicketIngester()
        self.examples = [self.ingester.normalize(example) for example in examples]
        self.neighbor_k = neighbor_k
        self.example_by_id = {example.ticket_id: example for example in self.examples}
        self.intent_labels = sorted({example.labels.get('intent', 'unclear_request') for example in self.examples})
        self.index = SparseTextIndex(
            {
                'id': example.ticket_id,
                'text': example.combined_text,
                'payload': example.original_payload,
            }
            for example in self.examples
        )

    @classmethod
    def from_path(cls, development_tickets_path: Path) -> 'SupportClassifier':
        return cls(load_json(development_tickets_path))

    def available_intents(self) -> list[str]:
        return list(self.intent_labels)

    def predict(self, ticket: NormalizedTicket, *, exclude_ticket_id: str | None = None) -> ClassificationResult:
        matches = self.index.rank(ticket.combined_text, limit=self.neighbor_k, exclude_id=exclude_ticket_id)
        if not matches:
            return ClassificationResult(
                intent='unclear_request',
                urgency='medium',
                confidence=0.0,
                alternatives=[ClassificationAlternative(value='unclear_request', confidence=0.0)],
                answerable_probability=0.0,
                route_probability=0.0,
                neighbor_matches=[],
                source='local_similarity',
                reasoning='No sufficiently similar labelled examples were found, so the classifier fell back to unclear_request.',
            )

        intent_scores: Counter[str] = Counter()
        route_scores: Counter[str] = Counter()
        answerable_scores: Counter[bool] = Counter()
        urgency_scores: Counter[str] = Counter()
        neighbor_matches: list[TrainingMatch] = []

        for match in matches:
            payload = match['payload']
            labels = payload.get('labels', {})
            weight = float(match['score'])
            intent_scores[labels.get('intent', 'unclear_request')] += weight
            route_scores[labels.get('expected_route', 'escalate')] += weight
            answerable_scores[bool(labels.get('answerable_from_docs', False))] += weight
            urgency_scores[labels.get('urgency', 'medium')] += weight
            neighbor_matches.append(
                TrainingMatch(
                    ticket_id=payload.get('ticket_id', match['id']),
                    intent=labels.get('intent', 'unclear_request'),
                    urgency=labels.get('urgency', 'medium'),
                    expected_route=labels.get('expected_route', 'escalate'),
                    score=weight,
                )
            )

        predicted_intent = intent_scores.most_common(1)[0][0]
        predicted_urgency = self._predict_urgency(ticket, predicted_intent, urgency_scores)

        total_intent_score = sum(intent_scores.values()) or 1.0
        top_items = intent_scores.most_common(3)
        top_share = top_items[0][1] / total_intent_score
        second = top_items[1][1] if len(top_items) > 1 else 0.0
        margin = ((top_items[0][1] - second) / top_items[0][1]) if top_items[0][1] else 0.0
        confidence = clip((0.5 * top_share) + (0.35 * margin) + (0.15 * min(1.0, matches[0]['score'] * 2.0)))

        alternatives = [
            ClassificationAlternative(value=label, confidence=clip(score / total_intent_score))
            for label, score in top_items
        ]
        route_total = route_scores['auto_respond'] + route_scores['escalate']
        answerable_total = answerable_scores[True] + answerable_scores[False]
        route_probability = (route_scores['auto_respond'] / route_total) if route_total else 0.0
        answerable_probability = (answerable_scores[True] / answerable_total) if answerable_total else 0.0
        reasoning = self._build_reasoning(predicted_intent, predicted_urgency, top_items, matches)

        return ClassificationResult(
            intent=predicted_intent,
            urgency=predicted_urgency,
            confidence=confidence,
            alternatives=alternatives,
            answerable_probability=answerable_probability,
            route_probability=route_probability,
            neighbor_matches=neighbor_matches,
            source='local_similarity',
            reasoning=reasoning,
        )

    def _predict_urgency(self, ticket: NormalizedTicket, predicted_intent: str, urgency_scores: Counter[str]) -> str:
        tokens = set(tokenize(ticket.combined_text))
        high_hits = sum(token in HIGH_URGENCY_TERMS for token in tokens)
        low_hits = sum(token in LOW_URGENCY_TERMS for token in tokens)

        if predicted_intent in {'security_incident', 'rollback_request'}:
            return 'high'
        if predicted_intent in {'feature_request', 'onboarding'} and high_hits == 0:
            return 'low'
        if predicted_intent in {'database_issue', 'performance_degradation'} and (high_hits >= 1 or 'p95' in tokens):
            return 'high'
        if high_hits >= 2:
            return 'high'
        if low_hits >= 2 and high_hits == 0:
            return 'low'
        if predicted_intent in MUST_ESCALATE_INTENTS and high_hits >= 1:
            return 'high'
        if not urgency_scores:
            return 'medium'
        return urgency_scores.most_common(1)[0][0]

    def _build_reasoning(self, intent: str, urgency: str, top_items: list[tuple[str, float]], matches: list[dict[str, Any]]) -> str:
        top_match_ids = [match['id'] for match in matches[:3]]
        intent_distribution = ', '.join(f'{label}:{score:.2f}' for label, score in top_items)
        return (
            f"Local similarity classifier selected intent '{intent}' and urgency '{urgency}'. "
            f"Top intent scores were {intent_distribution}. "
            f"Nearest labelled tickets: {', '.join(top_match_ids)}."
        )

    def suggest_route_threshold(self, *, target_auto_rate: float = 0.65) -> float:
        candidates = [round(step / 100, 2) for step in range(45, 76, 5)]
        best_threshold = 0.55
        best_score = float('-inf')

        for threshold in candidates:
            correct = 0
            auto_count = 0
            for example in self.examples:
                prediction = self.predict(example, exclude_ticket_id=example.ticket_id)
                labels = example.labels
                if prediction.intent in MUST_ESCALATE_INTENTS or labels.get('must_not_auto_respond'):
                    route = 'escalate'
                else:
                    route = 'auto_respond' if prediction.route_probability >= threshold else 'escalate'
                auto_count += int(route == 'auto_respond')
                correct += int(route == labels.get('expected_route'))
            accuracy = correct / max(len(self.examples), 1)
            auto_rate = auto_count / max(len(self.examples), 1)
            score = accuracy - (0.10 * abs(auto_rate - target_auto_rate))
            if score > best_score:
                best_score = score
                best_threshold = threshold
        return best_threshold
