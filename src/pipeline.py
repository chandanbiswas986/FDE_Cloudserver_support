from __future__ import annotations

import copy
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from .classify import SupportClassifier
from .config import Settings
from .generate import TemplateResponseGenerator
from .guardrails import GuardrailSuite
from .ingest import TicketIngester
from .llm_provider import create_llm_provider
from .llm_support import LLMWorkflowEngine
from .logging_store import DecisionLogStore
from .models import GeneratedResponse, ProcessingResult, RouteDecision
from .retrieve import DocumentationRetriever
from .route import Router
from .utils import percentile


@dataclass
class RuntimeMetrics:
    processed: int = 0
    outcomes: Counter = field(default_factory=Counter)
    channels: Counter = field(default_factory=Counter)
    guardrail_blocks: Counter = field(default_factory=Counter)
    latencies: list[float] = field(default_factory=list)

    def record(self, result: ProcessingResult) -> None:
        self.processed += 1
        self.outcomes[result.final_action] += 1
        self.channels[result.channel] += 1
        self.latencies.append(result.latency_seconds)
        if result.guardrails.blocked:
            for check in result.guardrails.checks:
                if check.status == 'fail':
                    self.guardrail_blocks[check.name] += 1

    def to_prometheus_text(self) -> str:
        lines = [
            '# TYPE support_tickets_processed_total counter',
            f'support_tickets_processed_total {self.processed}',
        ]
        for outcome, count in sorted(self.outcomes.items()):
            lines.append(f'support_outcome_total{{outcome="{outcome}"}} {count}')
        for channel, count in sorted(self.channels.items()):
            lines.append(f'support_channel_total{{channel="{channel}"}} {count}')
        for guardrail, count in sorted(self.guardrail_blocks.items()):
            lines.append(f'support_guardrail_blocks_total{{guardrail="{guardrail}"}} {count}')
        if self.latencies:
            lines.append(f'support_latency_seconds_median {percentile(self.latencies, 0.50):.6f}')
            lines.append(f'support_latency_seconds_p95 {percentile(self.latencies, 0.95):.6f}')
        return '\n'.join(lines) + '\n'


