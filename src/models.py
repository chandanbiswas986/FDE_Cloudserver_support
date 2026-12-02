from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class NormalizedTicket:
    ticket_id: str
    channel: str
    subject: str
    body: str
    received_at: str
    customer_id: str
    customer_name: str
    customer_tier: str
    customer_region: str
    language_fluency: str
    original_payload: dict[str, Any] = field(default_factory=dict)
    labels: dict[str, Any] = field(default_factory=dict)

    @property
    def combined_text(self) -> str:
        return ' '.join(part for part in [self.channel, self.subject, self.body] if part).strip()

    @property
    def summary_text(self) -> str:
        core = self.subject if self.subject else self.body
        return (core[:220] + '...') if len(core) > 220 else core

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ClassificationAlternative:
    value: str
    confidence: float


@dataclass
class TrainingMatch:
    ticket_id: str
    intent: str
    urgency: str
    expected_route: str
    score: float


@dataclass
class ClassificationResult:
    intent: str
    urgency: str
    confidence: float
    alternatives: list[ClassificationAlternative]
    answerable_probability: float
    route_probability: float
    neighbor_matches: list[TrainingMatch]
    source: str = 'local_similarity'
    reasoning: str = ''

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RetrievedPassage:
    passage_id: str
    doc_id: str
    title: str
    section: str
    score: float
    text: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RouteDecision:
    action: str
    score: float
    threshold: float
    reason: str
    policy_tags: list[str]
    routing_source: str = 'deterministic_local_policy'
    classification_intent_used: str = ''

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GeneratedResponse:
    customer_message: str
    handoff_summary: str
    citations: list[str]
    cited_doc_ids: list[str]
    prompt_version: str
    notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GuardrailCheck:
    name: str
    status: str
    details: str


@dataclass
class GuardrailResult:
    blocked: bool
    reason: str
    checks: list[GuardrailCheck]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProcessingResult:
    run_id: str
    ticket_id: str
    channel: str
    normalized_ticket: NormalizedTicket
    classification: ClassificationResult
    routing_classification: ClassificationResult
    retrieval: list[RetrievedPassage]
    route: RouteDecision
    response: GeneratedResponse
    guardrails: GuardrailResult
    final_action: str
    closed: bool
    escalated: bool
    latency_seconds: float
    errors: list[str]
    requirement_ids: list[str]
    labels: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
