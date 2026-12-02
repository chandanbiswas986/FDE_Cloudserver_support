from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .config import Settings
from .pipeline import SupportPipeline
from .utils import load_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Jinja2Templates(directory=str(PROJECT_ROOT / 'templates'))


class TicketRequest(BaseModel):
    ticket_id: str = Field(default='UI-TEST-001')
    channel: str = Field(default='chat')
    subject: str = Field(default='')
    body: str
    received_at: str = Field(default='2026-12-02T10:00:00Z')
    customer_id: str = Field(default='CUST-UI')
    customer_name: str = Field(default='UI Tester')
    customer_tier: str = Field(default='business')
    customer_region: str = Field(default='asia_pacific')
    language_fluency: str = Field(default='fluent')


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env(project_root=PROJECT_ROOT)


@lru_cache(maxsize=1)
def get_pipeline() -> SupportPipeline:
    return SupportPipeline.from_project_root(PROJECT_ROOT)


def _load_samples(dataset: str) -> list[dict[str, Any]]:
    settings = get_settings()
    dataset = dataset.lower().strip()
    if dataset == 'development':
        path = settings.development_tickets_path
    elif dataset == 'validation':
        path = settings.validation_tickets_path
    else:
        raise HTTPException(status_code=400, detail='dataset must be development or validation')
    payload = load_json(path)
    if not isinstance(payload, list):
        raise HTTPException(status_code=500, detail='sample dataset is not a list')
    return payload


app = FastAPI(
    title='CloudServe Support Engine',
    description='FastAPI UI for the CloudServe capstone support assistant.',
    version='2.0.0',
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)
app.mount('/static', StaticFiles(directory=str(PROJECT_ROOT / 'static')), name='static')


@app.get('/', response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    settings = get_settings()
    pipeline = get_pipeline()
    return TEMPLATES.TemplateResponse(
        request=request,
        name='index.html',
        context={
            'project_name': 'CloudServe Support Engine',
            'health': pipeline.health_snapshot(),
            'default_dataset': settings.ui_sample_dataset,
        },
    )


@app.get('/health')
def health() -> dict[str, Any]:
    return get_pipeline().health_snapshot()


@app.get('/metrics', response_class=PlainTextResponse)
def metrics() -> str:
    return get_pipeline().runtime_metrics.to_prometheus_text()


@app.get('/api/config')
def api_config() -> dict[str, Any]:
    settings = get_settings()
    return {
        'llm_enabled': settings.use_llm_provider,
        'llm_provider': settings.llm_provider,
        'llm_api_style': settings.llm_api_style,
        'model_name': settings.model_name,
        'sample_dataset': settings.ui_sample_dataset,
    }


@app.get('/api/samples')
def list_samples(dataset: str = 'validation', limit: int = 30) -> list[dict[str, Any]]:
    tickets = _load_samples(dataset)
    items = []
    for ticket in tickets[: max(1, min(limit, 100))]:
        items.append(
            {
                'ticket_id': ticket.get('ticket_id'),
                'channel': ticket.get('channel'),
                'subject': ticket.get('subject'),
                'body_preview': str(ticket.get('body', ''))[:180],
                'customer_tier': ticket.get('customer_tier'),
                'customer_region': ticket.get('customer_region'),
                'language_fluency': ticket.get('language_fluency'),
            }
        )
    return items


@app.get('/api/samples/{ticket_id}')
def get_sample(ticket_id: str, dataset: str = 'validation') -> dict[str, Any]:
    tickets = _load_samples(dataset)
    for ticket in tickets:
        if ticket.get('ticket_id') == ticket_id:
            return ticket
    raise HTTPException(status_code=404, detail=f'{ticket_id} not found in {dataset}')


@app.post('/api/process')
def process_ticket(ticket: TicketRequest) -> JSONResponse:
    result = get_pipeline().process_ticket(ticket.model_dump())
    return JSONResponse(result.to_dict())


@app.post('/api/process/raw')
def process_raw_ticket(payload: dict[str, Any]) -> JSONResponse:
    result = get_pipeline().process_ticket(payload)
    return JSONResponse(result.to_dict())
