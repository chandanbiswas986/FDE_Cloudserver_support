from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.pipeline import SupportPipeline
from src.utils import dump_json, ensure_directory, load_json

from .metrics import compute_metrics, render_markdown_summary


def _load_tickets(path: Path) -> list[dict[str, Any]]:
    payload = load_json(path)
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        return [payload]
    raise ValueError(f'Unsupported ticket file format at {path}')


def run_harness(
    input_path: Path,
    output_path: Path,
    project_root: Path | None = None,
    pipeline_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pipeline = SupportPipeline.from_project_root(project_root, overrides=pipeline_overrides)
    tickets = _load_tickets(input_path)
    output_dir = ensure_directory(output_path)

    results = []
    results_path = output_dir / 'ticket_results.jsonl'
    with results_path.open('w', encoding='utf-8') as handle:
        for ticket in tickets:
            result = pipeline.process_ticket(ticket).to_dict()
            results.append(result)
            handle.write(json.dumps(result, ensure_ascii=False) + '\n')

    metrics = compute_metrics(
        results,
        logged_decisions=pipeline.log_store.count_records(run_id=pipeline.run_id),
        stage_events_logged=pipeline.log_store.count_stage_events(run_id=pipeline.run_id),
    )
    dump_json(output_dir / 'metrics_report.json', metrics)
    (output_dir / 'summary.md').write_text(render_markdown_summary(metrics), encoding='utf-8')
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description='Run the CloudServe support evaluation harness.')
    parser.add_argument('--input', required=True, help='Path to the ticket JSON file to process.')
    parser.add_argument('--output', required=True, help='Directory where the harness should write results.')
    parser.add_argument('--project-root', default=str(Path(__file__).resolve().parent.parent))
    args = parser.parse_args()

    metrics = run_harness(Path(args.input), Path(args.output), project_root=Path(args.project_root))
    print(json.dumps(metrics['volume'], indent=2))
    print(json.dumps(metrics['business'], indent=2))


if __name__ == '__main__':
    main()
