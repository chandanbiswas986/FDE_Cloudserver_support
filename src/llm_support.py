from __future__ import annotations

import json
from typing import Iterable

from .llm_provider import LLMProvider, LLMProviderError
from .models import ClassificationAlternative, ClassificationResult, GeneratedResponse, NormalizedTicket, RetrievedPassage, RouteDecision
from .utils import clip, to_instruction


class LLMWorkflowEngine:
    def __init__(self, provider: LLMProvider | None) -> None:
        self.provider = provider

    @property
    def enabled(self) -> bool:
        return self.provider is not None

    def classify_ticket(
        self,
        ticket: NormalizedTicket,
        baseline: ClassificationResult,
        *,
        available_intents: Iterable[str],
    ) -> ClassificationResult:
        if not self.provider:
            return baseline

        system_prompt = (
            'You are classifying CloudServe support tickets. '
            'Return JSON only. Choose exactly one intent from the allowed list. '
            'Be conservative on confidence. High-risk tickets such as security, compliance, unclear requests, and feature requests '
            'should remain easy to escalate. '
            'JSON schema: '
            '{"intent": string, "urgency": "high|medium|low", "confidence": 0-1, '
            '"answerable_probability": 0-1, "route_probability": 0-1, "reasoning": string}.'
        )
        user_prompt = (
            f'Allowed intents: {json.dumps(sorted(set(available_intents)))}\n'
            f'Channel: {ticket.channel}\n'
            f'Subject: {ticket.subject}\n'
            f'Body: {ticket.body}\n'
            f'Customer tier: {ticket.customer_tier}\n'
            f'Language fluency: {ticket.language_fluency}\n\n'
            'Baseline classifier suggestion:\n'
            f'- intent: {baseline.intent}\n'
            f'- urgency: {baseline.urgency}\n'
            f'- confidence: {baseline.confidence:.2f}\n'
            f'- answerable_probability: {baseline.answerable_probability:.2f}\n'
            f'- route_probability: {baseline.route_probability:.2f}\n\n'
            'Return JSON only.'
        )

        try:
            payload = self.provider.generate_json(system_prompt, user_prompt)
        except LLMProviderError:
            return baseline

        intent = str(payload.get('intent') or baseline.intent).strip()
        urgency = str(payload.get('urgency') or baseline.urgency).strip().lower()
        if urgency not in {'high', 'medium', 'low'}:
            urgency = baseline.urgency

        confidence = clip(float(payload.get('confidence', baseline.confidence)))
        answerable_probability = clip(float(payload.get('answerable_probability', baseline.answerable_probability)))
        route_probability = clip(float(payload.get('route_probability', baseline.route_probability)))

        reasoning = str(payload.get('reasoning') or '').strip()
        alternatives = list(baseline.alternatives)
        if reasoning:
            alternatives = [
                ClassificationAlternative(value=f'llm_reasoning:{reasoning[:180]}', confidence=confidence),
                *alternatives[:2],
            ]
        return ClassificationResult(
            intent=intent,
            urgency=urgency,
            confidence=confidence,
            alternatives=alternatives[:3],
            answerable_probability=answerable_probability,
            route_probability=route_probability,
            neighbor_matches=baseline.neighbor_matches,
            source='llm_refinement',
            reasoning=reasoning or baseline.reasoning,
        )

    def generate_response(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
        route: RouteDecision,
    ) -> GeneratedResponse | None:
        if not self.provider:
            return None

        retrieved_context = '\n'.join(
            f'- {passage.passage_id} | {passage.doc_id} | {passage.title} | {passage.section} | {passage.text}'
            for passage in passages
        ) or 'No passages retrieved.'
        mode = 'auto-response' if route.action == 'auto_respond' else 'escalation'
        system_prompt = (
            'You are a careful CloudServe support assistant. '
            'Return JSON only. Never invent facts outside the supplied documentation passages. '
            'If you are writing an auto-response, every factual step must cite exact retrieved passage ids in square brackets like [DOC-API-001:p03]. '
            'Only include grounded claims that can be supported by the retrieved text. '
            'Do not promise refunds, delivery dates, internal fixes, or unsupported commitments. '
            'JSON schema: '
            '{"customer_message": string, "handoff_summary": string, "citations": [string], '
            '"cited_doc_ids": [string], "notes": [string]}. '
            'Keep the customer message concise and stepwise. '
        )
        user_prompt = (
            f'Mode: {mode}\n'
            f'Channel: {ticket.channel}\n'
            f'Subject: {ticket.subject}\n'
            f'Body: {ticket.body}\n'
            f'Predicted intent: {classification.intent}\n'
            f'Predicted urgency: {classification.urgency}\n'
            f'Classification confidence: {classification.confidence:.2f}\n'
            f'Routing decision: {route.action}\n'
            f'Routing reason: {route.reason}\n\n'
            'Retrieved passages:\n'
            f'{retrieved_context}\n\n'
            'If route is escalate, provide a short customer-facing escalation note plus a useful handoff summary for the human agent. '
            'If route is auto_respond, provide concise actionable steps grounded only in the retrieved passages and cite each step. '
            'Return JSON only.'
        )

        try:
            payload = self.provider.generate_json(system_prompt, user_prompt)
        except LLMProviderError:
            return None

        customer_message = str(payload.get('customer_message') or '').strip()
        handoff_summary = str(payload.get('handoff_summary') or '').strip()
        citations = [str(item).strip() for item in payload.get('citations', []) if str(item).strip()]
        cited_doc_ids = [str(item).strip() for item in payload.get('cited_doc_ids', []) if str(item).strip()]
        notes = [str(item).strip() for item in payload.get('notes', []) if str(item).strip()]

        if not customer_message:
            return None
        if not handoff_summary:
            handoff_summary = self._fallback_handoff(ticket, classification, passages, route)
        return GeneratedResponse(
            customer_message=customer_message,
            handoff_summary=handoff_summary,
            citations=citations,
            cited_doc_ids=cited_doc_ids,
            prompt_version='PROMPT-LLM-001-v2',
            notes=notes or ['llm_generation'],
        )

    def _fallback_handoff(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
        route: RouteDecision,
    ) -> str:
        lines = [
            f'Ticket: {ticket.ticket_id}',
            f'Channel: {ticket.channel}',
            f'Predicted intent: {classification.intent}',
            f'Predicted urgency: {classification.urgency}',
            f'Routing decision: {route.action}',
            f'Routing reason: {route.reason}',
            f'Customer summary: {ticket.summary_text}',
        ]
        for passage in passages[:3]:
            lines.append(f'- {passage.passage_id} | {passage.title} | {to_instruction(passage.text)}')
        return '\n'.join(lines)
