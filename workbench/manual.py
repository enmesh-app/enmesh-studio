"""Local, deterministic sketch extrusion. Only fixed commands reach SolidCraft."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from .cad_worker import SolidCraftWorker

NAME = r"[A-Za-z][A-Za-z0-9_]{0,23}"
REFERENCE = re.compile(rf"({NAME})([+-](?:[0-9]{{1,4}}(?:\.[0-9]{{1,6}})?))?")
PROFILES = {"circle": {"diameter", "gap"}, "rectangle": {"width", "height"}, "polygon": {"points"}}
COMMON = {"shape", "operation", "plane", "x", "y", "offset", "depth", "enabled"}


def _number(value: object, field: str, lower: float = -1000) -> float:
    if type(value) not in (int, float) or not lower <= value <= 1000:
        raise ValueError(f"{field} must be between {lower} and 1000 mm.")
    return round(value, 6)


def compile_design(design: dict) -> str:
    """Resolve named dimensions and optional signed offsets. Never evaluate user code."""
    if (not isinstance(design, dict) or set(design) != {"version", "name", "variables", "features"}
            or type(design["version"]) is not int or design["version"] != 1):
        raise ValueError("Provide a version 1 design.")
    name = design["name"]
    if not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 80:
        raise ValueError("Give this design a name of 1 to 80 characters.")
    variables = design["variables"]
    if not isinstance(variables, dict) or len(variables) > 24:
        raise ValueError("Use at most 24 named dimensions.")
    for key, value in variables.items():
        if not re.fullmatch(NAME, key):
            raise ValueError("Start each dimension with a letter. Use up to 24 letters, digits or underscores.")
        _number(value, key)
    features = design["features"]
    if not isinstance(features, list) or not 1 <= len(features) <= 32:
        raise ValueError("Use 1 to 32 features.")
    commands = []
    vertices = 0
    for index, feature in enumerate(features, 1):
        label = f"Feature {index}"
        if not isinstance(feature, dict) or not isinstance(feature.get("shape"), str):
            raise ValueError(f"{label} needs a profile.")
        shape = feature["shape"]
        if "hardware" in feature:
            hardware = feature["hardware"]
            if not isinstance(hardware, str) or not hardware.isprintable() or len(hardware) > 120:
                raise ValueError(f"{label} needs a valid hardware name.")
        if shape not in PROFILES or set(feature) - {"hardware"} != COMMON | PROFILES[shape]:
            raise ValueError(f"{label} has invalid fields.")
        if (feature["operation"] not in ("add", "cut") or type(feature["enabled"]) is not bool
                or feature["plane"] not in ("XY", "XZ", "YZ")):
            raise ValueError(f"{label} needs a valid operation, state and plane.")

        def resolve(value: object, field: str, lower: float = -1000) -> float:
            if isinstance(value, str):
                ref = REFERENCE.fullmatch(value)
                if not ref or ref[1] not in variables:
                    raise ValueError(f"{label} needs a number or named dimension for {field}.")
                value = variables[ref[1]] + float(ref[2] or 0)
            return _number(value, f"{label} {field}", lower)

        x, y, offset = (resolve(feature[k], k) for k in ("x", "y", "offset"))
        depth = resolve(feature["depth"], "depth", 0.01)
        if shape == "circle":
            diameter = resolve(feature["diameter"], "diameter", 0.01)
            gap = resolve(feature["gap"], "fit adjustment")
            size = _number(diameter + gap, "Adjusted diameter", 0.01)
            draw = "sketch.circle.center"
            params = {"center": [x, y], "radius": size / 2}
        elif shape == "rectangle":
            width = resolve(feature["width"], "width", 0.01)
            height = resolve(feature["height"], "height", 0.01)
            draw = "sketch.rectangle.center"
            params = {"center": [x, y], "corner": [x + width / 2, y + height / 2]}
        else:
            points = feature["points"]
            if not isinstance(points, list) or not 3 <= len(points) <= 64:
                raise ValueError(f"{label} needs 3 to 64 vertices.")
            vertices += len(points)
            if vertices > 256:
                raise ValueError("Use at most 256 vertices in a design.")
            outline = []
            for point in points:
                if not isinstance(point, list) or len(point) != 2:
                    raise ValueError(f"{label} needs two coordinates per vertex.")
                outline.append([resolve(point[0], "vertex X") + x, resolve(point[1], "vertex Y") + y])
            _simple_polygon(outline, label)
            draw, params = "sketch.line", {"points": outline, "closed": True}
        if not feature["enabled"]:
            continue
        operation = "cut" if feature["operation"] == "cut" else "join"
        if not commands:
            if operation == "cut":
                raise ValueError("The first active feature must add material.")
            operation = "new"
        commands.extend([
            {"command": "sketch.create", "params": {"plane": feature["plane"], "offset": offset,
                                                     "name": f"Profile{index}"}},
            {"command": draw, "params": params},
            {"command": "sketch.finish", "params": {}},
            {"command": "solid.extrude", "params": {"distance": depth, "operation": operation,
                                                     "name": f"{operation.title()}{index}"}},
            {"command": "inspect.center_of_mass", "params": {}},
        ])
    if not commands:
        raise ValueError("Enable a feature to build the part.")
    return json.dumps({"commands": commands}, separators=(",", ":"), allow_nan=False)


def _simple_polygon(points: list, label: str) -> None:
    """Reject zero-length edges, backtracking and nonadjacent intersections."""
    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def overlaps(a, b, c, d):
        return all(max(min(a[k], b[k]), min(c[k], d[k])) <= min(max(a[k], b[k]), max(c[k], d[k]))
                   for k in range(2))

    edges = list(zip(points, points[1:] + points[:1]))
    for i, (a, b) in enumerate(edges):
        if abs(turn(points[i-1], a, b)) < 1e-9:
            raise ValueError(f"{label} needs distinct corners. Remove repeated or straight points.")
        for j, (c, d) in enumerate(edges[:i]):
            if j == i - 1 or (j == 0 and i == len(edges) - 1):
                continue
            if overlaps(a, b, c, d) and turn(a, b, c)*turn(a, b, d) <= 0 and turn(c, d, a)*turn(c, d, b) <= 0:
                raise ValueError(f"{label} crosses itself. Move a vertex.")


class FeatureError(ValueError):
    """A local geometry diagnostic with no worker output or file paths."""


def inspect_features(design: dict, results: list) -> None:
    """A successful CLI exit alone does not mean that a cut touched the part."""
    previous = 0.0
    active = iter(results[4::5])
    for index, feature in enumerate(design["features"], 1):
        if not feature["enabled"]:
            continue
        probe = next(active)
        volume = probe.get("volume")
        if (type(volume) not in (int, float) or not math.isfinite(volume) or volume <= 0
                or probe.get("skipped") or len(probe["bodies"]) != 1):
            raise FeatureError(f"Feature {index} must leave one connected solid.")
        delta = volume - previous
        if feature["operation"] == "cut" and delta >= -1e-7:
            raise FeatureError(f"Cut {index} removes no material. Move it into the part or change its depth.")
        if feature["operation"] == "add" and delta <= 1e-7:
            raise FeatureError(f"Feature {index} adds no material. Move it or change its depth.")
        previous = volume


def build_manual(*, design: dict, output: Path, worker: SolidCraftWorker, interactive: bool = False) -> dict:
    try:
        program = compile_design(design)
    except ValueError as error:
        raise FeatureError(str(error)) from error
    report = worker.build(program, None, output, [], inspect_results=lambda rows: inspect_features(design, rows),
                          interactive=interactive)
    m = report["measurements"]
    volume = m.get("volume_mm3")
    if (m.get("solid_count") != 1 or m.get("closed") is not True or type(volume) not in (float, int)
            or not math.isfinite(volume) or volume <= 0):
        raise ValueError("Build one closed solid with positive volume.")
    return {"state": "ready", "message": "Local design ready.", "program": program,
            "program_sha256": hashlib.sha256(program.encode()).hexdigest(), "report": report}
