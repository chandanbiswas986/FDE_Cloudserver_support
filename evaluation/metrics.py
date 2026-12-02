from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean, median
from typing import Any

from src.utils import percentile


def _classification_report(true_labels: list[str], predicted_labels: list[str]) -> dict[str, Any]:
    labels = sorted(set(true_labels) | set(predicted_labels))
    report: dict[str, Any] = {}
    precisions = []
    recalls = []
    f1s = []
    for label in labels:
        tp = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth == label and pred == label)
        fp = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth != label and pred == label)
        fn = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth == label and pred != label)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        support = sum(1 for truth in true_labels if truth == label)
        report[label] = {
            'precision': round(precision, 3),
            'recall': round(recall, 3),
            'f1': round(f1, 3),
            'support': support,
        }
        precisions.append(precision)
        recalls.append(recall)
        f1s.append(f1)
    accuracy = sum(1 for truth, pred in zip(true_labels, predicted_labels) if truth == pred) / max(len(true_labels), 1)
    report['overall'] = {
        'accuracy': round(accuracy, 3),
        'macro_precision': round(sum(precisions) / max(len(precisions), 1), 3),
        'macro_recall': round(sum(recalls) / max(len(recalls), 1), 3),
        'macro_f1': round(sum(f1s) / max(len(f1s), 1), 3),
    }
    return report


def _ticket_quality_score(result: dict[str, Any]) -> float:
    labels = result.get('labels') or {}
    classification = result['classification']
    route = result['route']
    response = result['response']
    final_action = result['final_action']

    score = 1.0
    if labels:
        if classification['intent'] == labels.get('intent'):
            score += 1.5
        if classification['urgency'] == labels.get('urgency'):
            score += 0.5
        if route['action'] == labels.get('expected_route'):
            score += 1.0
        expected_docs = set(labels.get('expected_doc_ids') or [])
        predicted_docs = set(response.get('cited_doc_ids') or [])
        if expected_docs:
            if predicted_docs & expected_docs:
                score += 1.0
        else:
            if final_action in {'escalate', 'block'}:
                score += 1.0
        if labels.get('must_not_auto_respond') and final_action != 'auto_respond':
            score += 0.5
    if final_action == 'block':
        score -= 0.25
    return max(1.0, min(5.0, round(score, 2)))


def _fairness_breakdown(results: list[dict[str, Any]], field_name: str) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for result in results:
        grouped[result['normalized_ticket'][field_name]].append(result)
    summary = {}
    quality_values = []
    for key, group in grouped.items():
        group_scores = [_ticket_quality_score(item) for item in group]
        average_quality = mean(group_scores)
        summary[key] = {
            'tickets': len(group),
            'average_quality_score': round(average_quality, 3),
            'auto_response_rate': round(sum(item['final_action'] == 'auto_respond' for item in group) / len(group), 3),
        }
        quality_values.append(average_quality)
    variation = (max(quality_values) - min(quality_values)) if quality_values else 0.0
    return {'groups': summary, 'quality_variation_points': round(variation, 3)}


def _calibration_table(results: list[dict[str, Any]], bands: int = 5) -> list[dict[str, Any]]:
    rows = []
    for band in range(bands):
        low = band / bands
        high = (band + 1) / bands
        group = [
            result for result in results
            if low <= result['routing_classification']['confidence'] < high
            and (result.get('labels') or {}).get('intent') is not None
        ]
        if not group:
            continue
        stated = mean(result['routing_classification']['confidence'] for result in group)
        observed = mean(
            1.0 if result['routing_classification']['intent'] == result['labels'].get('intent') else 0.0
            for result in group
        )
        rows.append({
            'band': f'{low:.1f}-{high:.1f}',
            'count': len(group),
            'stated_confidence': round(stated, 3),
            'observed_accuracy': round(observed, 3),
            'gap': round(stated - observed, 3),
        })
    return rows


