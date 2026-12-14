"""Optional decision models for CAD failures and visual review."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
from http.client import HTTPException
from typing import Any
from urllib import error, request
from urllib.parse import urlsplit

DEFAULT_TYPESAFE_BASE_URL = "https://api.typesafe.ai"
DEFAULT_TYPESAFE_MODEL = "jev-latest"
PASS_RISK_MAX = 0.20
REPAIR_CHOICE_MIN_PROB = 0.65

VISUAL_GATE_QUESTIONS: dict[str, Any] = {
    "matches_request": {
        "type": "noul",
        "instructions": "Does the 3D CAD model in `candidate_render` match what the maker asked for in `request`?",
        "criteria": {
            "true": "The silhouette, main subject, and defining features in `candidate_render` match `request`.",
            "false": "The render shows a different subject, a generic block, or misses the intent of `request`.",
        },
    },
    "missing_defining_feature": {
        "type": "noul",
        "instructions": "Does `candidate_render` omit a key defining feature or leave parts visibly disconnected?",
        "criteria": {
            "true": "A required feature, opening, or attachment from `request` is missing, malformed, or detached.",
            "false": "All visible defining features appear present and cleanly joined.",
        },
    },
    "preserves_parent": {
        "type": "noul",
        "instructions": "Does `candidate_render` keep unrelated features of `selected_parent_render` intact while applying the edit?",
        "criteria": {
            "true": "Existing parent geometry outside the requested edit remains intact.",
            "false": "Unrelated parent features were removed, distorted, or replaced unexpectedly.",
        },
    },
    "repair_scope": {
        "type": "choice",
        "instructions": "If `candidate_render` fails to match `request`, which repair scope is needed?",
        "criteria": {
            "local_fix": "Adjusting one feature, proportion, or attachment fixes the problem while keeping the rest of the model.",
            "recompose": "The overall silhouette or arrangement of parts must be rebuilt from scratch.",
        },
    },
}


class TypeSafeGateError(RuntimeError):
    """Raised when a TypeSafe request fails or returns invalid data."""


def _validate_base_url(raw: str) -> str:
    value = raw.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        raise TypeSafeGateError("Invalid TYPESAFE_BASE_URL.") from None
    loopback = parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
    if (
        not (parsed.scheme == "https" or loopback)
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise TypeSafeGateError("TYPESAFE_BASE_URL must be an HTTPS or loopback origin with no path.")
    return value


def gate_status() -> dict[str, Any]:
    """Return opt-in status and validated endpoint configuration for the TypeSafe gate."""
    api_key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    raw_flag = os.environ.get("ENMESH_TYPESAFE_VISUAL_GATE", "").strip().lower()
    base_url = _validate_base_url(os.environ.get("TYPESAFE_BASE_URL") or DEFAULT_TYPESAFE_BASE_URL)
    model = (os.environ.get("TYPESAFE_MODEL") or DEFAULT_TYPESAFE_MODEL).strip() or DEFAULT_TYPESAFE_MODEL
    configured = bool(api_key)
    enabled = configured and raw_flag in ("1", "true", "yes")
    return {
        "enabled": enabled,
        "configured": configured,
        "model": model,
        "base_url": base_url,
    }


def _bounded_turns(conversation: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    turns: list[dict[str, str]] = []
    for turn in (conversation or [])[-6:]:
        if isinstance(turn, dict) and turn.get("role") in ("user", "assistant"):
            content = turn.get("content")
            if isinstance(content, str) and content.strip():
                turns.append({"role": turn["role"], "content": content.strip()[:500]})
    return turns


def build_visual_gate_request(
    request_text: str,
    conversation: list[dict[str, Any]] | None,
    parent_brief: str | None,
    candidate_png: bytes,
    parent_png: bytes | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Build one bundled multimodal `/v1/systemone` request and HTTP headers."""
    if not isinstance(candidate_png, (bytes, bytearray)) or not candidate_png:
        raise TypeSafeGateError("Candidate render PNG bytes are required for visual gating.")

    assets: dict[str, Any] = {
        "candidate_sheet": {
            "type": "image",
            "format": "png",
            "data_base64": base64.b64encode(candidate_png).decode("ascii"),
        }
    }
    state: dict[str, Any] = {
        "request": str(request_text or "")[:2000],
        "recent_conversation": _bounded_turns(conversation),
        "candidate_render": "candidate_sheet",
    }
    questions: dict[str, Any] = {
        "matches_request": VISUAL_GATE_QUESTIONS["matches_request"],
        "missing_defining_feature": VISUAL_GATE_QUESTIONS["missing_defining_feature"],
        "repair_scope": VISUAL_GATE_QUESTIONS["repair_scope"],
    }

    if parent_png:
        assets["parent_sheet"] = {
            "type": "image",
            "format": "png",
            "data_base64": base64.b64encode(parent_png).decode("ascii"),
        }
        state["selected_parent_render"] = "parent_sheet"
        if isinstance(parent_brief, str) and parent_brief.strip():
            state["selected_parent_brief"] = parent_brief.strip()[:1000]
        questions["preserves_parent"] = VISUAL_GATE_QUESTIONS["preserves_parent"]

    payload = {
        "model": (model or DEFAULT_TYPESAFE_MODEL).strip() or DEFAULT_TYPESAFE_MODEL,
        "state": state,
        "assets": assets,
        "questions": questions,
    }
    token = (api_key if api_key is not None else os.environ.get("TYPESAFE_API_KEY", "")).strip()
    headers = {
        "Content-Type": "application/json",
        "TypeSafe-Danger-Zone-Images": "true",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return payload, headers


def _read_noul(answers: dict[str, Any], name: str) -> float:
    item = answers.get(name)
    if not isinstance(item, dict) or item.get("type") != "noul":
        raise TypeSafeGateError(f"TypeSafe response missed Noul answer '{name}'.")
    val = item.get("noul")
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise TypeSafeGateError(f"TypeSafe Noul '{name}' is not a finite number.")
    prob = float(val)
    if not 0.0 <= prob <= 1.0:
        raise TypeSafeGateError(f"TypeSafe Noul '{name}' is out of [0, 1] bounds.")
    return prob


def _read_choice(answers: dict[str, Any], name: str, allowed: tuple[str, ...]) -> tuple[str, float]:
    item = answers.get(name)
    if not isinstance(item, dict) or item.get("type") != "choice":
        raise TypeSafeGateError(f"TypeSafe response missed Choice answer '{name}'.")
    chosen = item.get("choice")
    probs = item.get("probabilities")
    if chosen not in allowed or not isinstance(probs, dict):
        raise TypeSafeGateError(f"TypeSafe Choice '{name}' returned invalid option data.")
    raw_prob = probs.get(chosen)
    if isinstance(raw_prob, bool) or not isinstance(raw_prob, (int, float)) or not 0 <= raw_prob <= 1:
        raise TypeSafeGateError(f"TypeSafe Choice '{name}' returned invalid probability.")
    return chosen, float(raw_prob)


def evaluate_visual_gate_answers(answers: dict[str, Any], *, has_parent: bool = False) -> dict[str, Any]:
    """Compute risk score and pass/escalate routing from TypeSafe answers."""
    if not isinstance(answers, dict):
        raise TypeSafeGateError("TypeSafe response contained invalid answers.")

    matches = _read_noul(answers, "matches_request")
    missing = _read_noul(answers, "missing_defining_feature")
    parent_loss = (1.0 - _read_noul(answers, "preserves_parent")) if has_parent else 0.0
    risk = max(1.0 - matches, missing, parent_loss)

    choice, choice_prob = _read_choice(answers, "repair_scope", ("local_fix", "recompose"))
    suggested_repair: str | None = None
    if choice_prob >= REPAIR_CHOICE_MIN_PROB:
        suggested_repair = "local" if choice == "local_fix" else "recompose"

    if risk <= PASS_RISK_MAX:
        return {
            "action": "pass",
            "passed": True,
            "repair": "none",
            "risk": round(risk, 4),
            "observation": "Visual gate passed against the request.",
            "suggested_repair": None,
        }

    return {
        "action": "escalate",
        "passed": False,
        "repair": None,
        "risk": round(risk, 4),
        "observation": "Escalated to frontier visual reviewer.",
        "suggested_repair": suggested_repair,
    }


def _redact_payload(payload: dict[str, Any], raw_assets: dict[str, bytes]) -> dict[str, Any]:
    redacted_assets = {
        key: {
            "type": "image",
            "format": "png",
            "sha256": hashlib.sha256(blob).hexdigest(),
            "size_bytes": len(blob),
        }
        for key, blob in raw_assets.items()
    }
    return {
        "model": payload["model"],
        "state": payload["state"],
        "assets": redacted_assets,
        "questions": payload["questions"],
    }


def screen_candidate(
    context: dict[str, Any],
    candidate_png: bytes,
    parent_png: bytes | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Send a preview to TypeSafe to decide whether another review is necessary."""
    status = gate_status()
    if not status["configured"]:
        raise TypeSafeGateError("Set TYPESAFE_API_KEY on the server to use the visual gate.")

    payload, headers = build_visual_gate_request(
        request_text=context.get("request", ""),
        conversation=context.get("conversation"),
        parent_brief=context.get("parent_brief"),
        candidate_png=candidate_png,
        parent_png=parent_png,
        model=status["model"],
    )
    raw_assets: dict[str, bytes] = {"candidate_sheet": candidate_png}
    if parent_png:
        raw_assets["parent_sheet"] = parent_png
    redacted_payload = _redact_payload(payload, raw_assets)

    data = _post(status["base_url"], payload, headers, timeout)
    decision = evaluate_visual_gate_answers(data.get("answers"), has_parent=bool(parent_png))
    return {
        **decision,
        "model": data.get("model") or status["model"],
        "request_payload": redacted_payload,
    }


# Only these fixed labels can leave Studio. Never forward a command, log, or model name.
KERNEL_TERMS = frozenset({
    "body", "bodies", "shell", "solid", "separate", "open", "empty", "compound",
    "wire", "contour", "intersecting", "closed", "planar", "loop", "curve",
    "edge", "blend", "radius", "tangent", "bevel", "spine", "offset",
    "argument", "reference", "missing", "undefined", "invalid", "index", "range",
})
FAILURE_CATEGORIES = {
    "connectivity": "solid connectivity",
    "sketch": "sketch geometry",
    "edge": "fillet or chamfer",
    "script": "CAD script",
    "unknown": "CAD command",
}


def classify_failure(terms: set[str]) -> str | None:
    """Ask the decision model about fixed diagnostic labels only with separate operator consent."""
    labels = sorted(KERNEL_TERMS.intersection(terms))
    enabled = os.environ.get("ENMESH_TYPESAFE_FAILURE_CLASSIFIER", "").strip().lower()
    token = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not labels or enabled not in ("1", "true", "yes") or not token:
        return None
    status = gate_status()
    payload = {
        "model": status["model"],
        "state": {"terms": labels},
        "questions": {"failure": {
            "type": "choice",
            "instructions": "Which SolidCraft failure do the unordered terms indicate? Choose unknown if ambiguous.",
            "criteria": {
                "connectivity": "The operation left separate bodies, an open shell, or an empty solid.",
                "sketch": "A contour, wire, or sketch constraint is invalid.",
                "edge": "A fillet or chamfer failed on an edge.",
                "script": "An argument or reference is invalid.",
                "unknown": "The cause is unclear or belongs to another category.",
            },
        }},
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    logging.getLogger(__name__).info("TypeSafe CAD classification request: %s", json.dumps(payload))
    data = _post(status["base_url"], payload, headers, 5.0)
    answers = data.get("answers")
    if not isinstance(answers, dict):
        raise TypeSafeGateError("TypeSafe returned invalid answers.")
    choice, probability = _read_choice(answers, "failure", tuple(FAILURE_CATEGORIES))
    return FAILURE_CATEGORIES[choice] if probability >= REPAIR_CHOICE_MIN_PROB else None


def _post(base_url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
    endpoint = f"{base_url}/v1/systemone"
    req = request.Request(
        endpoint,
        data=json.dumps(payload, allow_nan=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout) as response:
            data = json.load(response)
    except error.HTTPError as exc:
        exc.close()
        if exc.code == 429:
            raise TypeSafeGateError("TypeSafe rejected the request (429). Check the rate limit.") from None
        raise TypeSafeGateError(f"TypeSafe rejected the request (HTTP {exc.code}).") from None
    except TimeoutError:
        raise TypeSafeGateError("TypeSafe request timed out.") from None
    except (OSError, HTTPException):
        raise TypeSafeGateError("TypeSafe could not reach the configured service.") from None
    except (ValueError, TypeError):
        raise TypeSafeGateError("TypeSafe returned an unreadable response.") from None

    if not isinstance(data, dict):
        raise TypeSafeGateError("TypeSafe returned an invalid response body.")
    return data
