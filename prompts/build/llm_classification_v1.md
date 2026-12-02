# PROMPT-LLM-CLASSIFY-001 v1

Purpose: refine ticket classification using an LLM while preserving a fixed allowed intent list.

Requirements:

- output strict JSON,
- choose exactly one allowed intent,
- estimate urgency,
- estimate answerable and route probabilities,
- stay conservative on confidence,
- keep unsafe classes easy to escalate.
