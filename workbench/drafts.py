"""Review a single numeric edit to a saved sketch. No client code reaches CAD."""

from copy import deepcopy
import hashlib
import hmac
import json
import math
import secrets

from .dimensions import Dimensions, number
from .manual import FeatureError, compile_design


# A restart invalidates pending reviews without a draft database or cleanup job.
_REVIEW_KEY = secrets.token_bytes(32)


def _signature(*fields: object) -> str:
    payload = json.dumps(fields, separators=(",", ":"), sort_keys=True).encode()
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


def _matches(actual: float, target: float) -> bool:
    # Include the 0.001 mm boundary despite floating-point subtraction.
    return round(abs(actual - target), 9) <= 0.001


def check_size(expected: list[float], measurements: dict) -> list[float]:
    actual = _size(measurements.get("bbox_mm"))
    if not all(_matches(a, b) for a, b in zip(expected, actual)):
        raise FeatureError("The measured size differs from the draft. Check all three dimensions.")
    return actual


def hole_centers(design: dict) -> list[dict]:
    """Use the same dimension resolver and one-based feature numbers as the sketch."""
    features = design["features"]
    dimensions = Dimensions(design["variables"], features)
    centers = []
    for index, feature in enumerate(features, 1):
        if (feature["enabled"] and feature["shape"] == "circle"
                and feature["operation"] == "cut" and "revolve" not in feature):
            center = {key: dimensions.resolve(feature[key], key) for key in ("x", "y", "offset")}
            centers.append({"feature": index, "plane": feature["plane"], **center})
    return centers


def check_constraint(design: dict, measurements: dict, constraint: dict) -> dict:
    """Verify a maker's independent target, never a field supplied by the draft."""
    if not isinstance(constraint, dict):
        raise ValueError("Choose an overall size or two hole centers.")
    target = number(constraint.get("target_mm"), "Target", 0.000001)
    if constraint.get("kind") == "overall" and set(constraint) == {"kind", "target_mm", "axis"}:
        axis = constraint["axis"]
        if axis not in ("X", "Y", "Z"):
            raise ValueError("Select the X, Y or Z axis.")
        actual = _size(measurements.get("bbox_mm"))["XYZ".index(axis)]
        label = f"Overall {axis}"
    elif constraint.get("kind") == "spacing" and set(constraint) == {"kind", "target_mm", "first", "second"}:
        first, second = constraint["first"], constraint["second"]
        holes = {item["feature"]: item for item in hole_centers(design)}
        if (type(first) is not int or type(second) is not int or first == second
                or first not in holes or second not in holes):
            raise ValueError("Select two different active circular cuts.")
        a, b = holes[first], holes[second]
        if a["plane"] != b["plane"] or a["offset"] != b["offset"]:
            raise FeatureError("Select holes on the same sketch plane and offset.")
        actual = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
        if actual == 0:
            raise FeatureError("Select two distinct hole centers.")
        label = f"Holes {first} and {second} · center spacing"
    else:
        raise ValueError("Choose an overall size or two hole centers.")
    if not _matches(actual, target):
        raise FeatureError(f"{label} is {actual:.9g} mm. The target is {target:.9g} mm. Check the draft.")
    return {"label": label, "target_mm": target, "actual_mm": round(actual, 6)}


def review_token(revision: dict, text: str, constraint: dict | None = None) -> str:
    return _signature(revision["id"], revision["source_sha256"], text, constraint)


def require_review(revision: dict, text: str, token: str, constraint: dict | None = None) -> None:
    expected = review_token(revision, text, constraint)
    if not isinstance(token, str) or not token.isascii() or not hmac.compare_digest(expected, token):
        raise ValueError("Review this draft again before you save it.")
