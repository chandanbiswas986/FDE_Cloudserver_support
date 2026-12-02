# Architecture

## Product position

CloudServe still does not only need a chatbot. It needs a governed support operating system for repetitive, documentation-grounded tickets.

## Upgraded architecture

The current implementation is a **hybrid retrieval + policy + LLM system**:

1. **Ingest**: normalize all channels into one ticket shape.
2. **Baseline classify**: infer likely intent/urgency/route from the labelled development set.
3. **LLM classify**: optionally refine the classification into strict JSON when a provider is enabled.
4. **Retrieve**: search the knowledge base locally at passage level.
5. **Route**: combine retrieval grounding, calibrated threshold, and hard safety policies.
6. **LLM generate**: optionally draft a grounded answer or escalation package.
7. **Validate**: run guardrails on every output.
8. **Persist**: log every decision to SQLite.
9. **Serve**: expose FastAPI JSON endpoints and a browser UI.
10. **Evaluate**: run the harness unattended from `--input` to `--output`.

## Why this shape

This keeps the important capstone properties:

- explainable retrieval,
- deterministic routing policy,
- auditable logging,
- graceful degradation,
- compatibility with both free-tier and paid providers.

At the same time, it upgrades the product into a genuinely LLM-powered system for:

- classification refinement,
- better customer-facing language,
- richer escalation summaries.

## Provider abstraction

The code treats provider choice as configuration, not architecture.

You can switch between providers by `.env`:

- `SUPPORT_AI_LLM_PROVIDER=groq`
- `SUPPORT_AI_LLM_PROVIDER=openai`

and by changing:

- `SUPPORT_AI_LLM_MODEL`
- `SUPPORT_AI_LLM_API_STYLE`
- `SUPPORT_AI_LLM_API_KEY`

## Acceptance-criteria mapping

| Criterion | Implemented by |
|---|---|
| A1 | README install/run instructions + FastAPI entrypoint |
| A2 | `src/ingest.py` |
| A3 | `src/classify.py` + `src/llm_support.py` |
| A4 | `src/retrieve.py` |
| A5 | `src/route.py` |
| A6 | `src/generate.py` and optional `src/llm_support.py` response generation |
| A7 | `src/guardrails.py` |
| A8 | `src/logging_store.py` |
| A9 | `evaluation/harness.py` |
| A10 | `evaluation/metrics.py` |
| A11 | fallback paths in `src/pipeline.py` |
| A12 | `python -m unittest discover -s tests -v` |