class SupportPipeline:
    def __init__(
        self,
        *,
        settings: Settings,
        ingester: TicketIngester,
        classifier: SupportClassifier,
        retriever: DocumentationRetriever,
        router: Router,
        generator: TemplateResponseGenerator,
        guardrails: GuardrailSuite,
        log_store: DecisionLogStore,
        llm_workflow: LLMWorkflowEngine,
    ) -> None:
        self.settings = settings
        self.ingester = ingester
        self.classifier = classifier
        self.retriever = retriever
        self.router = router
        self.generator = generator
        self.guardrails = guardrails
        self.log_store = log_store
        self.llm_workflow = llm_workflow
        self.runtime_metrics = RuntimeMetrics()
        self.run_id = f'run-{uuid4().hex[:10]}'
        self.requirement_ids = ['FR-01', 'FR-02', 'FR-03', 'FR-04', 'FR-05', 'FR-06', 'FR-07', 'FR-08', 'FR-09']

    @classmethod
    def from_project_root(cls, project_root: Path | None = None, overrides: dict | None = None) -> 'SupportPipeline':
        settings = Settings.from_env(project_root=project_root, overrides=overrides)
        ingester = TicketIngester()
        classifier = SupportClassifier.from_path(settings.development_tickets_path)
        threshold = settings.route_threshold if settings.route_threshold is not None else classifier.suggest_route_threshold(
            target_auto_rate=settings.route_target_auto_rate
        )
        retriever = DocumentationRetriever.from_path(
            settings.documentation_path,
            top_k=settings.retrieval_top_k,
            min_score=settings.retrieval_min_score,
        )
        router = Router(threshold=threshold, min_retrieval_score=settings.retrieval_min_score, kill_switch=settings.kill_switch)
        generator = TemplateResponseGenerator(settings)
        guardrails = GuardrailSuite()
        log_store = DecisionLogStore(settings.decision_db_path)
        llm_provider = create_llm_provider(settings)
        llm_workflow = LLMWorkflowEngine(llm_provider)
        return cls(
            settings=settings,
            ingester=ingester,
            classifier=classifier,
            retriever=retriever,
            router=router,
            generator=generator,
            guardrails=guardrails,
            log_store=log_store,
            llm_workflow=llm_workflow,
        )

    def process_ticket(self, payload: object) -> ProcessingResult:
        started = time.perf_counter()
        errors: list[str] = []
        ticket = self.ingester.normalize(payload)

        routing_classification = self.classifier.predict(ticket, exclude_ticket_id=ticket.ticket_id)
        final_classification = copy.deepcopy(routing_classification)

        if self.settings.use_llm_provider and self.settings.llm_enable_classification:
            try:
                final_classification = self.llm_workflow.classify_ticket(
                    ticket,
                    copy.deepcopy(routing_classification),
                    available_intents=self.classifier.available_intents(),
                )
            except Exception as exc:
                errors.append(f'llm_classification_error:{exc.__class__.__name__}:{exc}')
                final_classification = copy.deepcopy(routing_classification)

        passages = self.retriever.search(ticket, routing_classification.intent)
        route = self.router.decide(ticket, routing_classification, passages)

        try:
            response = None
            if self.settings.use_llm_provider and self.settings.llm_enable_generation:
                response = self.llm_workflow.generate_response(ticket, final_classification, passages, route)
            if response is None:
                response = self.generator.generate(ticket, final_classification, passages, route)
        except Exception as exc:
            errors.append(f'generation_error:{exc.__class__.__name__}:{exc}')
            route = RouteDecision(
                action='escalate',
                score=0.0,
                threshold=self.router.threshold,
                reason='Generation failed, so the ticket was escalated safely instead of crashing the pipeline.',
                policy_tags=['generation_failure'],
                routing_source='deterministic_local_policy',
                classification_intent_used=routing_classification.intent,
            )
            response = GeneratedResponse(
                customer_message='Thanks for the detail. I could not complete a safe automated response, so this ticket has been escalated to a human specialist.',
                handoff_summary=(
                    f'Ticket: {ticket.ticket_id}\n'
                    f'Escalation reason: generation failure fallback\n'
                    f'Predicted intent: {final_classification.intent}\n'
                    f'Predicted urgency: {final_classification.urgency}'
                ),
                citations=[],
                cited_doc_ids=[],
                prompt_version='PROMPT-FALLBACK-001-v2',
                notes=['fallback_after_generation_error'],
            )

        guardrails = self.guardrails.validate(ticket, final_classification, route, response, passages)
        final_action = route.action
        if guardrails.blocked:
            final_action = 'block'
            response.customer_message = self.generator.blocked_message()

        latency_seconds = time.perf_counter() - started
        result = ProcessingResult(
            run_id=self.run_id,
            ticket_id=ticket.ticket_id,
            channel=ticket.channel,
            normalized_ticket=ticket,
            classification=final_classification,
            routing_classification=routing_classification,
            retrieval=passages,
            route=route,
            response=response,
            guardrails=guardrails,
            final_action=final_action,
            closed=(final_action == 'auto_respond'),
            escalated=(final_action in {'escalate', 'block'}),
            latency_seconds=latency_seconds,
            errors=errors,
            requirement_ids=self.requirement_ids,
            labels=ticket.labels,
        )
        self.log_store.write_result(result, model_name=self.settings.model_name)
        self.log_store.write_stage_events(result)
        self.runtime_metrics.record(result)
        return result

    def health_snapshot(self) -> dict:
        return {
            'status': 'ok',
            'run_id': self.run_id,
            'route_threshold': self.router.threshold,
            'retrieval_top_k': self.settings.retrieval_top_k,
            'processed': self.runtime_metrics.processed,
            'decision_db_path': str(self.settings.decision_db_path),
            'llm_enabled': self.settings.use_llm_provider,
            'llm_provider': self.settings.llm_provider,
            'llm_api_style': self.settings.llm_api_style,
            'llm_model': self.settings.model_name,
            'llm_cache_enabled': self.settings.llm_cache_enabled,
        }
