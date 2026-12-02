from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider request fails."""


@dataclass(frozen=True)
class LLMProviderConfig:
    provider: str
    api_style: str
    api_key: str
    model: str
    base_url: str
    timeout_seconds: float
    temperature: float
    max_tokens: int
    cache_enabled: bool
    cache_dir: Path


class LLMProvider:
    def __init__(self, config: LLMProviderConfig) -> None:
        self.config = config

    def generate_text(self, system_prompt: str, user_prompt: str, *, temperature: float | None = None) -> str:
        payload = self._build_payload(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=self.config.temperature if temperature is None else temperature,
            json_mode=False,
        )
        response = self._request_json(payload)
        return self._extract_text(response)

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        payload = self._build_payload(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.0,
            json_mode=True,
        )
        response = self._request_json(payload)
        text = self._extract_text(response)
        return self._extract_json_object(text)

    def _build_payload(self, *, system_prompt: str, user_prompt: str, temperature: float, json_mode: bool) -> dict[str, Any]:
        if self._resolved_api_style() == 'responses':
            text_config: dict[str, Any] = {}
            if json_mode:
                text_config['format'] = {'type': 'json_object'}
            payload: dict[str, Any] = {
                'model': self.config.model,
                'input': [
                    {'role': 'system', 'content': [{'type': 'input_text', 'text': system_prompt}]},
                    {'role': 'user', 'content': [{'type': 'input_text', 'text': user_prompt}]},
                ],
                'temperature': temperature,
                'max_output_tokens': self.config.max_tokens,
            }
            if text_config:
                payload['text'] = text_config
            return payload

        payload = {
            'model': self.config.model,
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt},
            ],
            'temperature': temperature,
            'max_tokens': self.config.max_tokens,
        }
        if json_mode:
            payload['response_format'] = {'type': 'json_object'}
        return payload

    def _resolved_api_style(self) -> str:
        if self.config.api_style != 'auto':
            return self.config.api_style
        return 'chat_completions' if self.config.provider == 'groq' else 'responses'

    def _endpoint_url(self) -> str:
        base = self.config.base_url.rstrip('/')
        if self._resolved_api_style() == 'responses':
            return f'{base}/responses'
        return f'{base}/chat/completions'

    def _request_json(self, payload: dict[str, Any]) -> dict[str, Any]:
        cache_key = hashlib.sha256(
            json.dumps(
                {
                    'provider': self.config.provider,
                    'style': self._resolved_api_style(),
                    'model': self.config.model,
                    'payload': payload,
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode('utf-8')
        ).hexdigest()
        cache_path = self.config.cache_dir / f'{cache_key}.json'
        if self.config.cache_enabled and cache_path.exists():
            return json.loads(cache_path.read_text(encoding='utf-8'))

        body = json.dumps(payload).encode('utf-8')
        request = urllib.request.Request(
            self._endpoint_url(),
            data=body,
            headers={
                'Authorization': f'Bearer {self.config.api_key}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
            method='POST',
        )

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                    parsed = json.loads(response.read().decode('utf-8'))
                    if self.config.cache_enabled:
                        cache_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding='utf-8')
                    return parsed
            except urllib.error.HTTPError as exc:
                details = exc.read().decode('utf-8', errors='replace')
                if exc.code in {429, 500, 502, 503, 504} and attempt < 2:
                    time.sleep(1.2 * (attempt + 1))
                    last_error = exc
                    continue
                raise LLMProviderError(f'HTTP {exc.code} from {self.config.provider}: {details}') from exc
            except urllib.error.URLError as exc:
                if attempt < 2:
                    time.sleep(1.2 * (attempt + 1))
                    last_error = exc
                    continue
                raise LLMProviderError(f'Network error from {self.config.provider}: {exc}') from exc
            except TimeoutError as exc:
                if attempt < 2:
                    time.sleep(1.2 * (attempt + 1))
                    last_error = exc
                    continue
                raise LLMProviderError(f'Timeout from {self.config.provider}: {exc}') from exc

        raise LLMProviderError(f'Provider request failed after retries: {last_error}')

    def _extract_text(self, payload: dict[str, Any]) -> str:
        style = self._resolved_api_style()
        if style == 'responses':
            if isinstance(payload.get('output_text'), str) and payload['output_text'].strip():
                return payload['output_text'].strip()
            texts: list[str] = []
            for item in payload.get('output', []):
                for content in item.get('content', []):
                    if isinstance(content, dict) and content.get('type') in {'output_text', 'text'}:
                        if content.get('text'):
                            texts.append(str(content['text']))
            if texts:
                return '\n'.join(texts).strip()
        else:
            choices = payload.get('choices') or []
            if choices:
                message = choices[0].get('message') or {}
                content = message.get('content')
                if isinstance(content, str):
                    return content.strip()
                if isinstance(content, list):
                    parts = []
                    for item in content:
                        if isinstance(item, dict) and item.get('type') in {'text', 'output_text'} and item.get('text'):
                            parts.append(str(item['text']))
                    if parts:
                        return '\n'.join(parts).strip()
        raise LLMProviderError(f'No text content returned by {self.config.provider}: {payload}')

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any]:
        text = text.strip()
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1 and end > start:
            snippet = text[start : end + 1]
            parsed = json.loads(snippet)
            if isinstance(parsed, dict):
                return parsed
        raise LLMProviderError(f'Provider returned non-JSON text: {text[:500]}')


class NullLLMProvider:
    def generate_text(self, system_prompt: str, user_prompt: str, *, temperature: float | None = None) -> str:
        raise LLMProviderError('LLM provider is disabled.')

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        raise LLMProviderError('LLM provider is disabled.')


def create_llm_provider(settings: Any) -> LLMProvider | None:
    if not settings.use_llm_provider or not settings.llm_api_key:
        return None

    base_url = settings.llm_base_url
    if not base_url:
        base_url = 'https://api.groq.com/openai/v1' if settings.llm_provider == 'groq' else 'https://api.openai.com/v1'

    config = LLMProviderConfig(
        provider=settings.llm_provider,
        api_style=settings.llm_api_style,
        api_key=settings.llm_api_key,
        model=settings.model_name,
        base_url=base_url,
        timeout_seconds=settings.llm_timeout_seconds,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        cache_enabled=settings.llm_cache_enabled,
        cache_dir=settings.llm_cache_dir,
    )
    return LLMProvider(config)
