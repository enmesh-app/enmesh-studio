"""Server-side transports for structured CAD decisions. Each request uses one provider."""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Any
from urllib import error, request
from urllib.parse import urlsplit

DEFAULT_MODEL = "gpt-6.2-sol"
MAX_RESPONSE = 2 * 1024 * 1024
LOOPBACK = ("localhost", "127.0.0.1", "::1")
NAMES = {"openai": "OpenAI", "openai-compatible": "OpenAI-compatible server",
         "ollama": "Ollama", "openrouter": "OpenRouter", "anthropic": "Anthropic", "gemini": "Gemini"}


class AdviserError(RuntimeError):
    """An assistant request failed before a revision was created."""


class PlanFormatError(AdviserError):
    """The provider must generate a new, complete plan before CAD can start."""


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    url: str
    key: str = field(repr=False)


def _chat_url(base: str, variable: str) -> str:
    try:
        parts = urlsplit(base)
        local = parts.scheme == "http" and parts.hostname in LOOPBACK
        if (not parts.hostname or parts.username is not None or parts.password is not None
                or parts.query or parts.fragment or parts.port == 0 or "\\" in base
                or not base.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in base)
                or not (parts.scheme == "https" or local)):
            raise ValueError
    except ValueError:
        raise AdviserError(f"Set {variable} to an HTTPS or loopback API base URL without credentials or query parameters.") from None
    return base.rstrip("/") + "/chat/completions"


def _provider() -> Provider:
    name = os.environ.get("STUDIO_AI_PROVIDER", "openai").strip().lower()
    if name not in NAMES:
        raise AdviserError("Select a supported STUDIO_AI_PROVIDER on the server.")
    prefix = name.upper().replace("-", "_")
    model = os.environ.get(prefix + "_MODEL", "").strip()
    if name == "openai":
        model = model or DEFAULT_MODEL
    if not model:
        raise AdviserError(f"Set {prefix}_MODEL on the server.")
    key = os.environ.get(prefix + "_API_KEY", "").strip()
    if not key and name not in ("ollama", "openai-compatible"):
        raise AdviserError(f"Set {prefix}_API_KEY on the server to use the assistant.")
    if key and (not key.isascii() or not key.isprintable()):
        raise AdviserError(f"Invalid {prefix}_API_KEY.")
    if name == "openai":
        url = "https://api.openai.com/v1/responses"
    elif name == "openrouter":
        url = "https://openrouter.ai/api/v1/chat/completions"
    elif name == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
    elif name == "gemini":
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", model):
            raise AdviserError("Set GEMINI_MODEL to a model ID without a path.")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    else:
        variable = prefix + "_BASE_URL"
        default = "http://127.0.0.1:11434/v1" if name == "ollama" else ""
        url = _chat_url(os.environ.get(variable, default).strip(), variable)
    return Provider(name, model, url, key)


def configure_status() -> dict[str, Any]:
    try:
        provider = _provider()
    except AdviserError as exc:
        return {"configured": False, "model": "", "message": str(exc)}
    return {"configured": True, "model": provider.model, "provider": provider.name}


def _part(provider: str, item: str | bytes) -> dict:
    if isinstance(item, str):
        if provider == "gemini":
            return {"text": item}
        return {"type": "input_text" if provider == "openai" else "text", "text": item}
    image = base64.b64encode(item).decode("ascii")
    if provider == "anthropic":
        return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image}}
    if provider == "gemini":
        return {"inlineData": {"mimeType": "image/png", "data": image}}
    url = "data:image/png;base64," + image
    if provider == "openai":
        return {"type": "input_image", "detail": "high", "image_url": url}
    return {"type": "image_url", "image_url": {"url": url}}


def _anthropic_schema(schema: Any) -> Any:
    # Claude cannot enforce fixed array lengths. Studio checks them locally.
    if isinstance(schema, list):
        return [_anthropic_schema(item) for item in schema]
    if isinstance(schema, dict):
        return {k: _anthropic_schema(v) for k, v in schema.items() if k not in ("minItems", "maxItems")}
    return schema


