"""Minimal OpenAI-compatible chat client for the extraction stage.

The service is deliberately narrow: one JSON-object completion, explicit
timeouts, and errors that never carry the API key or the raw endpoint.

DeepSeek specifics handled here:

* thinking mode is on by default and would ignore ``temperature`` and inflate
  cost, so the request disables it unless the operator opts in;
* JSON mode requires the word "json" in the prompt and a sensible
  ``max_tokens``, otherwise truncated output comes back as blank content;
* unparseable content is replaced with spaces, so one retry is worth doing.
"""

import json
import re

import httpx

from app.config import Settings


class ModelUnavailable(RuntimeError):
    """The endpoint could not be reached or refused the request."""


class ModelOutputError(RuntimeError):
    """The model answered, but not with the JSON contract we asked for."""


_FENCE = re.compile(r"```(?:json)?", re.IGNORECASE)
_JSON_ESCAPE_TOKEN = re.compile(r'\\(["\\/bfnrt]|u[0-9a-fA-F]{4})|\\')
THINKING = {
    "auto": None,
    "enabled": {"type": "enabled"},
    "disabled": {"type": "disabled"},
}


def _repair_invalid_json_escapes(raw: str) -> str:
    # Match valid JSON escapes (including \\) atomically so the second
    # backslash of an already-escaped \\lim is never double-escaped.
    return _JSON_ESCAPE_TOKEN.sub(
        lambda match: match.group(0) if match.group(1) is not None else r"\\",
        raw,
    )


def _loads_relaxed(raw: str):
    try:
        return json.loads(raw, strict=False)
    except json.JSONDecodeError:
        # LaTeX commands like \lim, \dfrac, \sin, \alpha contain backslashes
        # that models frequently leave unescaped inside JSON strings.
        repaired = _repair_invalid_json_escapes(raw)
        return json.loads(repaired, strict=False)


def parse_json_object(content: str) -> dict:
    """Accept a bare object, a fenced block, or an object embedded in prose.

    ``strict=False`` is deliberate: models quote source text verbatim and often
    emit a raw newline or tab inside a JSON string, which strict JSON forbids but
    which parses cleanly once tolerated. The alternative is losing a whole chunk.
    """
    text = (content or "").strip()
    if not text:
        raise ModelOutputError("模型返回了空正文")
    if text.startswith("```"):
        text = _FENCE.sub("", text).strip()
    try:
        value = _loads_relaxed(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ModelOutputError("模型没有返回 JSON 对象") from None
        try:
            value = _loads_relaxed(text[start : end + 1])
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
        self.max_tokens = settings.llm_max_tokens
        self.thinking = THINKING.get(settings.llm_thinking.strip().lower(), None)

    def payload(self, system: str, user: str) -> dict:
        body: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.thinking is not None:
            body["thinking"] = self.thinking
        return body

    def complete_json(self, system: str, user: str) -> dict:
        body = self.payload(system, user)
        last: Exception | None = None
        for attempt in range(2):
            content = self._post(body)
            try:
                return parse_json_object(content)
            except ModelOutputError as exc:
                last = exc
                if attempt == 0:
                    body = self.payload(
                        system,
                        user + "\n\n再次强调：只输出一个 json 对象，不要空格或解释。",
                    )
        raise last or ModelOutputError("模型没有返回可解析的 JSON")

    def _post(self, body: dict) -> str:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.endpoint,
                    json=body,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
        except httpx.HTTPError as exc:
            raise ModelUnavailable(f"无法连接模型服务（{type(exc).__name__}）") from exc
        if response.status_code >= 400:
            raise ModelUnavailable(self._error(response))
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelOutputError("模型响应缺少正文") from exc
        if not isinstance(content, str) or not content.strip():
            raise ModelOutputError("模型返回了空正文")
        return content

    @staticmethod
    def _error(response: httpx.Response) -> str:
        """Keep provider diagnostics short and free of the request body."""
        detail = ""
        try:
            payload = response.json()
            detail = str(payload.get("error", {}).get("message", ""))[:160]
        except ValueError:
            detail = (response.text or "")[:160]
        suffix = f"：{detail}" if detail else ""
        return f"模型服务返回 HTTP {response.status_code}{suffix}"
