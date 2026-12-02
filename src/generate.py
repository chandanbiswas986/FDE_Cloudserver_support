from __future__ import annotations

from collections import OrderedDict, defaultdict

from .config import Settings
from .models import ClassificationResult, GeneratedResponse, NormalizedTicket, RetrievedPassage, RouteDecision
from .utils import humanize_label, to_instruction

ANSWER_PROMPT_VERSION = 'PROMPT-BUILD-001-v2'
ESCALATION_PROMPT_VERSION = 'PROMPT-BUILD-002-v2'


class TemplateResponseGenerator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
        route: RouteDecision,
    ) -> GeneratedResponse:
        if self.settings.force_provider_error:
            raise TimeoutError('Simulated provider timeout requested by configuration.')
        if route.action == 'auto_respond':
            return self._generate_auto_response(ticket, classification, passages, route)
        return self._generate_escalation_response(ticket, classification, passages, route)

    def blocked_message(self) -> str:
        return (
            'Thanks for the detail. I could not release an automated response safely, so this ticket has been '
            'blocked for manual review and escalated to a human specialist.'
        )

    def _generate_auto_response(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
        route: RouteDecision,
    ) -> GeneratedResponse:
        selected = self._select_passages(passages, limit=3)
        lines = [
            'Thanks for contacting CloudServe.',
            'The documentation suggests these next checks:',
        ]
        citations: list[str] = []
        cited_doc_ids: list[str] = []
        for index, passage in enumerate(selected, start=1):
            citation = f'[{passage.passage_id}]'
            citations.append(citation)
            if passage.doc_id not in cited_doc_ids:
                cited_doc_ids.append(passage.doc_id)
            lines.append(f'{index}. {to_instruction(passage.text)} {citation}')
        lines.append(
            'If these checks do not resolve the issue, reply with what changed at each step and a human specialist will continue from there.'
        )
        handoff = self._build_handoff_summary(ticket, classification, passages, route, include_resolution=True)
        return GeneratedResponse(
            customer_message='\n'.join(lines),
            handoff_summary=handoff,
            citations=citations,
            cited_doc_ids=cited_doc_ids,
            prompt_version=ANSWER_PROMPT_VERSION,
            notes=['deterministic_extractive_generation', 'grounded_stepwise_response'],
        )

    def _generate_escalation_response(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
        route: RouteDecision,
    ) -> GeneratedResponse:
        lines = [
            'Thanks for the detail.',
            'I am escalating this to a human specialist because I could not support a safe automated resolution with enough confidence.',
            'I have attached the likely intent, the reason for escalation, and the most relevant documentation context to speed up follow-up.',
        ]
        handoff = self._build_handoff_summary(ticket, classification, passages, route, include_resolution=False)
        cited_doc_ids = list(OrderedDict((passage.doc_id, None) for passage in passages).keys())
        citations = [f'[{passage.passage_id}]' for passage in passages[:2]]
        return GeneratedResponse(
            customer_message='\n'.join(lines),
            handoff_summary=handoff,
            citations=citations,
            cited_doc_ids=cited_doc_ids,
            prompt_version=ESCALATION_PROMPT_VERSION,
            notes=['escalation_package_created'],
        )

    def _select_passages(self, passages: list[RetrievedPassage], limit: int = 3) -> list[RetrievedPassage]:
        if not passages:
            return []
        section_priority = {
            'resolution': 0,
            'notes': 1,
            'common-causes': 2,
            'symptoms': 3,
            'overview': 4,
        }
        by_doc: dict[str, list[RetrievedPassage]] = defaultdict(list)
        doc_scores: dict[str, float] = defaultdict(float)
        for passage in passages:
            by_doc[passage.doc_id].append(passage)
            doc_scores[passage.doc_id] += passage.score

        preferred_doc_id = max(doc_scores.items(), key=lambda item: item[1])[0]
        primary = sorted(
            by_doc[preferred_doc_id],
            key=lambda passage: (section_priority.get(passage.section, 5), -passage.score, passage.passage_id),
        )
        fallback = sorted(
            [passage for passage in passages if passage.doc_id != preferred_doc_id],
            key=lambda passage: (section_priority.get(passage.section, 5), -passage.score, passage.passage_id),
        )

        selected: list[RetrievedPassage] = []
        seen: set[str] = set()
        for pool in (primary, fallback):
            for passage in pool:
                if passage.passage_id in seen:
                    continue
                selected.append(passage)
                seen.add(passage.passage_id)
                if len(selected) >= limit:
                    return selected
        return selected

    def _build_handoff_summary(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
        route: RouteDecision,
        *,
        include_resolution: bool,
    ) -> str:
        lines = [
            f'Ticket: {ticket.ticket_id}',
            f'Channel: {ticket.channel}',
            f'Predicted intent: {classification.intent}',
            f'Predicted urgency: {classification.urgency}',
            f'Classification confidence: {classification.confidence:.2f}',
            f'Classification source: {classification.source}',
            f'Routing decision: {route.action}',
            f'Routing source: {route.routing_source}',
            f'Routing reason: {route.reason}',
            f'Customer summary: {ticket.summary_text}',
        ]
        if include_resolution and passages:
            lines.append('Suggested grounded passages:')
            for passage in self._select_passages(passages, limit=3):
                lines.append(f'- {passage.passage_id} | {passage.title} | {to_instruction(passage.text)}')
        elif passages:
            lines.append('Relevant references for human follow-up:')
            for passage in passages[:3]:
                lines.append(f'- {passage.passage_id} | {passage.title} | {to_instruction(passage.text)}')
        else:
            lines.append('Relevant references: none retrieved above threshold')
        return '\n'.join(lines)
