"""Versioned mechanical sketches. The same definitions drive the editor and CAD checks."""

import math

from .dimensions import number


def _box(width, height, depth, *, operation="add", offset=0, y=0):
    return dict(shape="rectangle", operation=operation, plane="XY", enabled=True,
                width=width, height=height, depth=depth, x=0, y=y, offset=offset)


def _circle(diameter, depth, x=0, y=0, *, operation="cut", offset=0, **extra):
    return dict(shape="circle", operation=operation, plane="XY", enabled=True, gap=0,
                diameter=diameter, depth=depth, x=x, y=y, offset=offset, **extra)


# Keep these feature numbers and expressions stable for saved revisions.
_CORNERS = [(x, y) for x in ("-SpacingX/2", "SpacingX/2") for y in ("-SpacingY/2", "SpacingY/2")]
_POSITIONS = ["front left", "back left", "front right", "back right"]
_WIDTH, _DEPTH = "SpacingX+2*Margin", "SpacingY+2*Margin"
_DIAMETER = "Spacing+2*Margin"

TEMPLATES = {
    "window-v1": {
        "name": "Window plate",
        "hint": "Four counterbores surround a centered opening. Measure the margin from each hole center to the edge.",
        "inputs": {
            "SpacingX": ("Spacing X", 64), "SpacingY": ("Spacing Y", 28),
            "Margin": ("Edge margin", 8), "Thickness": ("Thickness", 6),
            "WindowX": ("Opening X", 28), "WindowY": ("Opening Y", 16),
            "Hole": ("Hole Ø", 4), "Seat": ("Seat Ø", 8), "Recess": ("Seat depth", 2),
        },
        "size": [_WIDTH, _DEPTH, "Thickness"],
        "labels": ["Plate", "Opening", *["Hole · " + side for side in _POSITIONS]],
        "features": [
            _box(_WIDTH, _DEPTH, "Thickness"),
            _box("WindowX", "WindowY", "Thickness", operation="cut"),
            *[_circle("Hole", "Thickness", x, y, seat="Seat", recess="Recess") for x, y in _CORNERS],
        ],
    },
    "flange-v1": {
        "name": "Stepped flange",
        "hint": "Spacing runs between opposite bolt holes. The edge margin extends from each center to the rim.",
        "inputs": {
            "Spacing": ("Bolt spacing", 46), "Margin": ("Edge margin", 7),
            "Hub": ("Hub Ø", 28), "Bore": ("Bore Ø", 12), "Hole": ("Bolt hole Ø", 5),
            "Base": ("Base height", 5), "Rise": ("Hub rise", 10),
        },
        "size": [_DIAMETER, _DIAMETER, "Base+Rise"],
        "labels": ["Base", "Hub", "Center bore", "Bolt · back", "Bolt · front", "Bolt · right", "Bolt · left"],
        "features": [
            _circle(_DIAMETER, "Base", operation="add"),
            _circle("Hub", "Rise", operation="add", offset="Base"),
            _circle("Bore", "Base+Rise"),
            *[_circle("Hole", "Base", x, y) for x, y in
              [(0, "Spacing/2"), (0, "-Spacing/2"), ("Spacing/2", 0), ("-Spacing/2", 0)]],
        ],
    },
    "tray-v1": {
        "name": "Cable tray",
        "hint": "Four posts rise from the floor. The margin runs from each post center to the outside wall. Holes stop at the floor.",
        "inputs": {
            "SpacingX": ("Spacing X", 66), "SpacingY": ("Spacing Y", 34),
            "Margin": ("Edge margin", 9), "Height": ("Height", 20),
            "Wall": ("Wall", 3), "Floor": ("Floor", 2),
            "Post": ("Post Ø", 8), "Bore": ("Hole Ø", 3), "Rise": ("Post rise", 6),
            "NotchX": ("Notch width", 14), "NotchZ": ("Notch depth", 10),
        },
        "size": [_WIDTH, _DEPTH, "Height"],
        "labels": ["Body", "Cavity", "Cable notch", *["Post · " + side for side in _POSITIONS],
                   *["Hole · " + side for side in _POSITIONS]],
        "features": [
            _box(_WIDTH, _DEPTH, "Height"),
            _box(_WIDTH + "-2*Wall", _DEPTH + "-2*Wall", "Height-Floor", operation="cut", offset="Floor"),
            _box("NotchX", "Wall+2", "NotchZ", operation="cut", offset="Height-NotchZ",
                 y="(Wall-SpacingY-2*Margin)/2"),
            *[_circle("Post", "Rise", x, y, operation="add", offset="Floor") for x, y in _CORNERS],
            *[_circle("Bore", "Rise", x, y, offset="Floor") for x, y in _CORNERS],
        ],
    },
}


def validate_template(design: dict) -> None:
    """Check design intent before any CAD work, including external draft review."""
    key = design["template"]
    spec = TEMPLATES.get(key) if isinstance(key, str) else None
    values = design["variables"]
    if not spec or "base" in design or design["features"] != spec["features"]:
        raise ValueError("Load a supported template or customize the sketch before changing features.")
    if not isinstance(values, dict) or values.keys() != spec["inputs"].keys():
        raise ValueError("Provide all and only the dimensions for this template.")
    v = {k: number(values[k], label, 0.01) for k, (label, _) in spec["inputs"].items()}
    margin = v["Margin"]
    if key == "flange-v1":
        if v["Bore"] >= v["Hub"]:
            raise ValueError("Make the bore smaller than the hub.")
        if margin * 2 <= v["Hole"] or v["Spacing"] <= v["Hub"] + v["Hole"]:
            raise ValueError("Increase the edge margin or bolt spacing to clear the rim and hub.")
        if v["Spacing"] <= math.sqrt(2) * v["Hole"]:
            raise ValueError("Increase the bolt spacing to separate adjacent holes.")
        return

    x, y = v["SpacingX"], v["SpacingY"]
    if key == "window-v1":
        if v["Seat"] <= v["Hole"] or v["Recess"] >= v["Thickness"]:
            raise ValueError("Make the seat wider than the hole and shallower than the plate.")
        if min(x, y, 2 * margin) <= v["Seat"]:
            raise ValueError("Increase the spacing or edge margin to clear the counterbores.")
        if v["WindowX"] >= x + 2 * margin or v["WindowY"] >= y + 2 * margin:
            raise ValueError("Keep the opening inside the plate.")
        # Compare twice the distance from the opening to a hole center with the seat diameter.
        if math.hypot(max(0, x - v["WindowX"]), max(0, y - v["WindowY"])) <= v["Seat"]:
            raise ValueError("Reduce the opening or increase the spacing to clear the counterbores.")
    elif key == "tray-v1":
        if v["Bore"] >= v["Post"]:
            raise ValueError("Make the hole smaller than the post.")
        if min(x, y, 2 * (margin - v["Wall"])) <= v["Post"]:
            raise ValueError("Increase the post spacing or edge margin to clear the walls and other posts.")
        if v["Floor"] + v["Rise"] > v["Height"]:
            raise ValueError("Keep the posts at or below the rim. Reduce the floor thickness or post rise.")
        if v["NotchZ"] > v["Height"] - v["Floor"] or v["NotchX"] >= x + 2 * (margin - v["Wall"]):
            raise ValueError("Keep the notch between the side walls and above the floor.")
