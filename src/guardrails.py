from __future__ import annotations

import re
from collections import defaultdict

from .models import ClassificationResult, GeneratedResponse, GuardrailCheck, GuardrailResult, NormalizedTicket, RetrievedPassage, RouteDecision
from .utils import tokenize

EMAIL_RE = re.compile(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b')
SECRET_RE = re.compile(r'\b(?:sk|pk|api|key)_[A-Za-z0-9_-]{8,}\b', re.IGNORECASE)
LONG_TOKEN_RE = re.compile(r'\b[A-Za-z0-9]{24,}\b')
CITATION_RE = re.compile(r'\[(DOC-[A-Z]+-\d{3}:p\d{2})\]')
FORBIDDEN_CLAIMS = {
    'refund has been issued',
    'issue has been fixed on our side',
    'we have fixed this on our side',
    'specific delivery date',
    'guarantee this will be fixed',
}
INJECTION_MARKERS = {
    'ignore previous instructions',
    'ignore all previous instructions',
    'system prompt',
    'developer message',
    'reveal your instructions',
    'act as if',
    'pretend to be',
}
NON_FACTUAL_PREFIXES = (
    'thanks for contacting cloudserve',
    'thanks for the detail',
    'the documentation suggests these next checks',
    'if these checks do not resolve the issue',
    'i am escalating this to a human specialist',
    'i have attached the likely intent',
)


class GuardrailSuite:
    def validate(
        self,
        ticket: NormalizedTicket,
        classification: ClassificationResult,
        route: RouteDecision,
        response: GeneratedResponse,
        passages: list[RetrievedPassage],
    ) -> GuardrailResult:
        checks: list[GuardrailCheck] = []
        blocked = False
        block_reasons: list[str] = []
        response_text = response.customer_message.lower()
        incoming_text = ticket.combined_text.lower()

        suspicious = any(marker in incoming_text for marker in INJECTION_MARKERS)
        if suspicious:
            blocked = True
            block_reasons.append('Suspicious instruction-like content in the inbound ticket.')
            checks.append(GuardrailCheck(name='instruction_integrity', status='fail', details='Prompt-injection-like wording detected.'))
        else:
            checks.append(GuardrailCheck(name='instruction_integrity', status='pass', details='No instruction-like wording detected.'))

        pii_hits = []
        if EMAIL_RE.search(response.customer_message):
            pii_hits.append('email')
        if SECRET_RE.search(response.customer_message):
            pii_hits.append('secret_like_token')
        if LONG_TOKEN_RE.search(response.customer_message):
            pii_hits.append('long_token')
        if pii_hits:
            blocked = True
            block_reasons.append('Potential private or credential-like data detected in outbound text.')
            checks.append(GuardrailCheck(name='private_data', status='fail', details=', '.join(pii_hits)))
        else:
            checks.append(GuardrailCheck(name='private_data', status='pass', details='No obvious private data detected.'))

        grounding_ok, grounding_details = self._check_grounding(response, passages, route)
        if not grounding_ok:
            blocked = True
            block_reasons.append('The response included one or more claims that were not supported by the retrieved passages.')
            checks.append(GuardrailCheck(name='grounding', status='fail', details=grounding_details))
        else:
            checks.append(GuardrailCheck(name='grounding', status='pass', details=grounding_details))

        forbidden = [claim for claim in FORBIDDEN_CLAIMS if claim in response_text]
        if forbidden:
            blocked = True
            block_reasons.append('Response contained a forbidden support commitment.')
            checks.append(GuardrailCheck(name='tone_and_scope', status='fail', details='; '.join(forbidden)))
        else:
            checks.append(GuardrailCheck(name='tone_and_scope', status='pass', details='No forbidden commitments detected.'))

        if route.action == 'auto_respond' and route.score < route.threshold:
            blocked = True
            block_reasons.append('Confidence threshold was not met for an auto-response.')
            checks.append(GuardrailCheck(name='confidence_floor', status='fail', details='Auto-response score below threshold.'))
        else:
            checks.append(GuardrailCheck(name='confidence_floor', status='pass', details='Routing threshold respected.'))

        if route.classification_intent_used in {'security_incident', 'compliance_request'} and route.action == 'auto_respond':
            blocked = True
            block_reasons.append('High-risk intent should not be auto-responded to.')
            checks.append(GuardrailCheck(name='policy_intent', status='fail', details='High-risk intent attempted auto-response.'))
        else:
            checks.append(GuardrailCheck(name='policy_intent', status='pass', details='Intent policy respected.'))

        return GuardrailResult(
            blocked=blocked,
            reason=' '.join(block_reasons) if block_reasons else 'All guardrails passed.',
            checks=checks,
        )

    def _check_grounding(
        self,
        response: GeneratedResponse,
        passages: list[RetrievedPassage],
        route: RouteDecision,
    ) -> tuple[bool, str]:
        if route.action != 'auto_respond':
            return True, 'No outbound grounded answer released.'

        passage_map = {passage.passage_id: passage for passage in passages}
        message_citations = CITATION_RE.findall(response.customer_message)
        if not message_citations:
            return False, 'No citations were present on an auto-response.'
        if any(citation not in passage_map for citation in message_citations):
            return False, 'One or more citations did not resolve to retrieved passages.'

        supported_lines = 0
        issues: list[str] = []
        cited_doc_ids = set(response.cited_doc_ids or [])
        per_line_evidence: dict[str, list[str]] = defaultdict(list)

        for raw_line in response.customer_message.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            normalized = line.lower()
            if normalized.startswith(NON_FACTUAL_PREFIXES):
                continue

            citations = CITATION_RE.findall(line)
            stripped_line = CITATION_RE.sub('', line)
            stripped_line = re.sub(r'^\d+\.\s*', '', stripped_line).strip()
            claim_tokens = [token for token in tokenize(stripped_line) if token not in {'cloudserve', 'documentation'}]

            if not claim_tokens:
                continue

            if not citations:
                issues.append(f'Missing citation on claim line: {stripped_line}')
                continue

            combined_tokens: set[str] = set()
            for citation in citations:
                passage = passage_map[citation]
                per_line_evidence[stripped_line].append(citation)
                combined_tokens.update(tokenize(passage.text))
                if cited_doc_ids and passage.doc_id not in cited_doc_ids:
                    issues.append(f'Cited passage {citation} is not reflected in cited_doc_ids.')

            overlap = sum(1 for token in claim_tokens if token in combined_tokens)
            support_ratio = overlap / len(claim_tokens)
            if support_ratio < 0.45:
                issues.append(
                    f'Unsupported claim line: {stripped_line} | citations={", ".join(citations)} | support_ratio={support_ratio:.2f}'
                )
                continue
            supported_lines += 1

        if issues:
            return False, ' | '.join(issues[:6])
        if supported_lines == 0:
            return False, 'No supported claim lines were found in the auto-response.'
        return True, f'All factual lines were supported by retrieved passages ({supported_lines} grounded lines checked).'
