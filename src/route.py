from __future__ import annotations

from .models import ClassificationResult, NormalizedTicket, RetrievedPassage, RouteDecision
from .utils import clip, humanize_label

MUST_ESCALATE_INTENTS = {'security_incident', 'compliance_request', 'feature_request', 'unclear_request'}
HIGH_TOUCH_INTENTS = {'performance_degradation', 'database_issue'}
SENSITIVE_BUT_DOCUMENTED = {'billing_query', 'data_residency'}


class Router:
    def __init__(self, *, threshold: float, min_retrieval_score: float, kill_switch: bool = False) -> None:
        self.threshold = threshold
        self.min_retrieval_score = min_retrieval_score
        self.kill_switch = kill_switch

    def decide(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        passages: list[RetrievedPassage],
    ) -> RouteDecision:
        policy_tags: list[str] = []
        top_score = passages[0].score if passages else 0.0

        if self.kill_switch:
            return RouteDecision(
                action='escalate',
                score=0.0,
                threshold=self.threshold,
                reason='Automation kill switch is enabled, so this ticket is routed to a human specialist.',
                policy_tags=['kill_switch'],
                routing_source='deterministic_local_policy',
                classification_intent_used=classification.intent,
            )

        if classification.intent in MUST_ESCALATE_INTENTS:
            return RouteDecision(
                action='escalate',
                score=0.0,
                threshold=self.threshold,
                reason=f"{humanize_label(classification.intent).title()} tickets are always escalated by policy.",
                policy_tags=['must_escalate_intent'],
                routing_source='deterministic_local_policy',
                classification_intent_used=classification.intent,
            )

        if not passages or top_score < self.min_retrieval_score:
            return RouteDecision(
                action='escalate',
                score=0.0,
                threshold=self.threshold,
                reason='No sufficiently grounded documentation passage was retrieved for this ticket.',
                policy_tags=['no_grounding'],
                routing_source='deterministic_local_policy',
                classification_intent_used=classification.intent,
            )

        retrieval_confidence = clip(top_score / max(self.min_retrieval_score * 2.5, 0.20))
        auto_score = (
            0.55 * classification.route_probability
            + 0.20 * classification.answerable_probability
            + 0.25 * retrieval_confidence
        )

        if classification.intent in HIGH_TOUCH_INTENTS:
            policy_tags.append('high_touch_intent')
            auto_score -= 0.18 if classification.urgency == 'high' else 0.05
        if classification.intent in SENSITIVE_BUT_DOCUMENTED and classification.urgency == 'high':
            policy_tags.append('sensitive_high_urgency')
            auto_score -= 0.08
        if ticket.language_fluency == 'non_fluent':
            policy_tags.append('language_conservatism')
            auto_score -= 0.03

        auto_score = clip(auto_score)
        action = 'auto_respond' if auto_score >= self.threshold else 'escalate'
        comparison = 'meets' if action == 'auto_respond' else 'falls below'
        reason = (
            f"Deterministic local routing used intent '{humanize_label(classification.intent)}' with route score {auto_score:.2f}; "
            f"top passage score {top_score:.2f}; this {comparison} the auto-response threshold of {self.threshold:.2f}."
        )
        return RouteDecision(
            action=action,
            score=auto_score,
            threshold=self.threshold,
            reason=reason,
            policy_tags=policy_tags,
            routing_source='deterministic_local_policy',
            classification_intent_used=classification.intent,
        )
