"""Local, deterministic sketch extrusion. Only fixed commands reach SolidCraft."""

from __future__ import annotations

import hashlib
import json
import math
import re
import tempfile
from pathlib import Path

from .cad_worker import SolidCraftWorker
from .cad_worker.solidcraft import MAX_COMMANDS

from .dimensions import Dimensions, number as _number
from .mechanical import validate_template

PROFILES = {"circle": {"diameter", "gap"}, "rectangle": {"width", "height"}, "polygon": {"points"}}
COMMON = {"shape", "operation", "plane", "x", "y", "offset", "depth", "enabled"}


def compile_design(design: dict) -> str:
    """Resolve named dimensions and optional signed offsets. Never evaluate user code."""
    if (not isinstance(design, dict)
            or set(design) - {"variant", "base", "template"} != {"version", "name", "variables", "features"}
            or type(design["version"]) is not int or design["version"] != 1):
        raise ValueError("Provide a version 1 design.")
    if "template" in design:
        validate_template(design)
    name = design["name"]
    if not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 80:
        raise ValueError("Give this design a name of 1 to 80 characters.")
    if "variant" in design:
        variant = design["variant"]
        if not isinstance(variant, str) or not variant.strip() or not variant.isprintable() or len(variant) > 60:
            raise ValueError("Give the variant a name of 1 to 60 characters.")
    prefix = ""
    if "base" in design:
        base = design["base"]
        if (not isinstance(base, dict) or set(base) != {"project", "revision", "sha256"}
                or any(not isinstance(base[k], str) or not re.fullmatch(pattern, base[k])
                       for k, pattern in (("project", r"[0-9a-f]{32}"), ("revision", r"[0-9a-f]{32}"),
                                          ("sha256", r"[0-9a-f]{64}")))):
            raise ValueError("Choose a valid source revision.")
        prefix = "Edit" + base["sha256"][:12]
    features = design["features"]
    if not isinstance(features, list) or not 1 <= len(features) <= 32:
        raise ValueError("Use 1 to 32 features.")
    dimensions = Dimensions(design["variables"], features)
    commands = [{"command": "inspect.center_of_mass", "params": {}}] if prefix else []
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
        if "basis" in feature and feature["basis"] != "measured":
            raise ValueError("Choose estimated or measured dimensions.")
        optional = {"hardware", "ref", "revolve", "basis"}
        if shape == "rectangle":
            optional.update(("edge", "corner", "wall"))
        if shape == "circle" and feature.get("operation") == "cut":
            optional.update(("seat", "recess"))
        if shape not in PROFILES or set(feature) - optional != COMMON | PROFILES[shape]:
            raise ValueError(f"{label} has invalid fields.")
        if (feature["operation"] not in ("add", "cut") or type(feature["enabled"]) is not bool
                or feature["plane"] not in ("XY", "XZ", "YZ")):
            raise ValueError(f"{label} needs a valid operation, state and plane.")

        def resolve(value: object, field: str, lower: float = -1000) -> float:
            return dimensions.resolve(value, f"{label} {field}", lower)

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
        if prefix and ("corner" in feature or "wall" in feature):
            raise ValueError("Use corner finishes and shells on a new part.")
        extras = []
        if "edge" in feature or "corner" in feature:
            edge = feature.get("edge")
            if edge not in ("fillet", "chamfer") or index != 1 or feature["plane"] != "XY":
                raise ValueError("Apply corner finishes to the first XY rectangle.")
            size = resolve(feature.get("corner"), "corner", 0.01)
            if size * 2 >= min(width, height):
                raise ValueError("Use a corner size smaller than half the shortest side.")
            picks = [[x + i*width/2, y + j*height/2, offset + depth/2] for i in (-1, 1) for j in (-1, 1)]
            extras.append({"command": "solid." + edge,
                           "params": {"edges": picks, "radius" if edge == "fillet" else "distance": size}})
        if "wall" in feature:
            wall = resolve(feature["wall"], "wall", 0.01)
            if index != 1 or feature["plane"] != "XY" or wall >= min(width/2, height/2, depth):
                raise ValueError("Use a thinner wall on the first XY rectangle.")
            extras.append({"command": "solid.shell", "params": {"faces": [[x, y, offset+depth]], "thickness": wall}})
        if "seat" in feature or "recess" in feature:
            seat = resolve(feature.get("seat"), "counterbore diameter", 0.01)
            recess = resolve(feature.get("recess"), "counterbore depth", 0.01)
            if seat <= size or recess >= depth:
                raise ValueError(f"{label} needs a wider, shallower counterbore than the hole.")
            extras.extend([
                {"command": "inspect.center_of_mass", "params": {}},
                {"command": "sketch.create", "params": {"plane": feature["plane"], "offset": offset+depth-recess}},
                {"command": "sketch.circle.center", "params": {"center": [x, y], "radius": seat/2}},
                {"command": "sketch.finish", "params": {}},
                {"command": "solid.extrude", "params": {"distance": recess, "operation": "cut"}},
            ])
        if not feature["enabled"]:
            continue
        operation = "cut" if feature["operation"] == "cut" else "join"
        if not commands:
            if operation == "cut":
                raise ValueError("The first active feature must add material.")
            operation = "new"
        solid = {"operation": operation, "name": f"{prefix}{operation.title()}{index}"}
        if "revolve" in feature:
            axis = feature["revolve"]
            if axis not in ("x", "y") or extras or offset != 0:
                raise ValueError("Revolve a plain profile on a plane with zero offset around x or y.")
            solid.update(axis={"type": "sketch_axis", "axis": axis}, angle=360)
            tool = "solid.revolve"
        else:
            solid.update(distance=depth)
            tool = "solid.extrude"
        commands.extend([
            {"command": "sketch.create", "params": {"plane": feature["plane"], "offset": offset,
                                                     "name": f"{prefix}Profile{index}"}},
            {"command": draw, "params": params},
            {"command": "sketch.finish", "params": {}},
            {"command": tool, "params": solid},
            *extras,
            {"command": "inspect.center_of_mass", "params": {}},
        ])
    if len(commands) <= 1:
        raise ValueError("Enable a feature to build the part.")
    if len(commands) > MAX_COMMANDS:
        raise ValueError(f"This design needs {len(commands)} commands. Reduce the pattern or counterbores to fit {MAX_COMMANDS}.")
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
    program = json.loads(compile_design(design))["commands"]
    active = (row for cmd, row in zip(program, results) if cmd["command"] == "inspect.center_of_mass")
    if "base" in design:
        source = next(active)
        previous = source.get("volume")
        if (type(previous) not in (int, float) or not math.isfinite(previous) or previous <= 0
                or source.get("skipped") or len(source.get("bodies", [])) != 1):
            raise FeatureError("Choose one connected solid as the source.")
    for index, feature in enumerate(design["features"], 1):
        if not feature["enabled"]:
            continue
        if "seat" in feature:
            hole = next(active)
            if (not 0 < hole.get("volume", 0) < previous or hole.get("skipped") or len(hole.get("bodies", [])) != 1):
                raise FeatureError(f"Hole {index} must cut one connected solid.")
            previous = hole["volume"]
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


def build_manual(*, design: dict, output: Path, worker: SolidCraftWorker, interactive: bool = False,
                 base: bytes | None = None) -> dict:
    try:
        program = compile_design(design)
    except ValueError as error:
        raise FeatureError(str(error)) from error
    with tempfile.TemporaryDirectory(prefix="studio-base-") as temp:
        parent = None
        if "base" in design:
            if not base or hashlib.sha256(base).hexdigest() != design["base"]["sha256"]:
                raise FeatureError("Restore the original revision before you edit this variant.")
            parent = Path(temp) / "base.sc"
            parent.write_bytes(base)
        report = worker.build(program, parent, output, [], inspect_results=lambda rows: inspect_features(design, rows),
                              interactive=interactive)
    m = report["measurements"]
    volume = m.get("volume_mm3")
    if (m.get("solid_count") != 1 or m.get("closed") is not True or type(volume) not in (float, int)
            or not math.isfinite(volume) or volume <= 0):
        raise ValueError("Build one closed solid with positive volume.")
    return {"state": "ready", "message": "Local design ready.", "program": program,
            "program_sha256": hashlib.sha256(program.encode()).hexdigest(), "report": report}