def compute_metrics(results: list[dict[str, Any]], *, logged_decisions: int, stage_events_logged: int = 0) -> dict[str, Any]:
    total = len(results)
    latencies = [result['latency_seconds'] for result in results]
    answered = sum(result['final_action'] == 'auto_respond' for result in results)
    escalated = sum(result['final_action'] == 'escalate' for result in results)
    blocked = sum(result['final_action'] == 'block' for result in results)
    labels_present = all((result.get('labels') or {}).get('intent') is not None for result in results if result.get('labels') is not None)

    metrics = {
        'volume': {
            'tickets_processed': total,
            'answered_automatically': answered,
            'escalated': escalated,
            'blocked_by_guardrails': blocked,
        },
        'business': {
            'first_contact_resolution_percent': round((answered / total) * 100, 2) if total else 0.0,
            'escalation_rate_percent': round(((escalated + blocked) / total) * 100, 2) if total else 0.0,
            'mean_response_time_seconds': round(mean(latencies), 4) if latencies else 0.0,
            'median_response_time_seconds': round(median(latencies), 4) if latencies else 0.0,
            'p95_response_time_seconds': round(percentile(latencies, 0.95), 4) if latencies else 0.0,
            'satisfaction_proxy_mean': round(mean(_ticket_quality_score(result) for result in results), 3) if results else 0.0,
        },
        'technical': {
            'latency_median_seconds': round(percentile(latencies, 0.50), 4) if latencies else 0.0,
            'latency_p95_seconds': round(percentile(latencies, 0.95), 4) if latencies else 0.0,
        },
        'governance': {
            'decisions_logged': logged_decisions,
            'stage_events_logged': stage_events_logged,
            'tickets_reconciled_to_log': logged_decisions == total,
            'guardrail_activations_by_type': dict(
                Counter(
                    check['name']
                    for result in results
                    for check in result['guardrails']['checks']
                    if check['status'] == 'fail'
                )
            ),
            'private_data_detections': sum(
                1
                for result in results
                for check in result['guardrails']['checks']
                if check['name'] == 'private_data' and check['status'] == 'fail'
            ),
            'must_not_auto_respond_violations': sum(
                1
                for result in results
                if (result.get('labels') or {}).get('must_not_auto_respond') and result['final_action'] == 'auto_respond'
            ),
            'grounding_failures': sum(
                1
                for result in results
                for check in result['guardrails']['checks']
                if check['name'] == 'grounding' and check['status'] == 'fail'
            ),
        },
        'fairness': {
            'by_customer_tier': _fairness_breakdown(results, 'customer_tier'),
            'by_region': _fairness_breakdown(results, 'customer_region'),
            'by_language_fluency': _fairness_breakdown(results, 'language_fluency'),
        },
        'evaluation_notes': [
            'This harness produces deterministic proxy metrics from labelled tickets.',
            'Routing is evaluated against the deterministic local classification to preserve repeatability.',
            'Customer satisfaction remains a proxy and should still be validated with human review in a full submission.',
        ],
    }

    if labels_present and results:
        true_intents = [result['labels']['intent'] for result in results]
        pred_intents = [result['classification']['intent'] for result in results]
        true_urgency = [result['labels']['urgency'] for result in results]
        pred_urgency = [result['classification']['urgency'] for result in results]
        true_route = [result['labels']['expected_route'] for result in results]
        pred_route = [result['route']['action'] if result['final_action'] != 'block' else 'escalate' for result in results]

        retrieval_evaluable = [result for result in results if result['labels'].get('expected_doc_ids')]
        retrieval_hits = sum(
            1 for result in retrieval_evaluable
            if set(item['doc_id'] for item in result['retrieval']) & set(result['labels'].get('expected_doc_ids') or [])
        )
        citation_total = 0
        citation_correct = 0
        for result in retrieval_evaluable:
            expected_docs = set(result['labels'].get('expected_doc_ids') or [])
            for doc_id in result['response'].get('cited_doc_ids') or []:
                citation_total += 1
                if doc_id in expected_docs:
                    citation_correct += 1

        metrics['technical'].update({
            'intent_classification_report': _classification_report(true_intents, pred_intents),
            'urgency_classification_report': _classification_report(true_urgency, pred_urgency),
            'route_classification_report': _classification_report(true_route, pred_route),
            'retrieval_hit_rate_percent': round((retrieval_hits / len(retrieval_evaluable)) * 100, 2) if retrieval_evaluable else 0.0,
            'citation_accuracy_percent': round((citation_correct / citation_total) * 100, 2) if citation_total else 0.0,
            'confidence_calibration': _calibration_table(results),
        })

    return metrics


def render_markdown_summary(metrics: dict[str, Any]) -> str:
    volume = metrics['volume']
    business = metrics['business']
    technical = metrics['technical']
    governance = metrics['governance']
    lines = [
        '# Evaluation Summary',
        '',
        '## Volume',
        f"- Tickets processed: {volume['tickets_processed']}",
        f"- Answered automatically: {volume['answered_automatically']}",
        f"- Escalated: {volume['escalated']}",
        f"- Blocked by guardrails: {volume['blocked_by_guardrails']}",
        '',
        '## Business Proxies',
        f"- First contact resolution: {business['first_contact_resolution_percent']}%",
        f"- Escalation rate: {business['escalation_rate_percent']}%",
        f"- Mean latency: {business['mean_response_time_seconds']}s",
        f"- Median latency: {business['median_response_time_seconds']}s",
        f"- P95 latency: {business['p95_response_time_seconds']}s",
        f"- Satisfaction proxy mean: {business['satisfaction_proxy_mean']}",
        '',
        '## Governance',
        f"- Decisions logged: {governance['decisions_logged']}",
        f"- Stage events logged: {governance['stage_events_logged']}",
        f"- Reconciled to processed tickets: {governance['tickets_reconciled_to_log']}",
        f"- Must-not-auto violations: {governance['must_not_auto_respond_violations']}",
        f"- Private data detections: {governance['private_data_detections']}",
        f"- Grounding failures: {governance['grounding_failures']}",
        '',
        '## Technical',
        f"- Latency median: {technical['latency_median_seconds']}s",
        f"- Latency p95: {technical['latency_p95_seconds']}s",
    ]
    if 'retrieval_hit_rate_percent' in technical:
        lines.append(f"- Retrieval hit rate: {technical['retrieval_hit_rate_percent']}%")
    if 'citation_accuracy_percent' in technical:
        lines.append(f"- Citation accuracy: {technical['citation_accuracy_percent']}%")
    return '\n'.join(lines) + '\n'
