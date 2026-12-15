"""Review a single numeric edit to a saved sketch. No client code reaches CAD."""

from copy import deepcopy
import hashlib
import hmac
import json
import secrets

from .dimensions import number
from .manual import FeatureError, compile_design


# A restart invalidates pending reviews without a draft database or cleanup job.
_REVIEW_KEY = secrets.token_bytes(32)


def _signature(*fields: object) -> str:
    payload = json.dumps(fields, separators=(",", ":")).encode()
    return hmac.digest(_REVIEW_KEY, payload, "sha256").hex()


def _unique(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def _size(values: object) -> list[float]:
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("Give the overall X, Y and Z sizes in millimeters.")
    return [number(n, "Overall size", 0.000001) for n in values]


def _dimension(revision: dict, name: str) -> float:
    variables = revision.get("manual", {}).get("variables", {})
    if not isinstance(name, str) or type(variables.get(name)) not in (int, float):
        raise ValueError("Choose a numeric dimension from a saved sketch.")
    return number(variables[name], "Dimension")


def _reference(revision: dict, name: str) -> str:
    return hashlib.sha256(f"{revision['id']}:{name}".encode()).hexdigest()[:16]


def draft_prompt(revision: dict, name: str) -> str:
    amount = _dimension(revision, name)
    size = _size(revision["measurements"].get("bbox_mm"))
    sample = {"ref": _reference(revision, name), "dimension": name, "value_mm": amount, "size_mm": size}
    return ("Propose one dimension change. Use no tools. Return only one JSON object. "
            "Keep ref and dimension. Update value_mm and the expected overall X, Y and Z sizes in size_mm. "
            "All values are in millimeters. If the effect is unclear, ask me instead of guessing. "
            "Current values: " + json.dumps(sample))


def parse_draft(revision: dict, text: str) -> tuple[dict, dict]:
    if not isinstance(text, str) or not 1 <= len(text) <= 1024:
        raise ValueError("Paste one JSON draft of up to 1024 characters.")
    try:
        draft = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Paste the JSON object without code fences or repeated fields.") from exc
    if not isinstance(draft, dict) or set(draft) != {"ref", "dimension", "value_mm", "size_mm"}:
        raise ValueError("Use only ref, dimension, value_mm and size_mm.")
    name = draft["dimension"]
    original = _dimension(revision, name)
    if draft["ref"] != _reference(revision, name):
        raise ValueError("This draft belongs to another revision or dimension. Copy a new prompt.")
    value = number(draft["value_mm"], "Dimension")
    if value == original:
        raise ValueError("The draft leaves this dimension unchanged.")
    design = deepcopy(revision["manual"])
    design["variables"][name] = value
    if compile_design(design) == compile_design(revision["manual"]):
        raise ValueError("This dimension does not change an active feature.")
    return design, {"dimension": name, "before_mm": original, "value_mm": value,
                    "size_mm": _size(draft["size_mm"])}


def check_size(expected: list[float], measurements: dict) -> list[float]:
    actual = _size(measurements.get("bbox_mm"))
    if any(abs(a - b) > 0.001 for a, b in zip(expected, actual)):
        raise FeatureError("The measured size differs from the draft. Check all three dimensions.")
    return actual


def review_token(revision: dict, text: str) -> str:
    return _signature(revision["id"], revision["source_sha256"], text)


def require_review(revision: dict, text: str, token: str) -> None:
    if not isinstance(token, str) or not token.isascii() or not hmac.compare_digest(review_token(revision, text), token):
        raise ValueError("Review this draft again before you save it.")