def _build_request(p: Provider, instructions: str, content: list[str | bytes],
                   name: str, schema: dict, limit: int) -> request.Request:
    headers = {"Content-Type": "application/json"}
    parts = [_part(p.name, item) for item in content]
    user = {"role": "user", "content": parts}
    fmt = {"name": name, "strict": True, "schema": schema}
    if p.name == "anthropic":
        headers.update({"x-api-key": p.key, "anthropic-version": "2023-06-01"})
        body = {"model": p.model, "max_tokens": limit, "system": instructions, "messages": [user],
                "output_config": {"format": {"type": "json_schema", "schema": _anthropic_schema(schema)}}}
    elif p.name == "gemini":
        headers["x-goog-api-key"] = p.key
        body = {"systemInstruction": {"parts": [{"text": instructions}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": limit, "responseMimeType": "application/json",
                                     "responseJsonSchema": schema}}
    else:
        if p.key:
            headers["Authorization"] = "Bearer " + p.key
        if p.name == "openai":
            body = {"model": p.model, "store": False, "max_output_tokens": limit,
                    "instructions": instructions, "text": {"format": {"type": "json_schema", **fmt}},
                    "input": content[0] if len(content) == 1 and isinstance(content[0], str) else [user]}
            if name == "native_design_action" and p.model == "gpt-5.4-2026-03-05":
                body["reasoning"] = {"effort": "low"}
        else:
            body = {"model": p.model, "max_tokens": limit,
                    "messages": [{"role": "system", "content": instructions}, user],
                    "response_format": {"type": "json_schema", "json_schema": fmt}}
            if name == "template_fields" and p.name in ("openai-compatible", "ollama"):
                body["temperature"] = 0
                if p.name == "openai-compatible" and os.environ.get("OPENAI_COMPATIBLE_DISABLE_THINKING") == "1":
                    body["chat_template_kwargs"] = {"enable_thinking": False}
    return request.Request(p.url, data=json.dumps(body, allow_nan=False).encode(), headers=headers)


def _response_text(provider: str, data: dict, stage: str) -> str:
    if provider == "openai":
        stop = data["status"]
        if stop == "completed":
            return next(block["text"] for item in data["output"] if item["type"] == "message"
                        for block in item["content"] if block["type"] == "output_text")
        if stop == "incomplete" and isinstance(data.get("incomplete_details"), dict):
            stop = data["incomplete_details"].get("reason")
    elif provider == "anthropic":
        stop = data["stop_reason"]
        if stop == "end_turn":
            return next(part["text"] for part in data["content"] if part["type"] == "text")
    elif provider == "gemini":
        candidate = data["candidates"][0]
        stop = candidate["finishReason"]
        if stop == "STOP":
            return "".join(part["text"] for part in candidate["content"]["parts"] if not part.get("thought"))
    else:
        choice = data["choices"][0]
        stop = choice["finish_reason"]
        if stop == "stop" and not choice["message"].get("refusal"):
            return choice["message"]["content"]
    if stop in ("length", "max_tokens", "max_output_tokens", "MAX_TOKENS"):
        raise PlanFormatError(f"The {stage} reached the response length limit.")
    raise AdviserError(f"{NAMES[provider]} did not return a complete {stage} response.")


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _ProviderProxy(request.ProxyHandler):
    """Keep local model requests on this host even without NO_PROXY."""

    def proxy_open(self, req, proxy, type):
        if urlsplit(req.full_url).hostname in LOOPBACK:
            return None
        return super().proxy_open(req, proxy, type)


_opener = request.build_opener(_NoRedirect, _ProviderProxy)


def parse_object(text: str) -> dict:
    """Never let a repeated field replace a previous suggestion silently."""
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate field")
        return result

    result = json.loads(text, object_pairs_hook=unique)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def provider_json(instructions: str, content: list[str | bytes], *, name: str, schema: dict,
                  limit: int, timeout: float, stage: str) -> dict:
    """Return a JSON object for the adviser's local, stage-specific validation."""
    provider = _provider()
    label = NAMES[provider.name]
    req = _build_request(provider, instructions, content, name, schema, limit)
    try:
        with _opener.open(req, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise PlanFormatError(f"The {stage} reached the response length limit.")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError
        result = parse_object(_response_text(provider.name, data, stage))
        if set(result) != set(schema["required"]):
            raise ValueError
        return result
    except error.HTTPError as exc:
        exc.close()
        if exc.code == 429:
            raise AdviserError(f"{label} rejected the request (429). Review the quota and rate limit.") from None
        raise AdviserError(f"{label} rejected the request (HTTP {exc.code}).") from None
    except TimeoutError:
        raise AdviserError(f"The {stage} timed out while waiting for {label}.") from None
    except (OSError, HTTPException):
        raise AdviserError(f"The {stage} could not reach {label}.") from None
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, StopIteration, RecursionError):
        raise PlanFormatError(f"{label} returned an unreadable {stage} response.") from None
