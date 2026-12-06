"""Create editable SolidCraft designs from bounded dimensions."""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path
from typing import Any

from .cad_worker import CadWorkerError, SolidCraftWorker

DIMENSIONS = ("length_mm", "width_mm", "thickness_mm", "hole_diameter_mm", "hole_spacing_mm")
CUP_DIMENSIONS = ("outer_diameter_mm", "height_mm", "wall_thickness_mm", "base_thickness_mm")


class DesignError(ValueError):
    """The requested dimensions cannot produce a supported solid."""


def validate_parameters(params: dict[str, Any]) -> dict[str, float | int | str]:
    """Return canonical dimensions in millimeters after checking printable geometry."""
    if isinstance(params, dict) and params.get("shape") == "cup":
        if set(params) != set(CUP_DIMENSIONS) | {"shape"}:
            raise DesignError("Cup parameters need the four supported dimensions.")
        values: dict[str, float | int | str] = {"shape": "cup"}
        for key in CUP_DIMENSIONS:
            raw = params[key]
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
                raise DesignError(f"{key} must be a finite number.")
            values[key] = float(raw)
        diameter, height, wall, base = (values[key] for key in CUP_DIMENSIONS)
        if not (5 <= diameter <= 300 and 5 <= height <= 300 and 1 <= wall <= 50
                and 1 <= base < height and 2 * wall <= diameter - 4):
            raise DesignError("Use a diameter and height of 5–300 mm, walls of 1–50 mm, and a floor of at least 1 mm below the rim. Leave an inner diameter of at least 4 mm.")
        return values
    if not isinstance(params, dict) or set(params) != set(DIMENSIONS) | {"hole_count"}:
        raise DesignError("Plate parameters must contain the six supported fields.")
    values = {}
    for key in DIMENSIONS:
        raw = params[key]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
            raise DesignError(f"{key} must be a finite number.")
        values[key] = float(raw)
    count = params["hole_count"]
    if isinstance(count, bool) or not isinstance(count, int) or count not in (0, 2):
        raise DesignError("hole_count must be 0 or 2.")
    values["hole_count"] = count
    length, width, thickness = (values[key] for key in DIMENSIONS[:3])
    if not (5 <= length <= 300 and 5 <= width <= 300 and 1 <= thickness <= 50):
        raise DesignError("Plate dimensions must be 5–300 mm long and wide, and 1–50 mm thick.")
    diameter = values["hole_diameter_mm"]
    spacing = values["hole_spacing_mm"]
    if count == 0:
        if diameter != 0 or spacing != 0:
            raise DesignError("A plate without holes requires zero hole diameter and spacing.")
    else:
        if diameter < 1 or spacing <= 0:
            raise DesignError("Two holes require a diameter of at least 1 mm and positive spacing.")
        if spacing - diameter < 2:
            raise DesignError("Leave at least 2 mm of material between holes.")
        if (length - spacing - diameter) / 2 < 2 or (width - diameter) / 2 < 2:
            raise DesignError("Leave at least 2 mm of material around each hole.")
    return values


def plate_commands(values: dict[str, Any]) -> dict[str, Any]:
    length = values["length_mm"]
    width = values["width_mm"]
    thickness = values["thickness_mm"]
    count = values["hole_count"]
    commands: list[dict[str, Any]] = [
        {"command": "parameters.add", "params": {"name": "L", "expression": f"{length:g} mm"}},
        {"command": "parameters.add", "params": {"name": "W", "expression": f"{width:g} mm"}},
        {"command": "parameters.add", "params": {"name": "T", "expression": f"{thickness:g} mm"}},
        {"command": "sketch.create", "params": {"plane": "XY", "name": "PlateOutline"}},
        {"command": "sketch.draw.dimensioned", "params": {
            "command": "sketch.rectangle.center",
            "params": {"center": [round(length / 2, 4), round(width / 2, 4)], "corner": [round(length, 4), round(width, 4)]},
            "dimensions": {"width": "L", "height": "W"},
        }},
        {"command": "sketch.finish", "params": {}},
        {"command": "solid.extrude", "params": {"distance": "T", "name": "PlateThickness"}},
    ]
    if count == 2:
        diameter = values["hole_diameter_mm"]
        spacing = values["hole_spacing_mm"]
        commands.extend([
            {"command": "parameters.add", "params": {"name": "D", "expression": f"{diameter:g} mm"}},
            {"command": "parameters.add", "params": {"name": "S", "expression": f"{spacing:g} mm"}},
            {"command": "solid.hole", "params": {"position": ["(L - S) / 2", "W / 2", "T"], "diameter": "D", "name": "HoleLeft"}},
            {"command": "solid.hole", "params": {"position": ["(L + S) / 2", "W / 2", "T"], "diameter": "D", "name": "HoleRight"}},
        ])
    return {"commands": commands}


