"""Geometric checks on SolidCraft STL meshes and parameter/feature metadata.

Probe checks measure material and bounded void intervals on a specified axis
line by intersecting rays with the closed STL surface. The probe and its
interval endpoints are retained as a witness so an unrelated feature cannot
silently satisfy a request.
"""

from __future__ import annotations

import math
import re

AXES = {"x": 0, "y": 1, "z": 2, "width": 0, "depth": 1, "height": 2}
EPSILON = 1e-5
_JITTER_OFFSETS = (
    (0.0, 0.0),
    (1.37e-6, 2.19e-6),
    (-1.73e-6, 1.11e-6),
    (2.71e-6, -1.93e-6),
    (-2.29e-6, -1.41e-6),
    (3.13e-6, 1.79e-6),
    (-1.17e-6, -3.07e-6),
)


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _ray_crossings(triangles: list[tuple], axis: int, ou: float, ov: float) -> tuple[list[float], bool]:
    u_axis, v_axis = (idx for idx in (0, 1, 2) if idx != axis)
    crossings: list[float] = []
    grazed = False
    for a, b, c in triangles:
        au, av = a[u_axis], a[v_axis]
        bu, bv = b[u_axis], b[v_axis]
        cu, cv = c[u_axis], c[v_axis]
        det = (bu - au) * (cv - av) - (bv - av) * (cu - au)
        if abs(det) <= 1e-12:
            continue
        w0 = ((bu - ou) * (cv - ov) - (bv - ov) * (cu - ou)) / det
        w1 = ((cu - ou) * (av - ov) - (cv - ov) * (au - ou)) / det
        w2 = 1.0 - w0 - w1
        smallest = min(w0, w1, w2)
        if smallest < -1e-9:
            continue
        if smallest <= 1e-8:
            grazed = True
        crossings.append(w0 * a[axis] + w1 * b[axis] + w2 * c[axis])
    crossings.sort()
    return crossings, grazed


def _material_intervals(triangles: list[tuple], axis: int, origin: list[float]) -> list[tuple[float, float]]:
    """Intersect an axis-aligned line through `origin` with a closed triangle mesh."""
    u_axis, v_axis = (idx for idx in (0, 1, 2) if idx != axis)
    base_u, base_v = float(origin[u_axis]), float(origin[v_axis])
    chosen: list[float] | None = None
    fallback: list[float] = []
    for du, dv in _JITTER_OFFSETS:
        crossings, grazed = _ray_crossings(triangles, axis, base_u + du, base_v + dv)
        if len(crossings) % 2 == 0:
            fallback = crossings
            if not grazed:
                chosen = crossings
                break
    values = chosen if chosen is not None else fallback
    if len(values) % 2 != 0:
        raise ValueError("Probe line did not produce paired surface crossings")
    intervals: list[tuple[float, float]] = []
    for index in range(0, len(values), 2):
        low, high = values[index], values[index + 1]
        if high - low > EPSILON:
            intervals.append((low, high))
    merged: list[tuple[float, float]] = []
    for low, high in intervals:
        if merged and low <= merged[-1][1] + EPSILON:
            merged[-1] = (merged[-1][0], max(high, merged[-1][1]))
        else:
            merged.append((low, high))
    return merged


def _contributing_feature(name: object, axis: int, parameters: list[dict] | None,
                          features: list[dict] | None) -> tuple[float, float, str, str]:
    """Resolve a named parameter or feature bounding interval."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,99}", name):
        raise ValueError("A contributing feature requires its parameter or feature name")
    for item in features or ():
        if not isinstance(item, dict) or item.get("name") != name:
            continue
        bmin, bmax = item.get("bbox_min"), item.get("bbox_max")
        if (isinstance(bmin, (list, tuple)) and isinstance(bmax, (list, tuple))
                and len(bmin) == 3 and len(bmax) == 3
                and _finite_number(bmin[axis]) and _finite_number(bmax[axis])):
            return (float(bmin[axis]), float(bmax[axis]),
                    str(item.get("name")), str(item.get("type", "SolidCraftFeature")))
    for param in parameters or ():
        if not isinstance(param, dict) or param.get("name") != name:
            continue
        val = param.get("value")
        if _finite_number(val) and float(val) >= 0:
            return 0.0, float(val), str(param["name"]), "Parameter"
    raise ValueError("Named feature does not contribute to the final solid")


def check_dimensions(
    bbox_min: list[float] | tuple[float, float, float],
    bbox_max: list[float] | tuple[float, float, float],
    triangles: list[tuple],
    requests: list[dict],
    *,
    parameters: list[dict] | None = None,
    features: list[dict] | None = None,
) -> list[dict]:
    """Return per-request measurements and geometric witnesses in millimeters."""
    answer = []
    lower = (float(bbox_min[0]), float(bbox_min[1]), float(bbox_min[2]))
    upper = (float(bbox_max[0]), float(bbox_max[1]), float(bbox_max[2]))
    for item in requests:
        name = str(item.get("name", "dimension"))[:100]
        kind, axis_name = item.get("kind"), item.get("axis")
        axis = AXES.get(axis_name)
        result: dict = {"name": name, "kind": kind, "axis": axis_name, "unit": "mm", "passed": False}
        try:
            target, tolerance = item["target_mm"], item["tolerance_mm"]
            if (kind not in ("extent", "feature_extent", "material_span", "void_span") or axis is None
                    or not _finite_number(target) or target < 0
                    or not _finite_number(tolerance) or not 0 < tolerance <= 5):
                raise ValueError("Invalid measurement request")
            result.update({"target_mm": target, "tolerance_mm": tolerance})
            if kind in ("extent", "feature_extent"):
                if kind == "feature_extent":
                    low, high, obj_name, obj_type = _contributing_feature(
                        item.get("feature_name"), axis, parameters, features
                    )
                    scope = "contributing_feature"
                    witness = {"type": "bounding_box", "scope": scope,
                               "object_name": obj_name, "object_type": obj_type,
                               "from_mm": low, "to_mm": high}
                    result["feature_name"] = obj_name
                else:
                    low, high = lower[axis], upper[axis]
                    scope = "final_solid"
                    witness = {"type": "bounding_box", "scope": scope,
                               "from_mm": low, "to_mm": high}
                measured = high - low
            else:
                origin, anchor = item.get("origin_mm"), item.get("anchor_mm")
                if (not isinstance(origin, list) or len(origin) != 3
                        or not all(_finite_number(n) for n in origin)
                        or not _finite_number(anchor)):
                    raise ValueError("Probe requires a finite origin and anchor")
                intervals = _material_intervals(triangles, axis, origin)
                if kind == "material_span":
                    matches = [(lo, hi) for lo, hi in intervals if lo + EPSILON < anchor < hi - EPSILON]
                else:
                    matches = [(left[1], right[0]) for left, right in zip(intervals, intervals[1:])
                               if left[1] + EPSILON < anchor < right[0] - EPSILON]
                if len(matches) != 1:
                    raise ValueError("Probe anchor does not identify the requested material or bounded void")
                low, high = matches[0]
                measured = high - low
                witness = {"type": "axis_line", "origin_mm": origin, "anchor_mm": anchor,
                           "scope": "final_solid",
                           "from_mm": low, "to_mm": high,
                           "material_intervals_mm": [[lo, hi] for lo, hi in intervals]}
                scope = "final_solid"
            result.update({"scope": scope, "measured_mm": round(measured, 4), "witness": witness,
                           "passed": abs(measured - target) <= tolerance})
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            result["reason"] = str(exc)[:160]
        answer.append(result)
    return answer
