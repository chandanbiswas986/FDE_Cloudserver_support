from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from .models import ProcessingResult
from .utils import utc_now_iso


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    return str(value)


class DecisionLogStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _ensure_schema(self) -> None:
        with self._connect() as connection:
            connection.execute(
                '''
                CREATE TABLE IF NOT EXISTS decisions (
                    decision_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'end_to_end',
                    ticket_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    customer_tier TEXT,
                    customer_region TEXT,
                    language_fluency TEXT,
                    input_summary TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    prediction TEXT,
                    urgency TEXT,
                    confidence REAL,
                    alternatives TEXT,
                    answerable_probability REAL,
                    route_probability REAL,
                    threshold REAL,
                    action_taken TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    sources_used TEXT,
                    guardrails TEXT,
                    prompt_version TEXT,
                    requirement_ids TEXT,
                    response_excerpt TEXT,
                    handoff_summary TEXT,
                    latency_seconds REAL,
                    labels TEXT,
                    raw_ticket TEXT
                )
                '''
            )
            connection.execute(
                '''
                CREATE TABLE IF NOT EXISTS decision_events (
                    event_id TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    ticket_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    action_taken TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                '''
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(decisions)").fetchall()}
            if 'stage' not in columns:
                connection.execute("ALTER TABLE decisions ADD COLUMN stage TEXT NOT NULL DEFAULT 'end_to_end'")
            connection.commit()

    def write_result(self, result: ProcessingResult, model_name: str) -> str:
        decision_id = f'dec-{uuid4().hex[:12]}'
        with self._connect() as connection:
            connection.execute(
                '''
                INSERT INTO decisions (
                    decision_id, run_id, created_at, stage, ticket_id, channel, customer_tier, customer_region,
                    language_fluency, input_summary, model_name, model_version, prediction, urgency,
                    confidence, alternatives, answerable_probability, route_probability, threshold,
                    action_taken, reason, sources_used, guardrails, prompt_version, requirement_ids,
                    response_excerpt, handoff_summary, latency_seconds, labels, raw_ticket
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    decision_id,
                    result.run_id,
                    utc_now_iso(),
                    'end_to_end',
                    result.ticket_id,
                    result.channel,
                    result.normalized_ticket.customer_tier,
                    result.normalized_ticket.customer_region,
                    result.normalized_ticket.language_fluency,
                    result.normalized_ticket.summary_text,
                    model_name,
                    'v2',
                    result.classification.intent,
                    result.classification.urgency,
                    result.classification.confidence,
                    json.dumps([asdict(item) for item in result.classification.alternatives], ensure_ascii=False),
                    result.classification.answerable_probability,
                    result.classification.route_probability,
                    result.route.threshold,
                    result.final_action,
                    result.guardrails.reason if result.guardrails.blocked else result.route.reason,
                    json.dumps([asdict(item) for item in result.retrieval], ensure_ascii=False),
                    json.dumps(result.guardrails.to_dict(), ensure_ascii=False),
                    result.response.prompt_version,
                    json.dumps(result.requirement_ids, ensure_ascii=False),
                    result.response.customer_message[:500],
                    result.response.handoff_summary,
                    result.latency_seconds,
                    json.dumps(result.labels, ensure_ascii=False),
                    json.dumps(result.normalized_ticket.original_payload, ensure_ascii=False, default=_json_default),
                ),
            )
            connection.commit()
        return decision_id

    def write_stage_events(self, result: ProcessingResult) -> None:
        stages = [
            (
                'classification',
                'classified',
                result.routing_classification.reasoning,
                {
                    'routing_classification': result.routing_classification.to_dict(),
                    'display_classification': result.classification.to_dict(),
                },
            ),
            (
                'routing',
                result.route.action,
                result.route.reason,
                result.route.to_dict(),
            ),
            (
                'generation',
                'generated' if result.response.customer_message else 'empty',
                'Response object prepared before validation.',
                result.response.to_dict(),
            ),
            (
                'validation',
                result.final_action,
                result.guardrails.reason,
                result.guardrails.to_dict(),
            ),
        ]
        with self._connect() as connection:
            decision_row = connection.execute(
                'SELECT decision_id FROM decisions WHERE run_id = ? AND ticket_id = ? ORDER BY created_at DESC LIMIT 1',
                (result.run_id, result.ticket_id),
            ).fetchone()
            decision_id = decision_row[0] if decision_row else f'dec-missing-{uuid4().hex[:8]}'
            for stage, action_taken, reason, payload in stages:
                connection.execute(
                    '''
                    INSERT INTO decision_events (
                        event_id, decision_id, run_id, created_at, ticket_id, stage, action_taken, reason, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''',
                    (
                        f'evt-{uuid4().hex[:12]}',
                        decision_id,
                        result.run_id,
                        utc_now_iso(),
                        result.ticket_id,
                        stage,
                        action_taken,
                        reason,
                        json.dumps(payload, ensure_ascii=False),
                    ),
                )
            connection.commit()

    def count_records(self, run_id: str | None = None) -> int:
        query = 'SELECT COUNT(*) FROM decisions'
        params: tuple[Any, ...] = ()
        if run_id:
            query += ' WHERE run_id = ?'
            params = (run_id,)
        with self._connect() as connection:
            row = connection.execute(query, params).fetchone()
        return int(row[0]) if row else 0

    def count_stage_events(self, run_id: str | None = None) -> int:
        query = 'SELECT COUNT(*) FROM decision_events'
        params: tuple[Any, ...] = ()
        if run_id:
            query += ' WHERE run_id = ?'
            params = (run_id,)
        with self._connect() as connection:
            row = connection.execute(query, params).fetchone()
        return int(row[0]) if row else 0