def cup_commands(values: dict[str, Any]) -> dict[str, Any]:
    diameter = values["outer_diameter_mm"]
    height = values["height_mm"]
    wall = values["wall_thickness_mm"]
    base = values["base_thickness_mm"]
    commands: list[dict[str, Any]] = [
        {"command": "parameters.add", "params": {"name": "OD", "expression": f"{diameter:g} mm"}},
        {"command": "parameters.add", "params": {"name": "H", "expression": f"{height:g} mm"}},
        {"command": "parameters.add", "params": {"name": "wall", "expression": f"{wall:g} mm"}},
        {"command": "parameters.add", "params": {"name": "base", "expression": f"{base:g} mm"}},
        {"command": "sketch.create", "params": {"plane": "XY", "name": "OuterProfile"}},
        {"command": "sketch.draw.dimensioned", "params": {
            "command": "sketch.circle.center",
            "params": {"center": [0, 0], "radius": round(diameter / 2, 4)},
            "dimensions": {"diameter": "OD"},
        }},
        {"command": "sketch.finish", "params": {}},
        {"command": "solid.extrude", "params": {"distance": "H", "name": "OverallHeight"}},
        {"command": "sketch.create", "params": {"plane": "XY", "offset": "base", "name": "CavityProfile"}},
        {"command": "sketch.draw.dimensioned", "params": {
            "command": "sketch.circle.center",
            "params": {"center": [0, 0], "radius": round((diameter - 2 * wall) / 2, 4)},
            "dimensions": {"diameter": "OD - 2 * wall"},
        }},
        {"command": "sketch.finish", "params": {}},
        {"command": "solid.extrude", "params": {"distance": "H - base", "operation": "cut", "name": "OpenCavity"}},
    ]
    return {"commands": commands}


def build_revision(folder: Path, params: dict[str, Any], *, solidcraft: str | None = None) -> dict[str, Any]:
    """Write model.sc (plus model.step and model.stl) and return verified dimensions."""
    values = validate_parameters(params)
    is_cup = values.get("shape") == "cup"
    script = cup_commands(values) if is_cup else plate_commands(values)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "model.sc"
    if target.exists():
        raise DesignError("This revision already has a model.sc document.")
    worker = SolidCraftWorker.from_env(solidcraft)
    with tempfile.TemporaryDirectory(prefix="design-", dir=folder) as temporary:
        out = Path(temporary)
        try:
            report = worker.build(json.dumps(script), None, out, [])
        except CadWorkerError as error:
            raise DesignError(f"SolidCraft could not build the design: {error}") from error
        staged = out / "model.sc"
        measurements = report.get("measurements", {})
        if not staged.is_file() or not staged.stat().st_size or measurements.get("solid_count") != 1:
            raise DesignError("SolidCraft did not produce a valid solid.")
        staged.replace(target)
        for companion in ("model.stl", "model.step"):
            src = out / companion
            if src.is_file():
                src.replace(folder / companion)
        volume = float(measurements["volume_mm3"])
        if is_cup:
            inner_diameter = round(float(values["outer_diameter_mm"]) - 2 * float(values["wall_thickness_mm"]), 4)
            inner_depth = round(float(values["height_mm"]) - float(values["base_thickness_mm"]), 4)
            return {
                "valid_solid": True,
                "shape": "cup",
                "outer_diameter_mm": values["outer_diameter_mm"],
                "height_mm": values["height_mm"],
                "wall_thickness_mm": values["wall_thickness_mm"],
                "base_thickness_mm": values["base_thickness_mm"],
                "inner_diameter_mm": inner_diameter,
                "inner_depth_mm": inner_depth,
                "volume_mm3": volume,
            }
        length = float(values["length_mm"])
        width = float(values["width_mm"])
        spacing = float(values["hole_spacing_mm"])
        centers = (
            [[round((length - spacing) / 2, 4), round(width / 2, 4)],
             [round((length + spacing) / 2, 4), round(width / 2, 4)]]
            if values["hole_count"] == 2
            else []
        )
        return {
            "valid_solid": True,
            "length_mm": length,
            "width_mm": width,
            "thickness_mm": float(values["thickness_mm"]),
            "hole_count": int(values["hole_count"]),
            "hole_diameter_mm": float(values["hole_diameter_mm"]),
            "hole_spacing_mm": spacing,
            "centers_mm": centers,
            "volume_mm3": volume,
        }
