<<<<<<< HEAD
﻿# CloudServe Support Engine

A capstone-ready support system built from `D:\FDE\Capstone_Pack`, now upgraded to support:

- real LLM-backed ticket classification and response generation,
- FastAPI-based JSON API,
- a browser UI for ticket testing,
- provider switching between Groq and OpenAI-style endpoints,
- local cache for prompt/response reuse,
- persistent SQLite decision logging,
- deterministic fallback when LLM calls are disabled or fail.

## What changed from the baseline

The project still keeps the original local retrieval/routing/governance spine, but it is now **hybrid**:

1. ticket ingestion stays deterministic,
2. retrieval stays local and explainable,
3. routing stays policy-driven,
4. LLMs are used for classification refinement and grounded response drafting,
5. guardrails still validate every outbound response before release.

That means you can:

- start quickly with a free-tier Groq key,
- later switch provider/model by editing `.env`,
- still fall back safely if the provider fails.

## Important pack alignment

This upgrade was implemented with the pack requirements in mind, especially:

- `D:\FDE\Capstone_Pack\01_Read_First`
- `D:\FDE\Capstone_Pack\03_Reference\Setup_Guide.docx`
- `D:\FDE\Capstone_Pack\01_Read_First\02_Build_Specification.docx`

Concretely, this version now follows that guidance by:

- using `.env`-based key configuration,
- exposing a proper FastAPI app,
- preserving a clear pipeline split,
- keeping the harness runnable with `--input` and `--output`,
- caching model responses locally to protect free-tier limits,
- keeping **routing deterministic** even when the LLM refinement path is enabled,
- applying **stronger grounding validation** before any auto-response can be released,
- recording both end-to-end decisions and stage-level events in SQLite.

## Install

```powershell
cd D:\FDE\Capstone_Pack\cloudserve_support_engine
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
copy .env.example .env
```

## Groq first-run setup

Edit `.env` and set:

```env
SUPPORT_AI_USE_LLM_PROVIDER=true
SUPPORT_AI_LLM_PROVIDER=groq
SUPPORT_AI_LLM_API_KEY=your_groq_key
SUPPORT_AI_LLM_MODEL=llama-3.3-70b-versatile
```

If you want to force offline mode:

```env
SUPPORT_AI_USE_LLM_PROVIDER=false
```

## Later switch to OpenAI

Edit `.env` and change:

```env
SUPPORT_AI_LLM_PROVIDER=openai
SUPPORT_AI_LLM_API_KEY=your_openai_key
SUPPORT_AI_LLM_MODEL=your_exact_openai_model_name
SUPPORT_AI_LLM_API_STYLE=responses
```

If your chosen OpenAI model works better with Chat Completions in your account/setup, you can also try:

```env
SUPPORT_AI_LLM_API_STYLE=chat_completions
```

## Run the FastAPI app

```powershell
cd D:\FDE\Capstone_Pack\cloudserve_support_engine
uvicorn src.api:app --host 127.0.0.1 --port 8000 --reload
```

Open in browser:

- `http://127.0.0.1:8000/`

Useful endpoints:

- `GET /health`
- `GET /metrics`
- `GET /api/config`
- `GET /api/samples?dataset=validation`
- `GET /api/samples/{ticket_id}?dataset=validation`
- `POST /api/process`
- `POST /api/process/raw`

## UI workflow

The browser UI lets you:

- load a validation/development sample ticket,
- edit manual tickets,
- lock dataset-selected tickets so they are processed exactly as loaded,
- inspect classification,
- inspect retrieved passages,
- inspect route reasoning,
- inspect guardrail outcomes,
- inspect final customer response and human handoff summary.

## Run the unattended evaluation harness

```powershell
cd D:\FDE\Capstone_Pack\cloudserve_support_engine
python -m evaluation.harness --input data/validation_tickets.json --output evaluation/results/validation_run
```

Outputs:

- `ticket_results.jsonl`
- `metrics_report.json`
- `summary.md`

## Run tests

```powershell
cd D:\FDE\Capstone_Pack\cloudserve_support_engine
python -m unittest discover -s tests -v
```

## Architecture summary

### Deterministic pieces
- `src/ingest.py`
- `src/retrieve.py`
- `src/route.py`
- `src/guardrails.py`
- `src/logging_store.py`

### LLM-backed pieces
- `src/llm_provider.py`
- `src/llm_support.py`
- `src/pipeline.py`

### FastAPI and UI
- `src/api.py`
- `templates/index.html`
- `static/app.css`
- `static/app.js`

## Reliability strategy

Even with real LLM calls enabled, the project still degrades safely:

- if LLM classification fails, it falls back to local similarity-based classification,
- routing still uses deterministic local policy and retrieval signals,
- if LLM generation fails, it escalates instead of crashing,
- if grounding validation fails, the response is blocked,
- if guardrails fail, the response is blocked,
- if you disable LLMs entirely, the deterministic baseline still works.

## Caching

LLM responses are cached locally in:

- `D:\FDE\Capstone_Pack\cloudserve_support_engine\storage\llm_cache`

This helps with:

- Groq free-tier limits,
- repeatability during debugging,
- faster reruns.

## Decision logging

The SQLite decision log now includes:

- one end-to-end decision record per processed ticket,
- stage-level events for classification, routing, generation, and validation,
- routing classification and final displayed classification,
- retrieved passages,
- guardrail results,
- prompt version and response excerpt.

## Notes on model switching

This code treats model/provider choice as configuration, not code changes.

So your normal workflow is:

1. test with Groq free tier,
2. tune prompts and routing,
3. switch `.env` provider and model settings,
4. rerun the same API and harness commands.
=======
# FDE_Capstone
Final capstone project
>>>>>>> a81741acef7870417913906452f5c5ca3c1e2169
