# Discovery Findings

This project direction was chosen after reading the capstone brief, build specification, setup/evaluation/governance references, submission guidance, stakeholder interview transcripts, and dataset guide, plus inspecting the provided JSON datasets.

## Core problem statement

CloudServe does not primarily need a chatbot. It needs a **support triage and grounded-response system** that reduces response time on repetitive tickets, avoids unsafe automation on high-risk cases, and improves escalation quality by attaching context and evidence.

## Evidence pulled from the pack

### 1. Most incoming work is already answerable from the knowledge base

From the 500 development tickets:

- 357 / 500 tickets (71.4%) are labelled `answerable_from_docs=true`.
- 311 / 500 tickets (62.2%) are labelled `expected_route=auto_respond`.

This strongly supports Sofia and Ines: the bottleneck is not missing answers, but retrieving and reusing authoritative ones quickly.

### 2. A large share of escalations should have been avoidable

- Historical escalations in the development set: 281 tickets.
- Historically escalated **and still answerable from docs**: 138 tickets (49.1%).

This supports Daniel's claim that roughly half of tier-two work is confidence/findability failure rather than true complexity.

### 3. Some classes must never be auto-responded to

The dataset explicitly marks several categories as unsafe for autonomous answering:

- `security_incident`
- `compliance_request`
- `feature_request`
- `unclear_request`

The system therefore implements hard routing policy rather than relying only on confidence thresholds.

### 4. Handoffs are part of the product, not a fallback afterthought

Interview evidence repeatedly says escalations currently arrive with poor context. The build therefore generates a structured handoff summary for every escalated or blocked ticket.

### 5. Explainability and governance are first-class requirements

Marcus explicitly requires explainability for compliance review. The brief and governance framework both require persistent, reconstructable decision logs. That requirement shaped the SQLite schema and the per-ticket decision record.

### 6. Fairness risk is real even if the datasets are simplified

The pack highlights non-fluent English as a likely failure point for retrieval systems. The development data contains 120 / 500 non-fluent tickets (24.0%), so the evaluation harness includes fairness slices by language fluency, region, and customer tier.

## Design consequence

The resulting project is a **hybrid support engine**:

- answer repetitive, well-grounded tickets quickly,
- escalate unsafe or weakly grounded tickets,
- attach reasoning and sources for human follow-up,
- keep a persistent audit trail.
