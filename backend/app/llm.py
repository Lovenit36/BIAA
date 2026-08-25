from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import httpx

from .config import Settings


logger = logging.getLogger(__name__)


class LLMRequestError(RuntimeError):
    """A safe, actionable LLM error that never includes credentials."""


class LLMClient:
    """Resilient OpenAI-compatible client that also supports Ollama's /v1 API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def available(self) -> bool:
        return self.settings.llm_enabled

    def _url(self, path: str = "chat/completions") -> str:
        base = self.settings.llm_base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base if path == "chat/completions" else base.rsplit("/chat/completions", 1)[0] + f"/{path}"
        if base.endswith("/v1"):
            return f"{base}/{path}"
        return f"{base}/v1/{path}"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"
        return headers

    @staticmethod
    def _safe_error(response: httpx.Response) -> str:
        request_id = response.headers.get("x-request-id")
        detail = ""
        try:
            body = response.json()
            error = body.get("error", body) if isinstance(body, dict) else body
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("detail") or "")
            else:
                detail = str(error)
        except Exception:
            detail = response.text
        detail = re.sub(r"sk-[A-Za-z0-9_-]+", "[redacted]", detail).strip()[:500]
        suffix = f" Request ID: {request_id}." if request_id else ""
        return f"LLM request failed ({response.status_code}): {detail or response.reason_phrase}.{suffix}".strip()

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        retries = max(0, min(self.settings.llm_max_retries, 5))
        last_error: Exception | None = None
        timeout = httpx.Timeout(self.settings.llm_timeout_seconds, connect=min(15, self.settings.llm_timeout_seconds))
        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(self._url(), headers=self._headers(), json=payload)
                if response.is_success:
                    data = response.json()
                    if not isinstance(data, dict):
                        raise LLMRequestError("LLM returned an invalid response object")
                    return data
                error = LLMRequestError(self._safe_error(response))
                if response.status_code not in {408, 409, 429, 500, 502, 503, 504} or attempt >= retries:
                    raise error
                last_error = error
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = LLMRequestError(f"LLM connection failed: {type(exc).__name__}")
                if attempt >= retries:
                    raise last_error from exc
            await asyncio.sleep(0.35 * (2**attempt))
        raise last_error or LLMRequestError("LLM request failed")

    def _payload(
        self,
        system: str,
        user: str,
        *,
        temperature: float | None,
        json_mode: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        model = self.settings.llm_model.casefold()
        if model.startswith(("gpt-5", "o1", "o3", "o4")):
            payload["reasoning_effort"] = self.settings.llm_reasoning_effort
        elif temperature is not None:
            payload["temperature"] = temperature
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def complete(self, system: str, user: str, *, temperature: float | None = 0.1) -> str:
        if not self.available:
            raise LLMRequestError("LLM is not configured")
        data = await self._post(self._payload(system, user, temperature=temperature, json_mode=False))
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError("LLM response did not contain assistant text") from exc
        if isinstance(content, list):
            content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        value = str(content or "").strip()
        if not value:
            raise LLMRequestError("LLM returned an empty answer")
        return value

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        if not self.available:
            raise LLMRequestError("LLM is not configured")
        try:
            data = await self._post(self._payload(system, user, temperature=0, json_mode=True))
            content = data["choices"][0]["message"]["content"]
        except LLMRequestError as exc:
            if "response_format" not in str(exc) and "json" not in str(exc).casefold():
                raise
            content = await self.complete(system + " Return one JSON object only.", user, temperature=0)
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError("LLM JSON response did not contain assistant text") from exc
        if isinstance(content, list):
            content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        content = str(content or "").strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.DOTALL)
        start, end = content.find("{"), content.rfind("}")
        candidate = fenced.group(1) if fenced else content[start : end + 1]
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise LLMRequestError(f"LLM returned invalid JSON: {exc.msg}") from exc
        if not isinstance(parsed, dict):
            raise LLMRequestError("LLM response was not a JSON object")
        return parsed

    async def check(self) -> tuple[bool, str]:
        if not self.available:
            return False, "Not configured"
        try:
            async with httpx.AsyncClient(timeout=min(self.settings.llm_timeout_seconds, 20)) as client:
                response = await client.get(
                    self._url(f"models/{self.settings.llm_model}"),
                    headers=self._headers(),
                )
            if response.is_success:
                return True, f"Model {self.settings.llm_model} is available"
            return False, self._safe_error(response)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("LLM dependency check failed: %s", type(exc).__name__)
            return False, f"Connection failed: {type(exc).__name__}"
