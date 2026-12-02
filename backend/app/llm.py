"""Minimal OpenAI-compatible chat client for the extraction stage.

The service is deliberately narrow: one JSON-object completion, explicit
timeouts, and errors that never carry the API key or the raw endpoint.
"""

import json
import re

import httpx

from app.config import Settings


class ModelUnavailable(RuntimeError):
    """The endpoint could not be reached or refused the request."""


class ModelOutputError(RuntimeError):
    """The model answered, but not with the JSON contract we asked for."""


_FENCE = re.compile(r"```(?:json)?|```", re.IGNORECASE)


def parse_json_object(content: str) -> dict:
    """Accept a bare object, a fenced block, or an object embedded in prose."""
    text = content.strip()
    if text.startswith("```"):
        text = _FENCE.sub("", text).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ModelOutputError("模型没有返回 JSON 对象") from None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ModelOutputError("模型返回的 JSON 无法解析") from exc
    if not isinstance(value, dict):
        raise ModelOutputError("模型返回的 JSON 不是对象")
    return value


class ChatModel:
    def __init__(self, settings: Settings):
        self.endpoint = settings.llm_base_url.rstrip("/") + "/chat/completions"
        self.api_key = settings.llm_api_key.get_secret_value()
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout_seconds
        self.json_mode = settings.llm_json_mode

    def complete_json(self, system: str, user: str) -> dict:
        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
            "stream": False,
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.endpoint,
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
        except httpx.HTTPError as exc:
            raise ModelUnavailable(f"无法连接模型服务（{type(exc).__name__}）") from exc
        if response.status_code >= 400:
            raise ModelUnavailable(f"模型服务返回 HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelOutputError("模型响应缺少正文") from exc
        if not isinstance(content, str) or not content.strip():
            raise ModelOutputError("模型返回了空正文")
        return parse_json_object(content)
