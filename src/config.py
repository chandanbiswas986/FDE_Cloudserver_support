from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip())


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {'1', 'true', 'yes', 'on'}


def _resolve_path(project_root: Path, raw_value: str, default_relative: str) -> Path:
    value = raw_value.strip() if raw_value else default_relative
    path = Path(value)
    if path.is_absolute():
        return path
    return (project_root / path).resolve()


@dataclass(frozen=True)
class Settings:
    project_root: Path
    data_dir: Path
    storage_dir: Path
    decision_db_path: Path
    development_tickets_path: Path
    validation_tickets_path: Path
    documentation_path: Path
    ground_truth_path: Path
    route_threshold: float | None
    route_target_auto_rate: float
    retrieval_top_k: int
    retrieval_min_score: float
    kill_switch: bool
    force_provider_error: bool
    use_llm_provider: bool
    model_name: str
    llm_provider: str
    llm_api_style: str
    llm_api_key: str | None
    llm_base_url: str | None
    llm_timeout_seconds: float
    llm_temperature: float
    llm_max_tokens: int
    llm_enable_classification: bool
    llm_enable_generation: bool
    llm_cache_enabled: bool
    llm_cache_dir: Path
    ui_sample_dataset: str

    @classmethod
    def from_env(cls, project_root: Path | None = None, overrides: dict | None = None) -> 'Settings':
        root = (project_root or Path(__file__).resolve().parent.parent).resolve()
        _load_env_file(root / '.env')

        data_dir = _resolve_path(root, os.getenv('SUPPORT_AI_DATA_DIR', './data'), './data')
        storage_dir = _resolve_path(root, os.getenv('SUPPORT_AI_STORAGE_DIR', './storage'), './storage')
        decision_db_path = _resolve_path(root, os.getenv('SUPPORT_AI_DECISION_DB', './storage/decisions.sqlite3'), './storage/decisions.sqlite3')
        llm_cache_dir = _resolve_path(root, os.getenv('SUPPORT_AI_LLM_CACHE_DIR', './storage/llm_cache'), './storage/llm_cache')

        threshold_raw = os.getenv('SUPPORT_AI_ROUTE_THRESHOLD')
        route_threshold = float(threshold_raw) if threshold_raw not in {None, ''} else None

        llm_provider = os.getenv('SUPPORT_AI_LLM_PROVIDER', 'groq').strip().lower()
        llm_api_key = (
            os.getenv('SUPPORT_AI_LLM_API_KEY')
            or os.getenv('GROQ_API_KEY')
            or os.getenv('OPENAI_API_KEY')
            or os.getenv('OPENROUTER_API_KEY')
        )
        llm_model = os.getenv('SUPPORT_AI_LLM_MODEL') or os.getenv('MODEL_NAME') or 'llama-3.3-70b-versatile'

        settings = cls(
            project_root=root,
            data_dir=data_dir,
            storage_dir=storage_dir,
            decision_db_path=decision_db_path,
            development_tickets_path=data_dir / 'development_tickets.json',
            validation_tickets_path=data_dir / 'validation_tickets.json',
            documentation_path=data_dir / 'documentation.json',
            ground_truth_path=data_dir / 'ground_truth_responses.json',
            route_threshold=route_threshold,
            route_target_auto_rate=float(os.getenv('SUPPORT_AI_ROUTE_TARGET_AUTO_RATE', '0.65')),
            retrieval_top_k=int(os.getenv('SUPPORT_AI_RETRIEVAL_TOP_K', '4')),
            retrieval_min_score=float(os.getenv('SUPPORT_AI_RETRIEVAL_MIN_SCORE', '0.08')),
            kill_switch=_as_bool(os.getenv('SUPPORT_AI_KILL_SWITCH'), False),
            force_provider_error=_as_bool(os.getenv('SUPPORT_AI_FORCE_PROVIDER_ERROR'), False),
            use_llm_provider=_as_bool(os.getenv('SUPPORT_AI_USE_LLM_PROVIDER'), False),
            model_name=llm_model,
            llm_provider=llm_provider,
            llm_api_style=os.getenv('SUPPORT_AI_LLM_API_STYLE', 'auto').strip().lower(),
            llm_api_key=llm_api_key,
            llm_base_url=os.getenv('SUPPORT_AI_LLM_BASE_URL'),
            llm_timeout_seconds=float(os.getenv('SUPPORT_AI_LLM_TIMEOUT_SECONDS', '60')),
            llm_temperature=float(os.getenv('SUPPORT_AI_LLM_TEMPERATURE', '0.2')),
            llm_max_tokens=int(os.getenv('SUPPORT_AI_LLM_MAX_TOKENS', '1000')),
            llm_enable_classification=_as_bool(os.getenv('SUPPORT_AI_LLM_ENABLE_CLASSIFICATION'), True),
            llm_enable_generation=_as_bool(os.getenv('SUPPORT_AI_LLM_ENABLE_GENERATION'), True),
            llm_cache_enabled=_as_bool(os.getenv('SUPPORT_AI_LLM_CACHE_ENABLED'), True),
            llm_cache_dir=llm_cache_dir,
            ui_sample_dataset=os.getenv('SUPPORT_AI_UI_SAMPLE_DATASET', 'validation').strip().lower(),
        )
        if overrides:
            settings = replace(settings, **overrides)
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        settings.decision_db_path.parent.mkdir(parents=True, exist_ok=True)
        settings.llm_cache_dir.mkdir(parents=True, exist_ok=True)
        return settings
