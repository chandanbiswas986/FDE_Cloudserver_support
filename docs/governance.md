# Governance Notes

## Decision logging

Each processed ticket is written to SQLite with:

- input summary,
- model name/version,
- prediction and urgency,
- confidence and alternatives,
- threshold applied,
- retrieved sources,
- final action,
- guardrail outcomes,
- prompt version,
- requirement IDs,
- response excerpt,
- full handoff summary.

## Guardrails implemented

1. **Instruction integrity**: block prompt-injection-like input.
2. **Private data**: block outbound email / secret-like / token-like text.
3. **Grounding**: auto-responses must cite retrieved passage IDs.
4. **Tone and scope**: block forbidden commitments.
5. **Confidence floor**: block any attempted auto-response under threshold.
6. **Policy intent**: high-risk intents must not auto-respond.

## LLM-specific controls

The upgraded version adds:

- provider response caching to reduce cost and rate-limit exposure,
- deterministic fallback if LLM classification fails,
- deterministic fallback or safe escalation if LLM generation fails,
- policy-driven routing so the model does not get final authority on high-risk categories.

## Kill switch

Set `SUPPORT_AI_KILL_SWITCH=true` in `.env` to force all tickets to escalate without changing code.

## Incident posture

If the system cannot retrieve sources, cannot generate safely, or detects suspicious instruction-like content, it degrades to escalation or blocking instead of crashing.

## Risk position

The most likely harmful failure mode remains a confident but weakly grounded answer. The design counters that with:

- explicit retrieval grounding,
- conservative routing,
- must-escalate intents,
- output validation,
- persistent decision logging,
- fallback escalation if the provider misbehaves or times out.
