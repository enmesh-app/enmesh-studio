"""Isolated SolidCraft (solidcore) CAD runner and artifact validator."""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from workbench.visual_views import RenderBudgetExceeded, _triangles, studio_preview

from .measurements import check_dimensions

MAX_DOCUMENT = 32 * 1024 * 1024
MAX_MEASUREMENT_FACETS = 675_000
MAX_PROGRAM = 64 * 1024
MAX_REPLY = 96 * 1024 * 1024
MAX_REQUEST = 45 * 1024 * 1024
MAX_COMMANDS = 256
COMMAND_TIMEOUT = 90
PREVIEW_TIMEOUT = 3
VERSION_TIMEOUT = 20

SUPPORTED_DOCUMENT_SUFFIXES = frozenset((".sc", ".step", ".stp"))
COMMAND_NAME_RE = re.compile(r"^[a-z][a-z0-9_.]{1,63}\Z")
FORBIDDEN_PREFIXES = (
    "file.",
    "app.",
    "window.",
    "ui.",
    "plugin.",
    "shell.",
    "system.",
    "os.",
    "mcp.",
)


class CadWorkerError(RuntimeError):
    """A bounded worker failure suitable for a maker-facing diagnostic."""


class CadWorkerTimeout(CadWorkerError):
    """A CAD operation exceeded its time limit."""


def _sanitize_error(text: str) -> str:
    cleaned = re.sub(r"(?<![A-Za-z0-9])/(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+", "<path>", text)
    cleaned = re.sub(r"[A-Za-z]:\\[^\s,;:]+", "<path>", cleaned)
    cleaned = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "<secret>", cleaned)
    cleaned = re.sub(r"enm_[A-Za-z0-9_-]{8,}", "<secret>", cleaned)
    return " ".join(cleaned.split())[:400]


class CadStepError(CadWorkerError):
    """Keep the failed operation separate from its human-readable diagnostic."""

    def __init__(self, command: str, error: str, step: int | None):
        self.command = command
        self.error = error
        self.step = step
        location = f" at step {step}" if step else ""
        prefix = f"CAD build failed{location} ({command})"
        super().__init__(f"{prefix}: {error}" if error else prefix)

    @classmethod
    def from_detail(cls, detail: dict[str, Any]) -> CadWorkerError:
        command, message, step = (detail.get(key) for key in ("command", "error", "step"))
        message = _sanitize_error(message) if isinstance(message, str) else ""
        if not isinstance(command, str) or not COMMAND_NAME_RE.fullmatch(command):
            return CadWorkerError(f"CAD build failed: {message}" if message else "CAD build failed")
        if type(step) is not int or not 1 <= step <= MAX_COMMANDS:
            step = None
        return cls(command, message, step)


def _clean_env() -> dict[str, str]:
    blocked = ("KEY", "SECRET", "TOKEN", "PASSWORD")
    return {
        key: value
        for key, value in os.environ.items()
        if not any(part in key.upper() for part in blocked)
    }


def resolve_solidcraft_command(configured: str | None = None) -> list[str]:
    """Resolve the SolidCraft CLI binary or uvx runner without shell expansion."""
    spec = configured if configured is not None else os.environ.get("STUDIO_SOLIDCRAFT_BIN")
    if isinstance(spec, str) and spec.strip():
        try:
            parts = shlex.split(spec.strip())
        except ValueError as error:
            raise CadWorkerError("Configured SolidCraft command could not be parsed.") from error
        if not parts:
            raise CadWorkerError("Configured SolidCraft command is empty.")
        binary = Path(parts[0]).expanduser()
        if binary.is_file() and os.access(binary, os.X_OK):
            return [str(binary), *parts[1:]]
        found = shutil.which(parts[0])
        if found:
            return [found, *parts[1:]]
        raise CadWorkerError("Configured SolidCraft CLI executable is unavailable.")

    for name in ("solidcraft-cli", "solidcraft"):
        found = shutil.which(name)
        if found:
            return [found]

    home = Path.home()
    for base in (home / "Library" / "Caches" / "solidcraft" / "cli",
                 home / ".cache" / "solidcraft" / "cli"):
        if base.is_dir():
            candidates = sorted(
                (p for p in base.glob("*/solidcraft-cli") if p.is_file() and os.access(p, os.X_OK)),
                reverse=True,
            )
            if candidates:
                return [str(candidates[0])]

    uvx = shutil.which("uvx")
    if uvx:
        return [uvx, "solidcraft"]

    raise CadWorkerError(
        "SolidCraft CLI is unavailable. Install solidcraft-cli or uvx, or set STUDIO_SOLIDCRAFT_BIN."
    )


def validate_program_json(program: str) -> dict[str, Any]:
    """Verify a SolidCraft JSON command script contains only safe CAD commands."""
    if not isinstance(program, str):
        raise CadWorkerError("CAD program must be a JSON string.")
    encoded = program.encode("utf-8")
    if not 2 <= len(encoded) <= MAX_PROGRAM:
        raise CadWorkerError("CAD program must be between 2 bytes and 64 KiB.")
    try:
        parsed = json.loads(program)
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise CadWorkerError("CAD program must be valid JSON.") from error
    if not isinstance(parsed, dict) or set(parsed) != {"commands"}:
        raise CadWorkerError("CAD program must be a JSON object with a commands list.")
    commands = parsed["commands"]
    if not isinstance(commands, list) or not 1 <= len(commands) <= MAX_COMMANDS:
        raise CadWorkerError(f"CAD program must contain between 1 and {MAX_COMMANDS} commands.")
    for index, step in enumerate(commands, start=1):
        if not isinstance(step, dict) or set(step) != {"command", "params"}:
            raise CadWorkerError(f"CAD step {index} must contain only command and params.")
        command = step["command"]
        if not isinstance(command, str) or not COMMAND_NAME_RE.fullmatch(command):
            raise CadWorkerError(f"CAD step {index} has an invalid command name.")
        if command.startswith(FORBIDDEN_PREFIXES):
            raise CadWorkerError(f"CAD command {command!r} is forbidden inside Studio builds.")
        params = step["params"]
        if not isinstance(params, dict):
            raise CadWorkerError(f"CAD step {index} params must be a JSON object.")
        try:
            json.dumps(params, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise CadWorkerError(f"CAD step {index} parameters contain unsupported numbers.") from error
    return parsed


def _triangles_to_preview(triangles: list[tuple], *, max_faces: int = 2500, decimals: int = 3) -> dict | None:
    if not triangles or len(triangles) > max_faces:
        return None
    points: list[list[float]] = []
    faces: list[list[int]] = []
    indexed: dict[tuple[float, float, float], int] = {}
    for tri in triangles:
        face: list[int] = []
        for point in tri:
            key = (round(float(point[0]), decimals),
                   round(float(point[1]), decimals),
                   round(float(point[2]), decimals))
            idx = indexed.get(key)
            if idx is None:
                if len(points) >= 3 * max_faces:
                    return None
                idx = len(points)
                indexed[key] = idx
                points.append(list(key))
            face.append(idx)
        faces.append(face)
    return {"points": points, "faces": faces}


def _decimate_preview(triangles: list[tuple], bbox_min: list[float], bbox_max: list[float]) -> dict:
    """Vertex-weld and thin dense triangles to guarantee <= 2500 faces / <= 7500 points."""
    diag = max(math.dist(bbox_min, bbox_max), 1e-3)
    cell = diag / 32.0
    for _ in range(8):
        points: list[list[float]] = []
        faces: list[list[int]] = []
        indexed: dict[tuple[int, int, int], int] = {}
        seen_faces: set[tuple[int, int, int]] = set()
        for tri in triangles:
            face: list[int] = []
            for point in tri:
                qkey = (round(point[0] / cell), round(point[1] / cell), round(point[2] / cell))
                idx = indexed.get(qkey)
                if idx is None:
                    if len(points) >= 7500:
                        break
                    idx = len(points)
                    indexed[qkey] = idx
                    points.append([round(float(point[0]), 3),
                                   round(float(point[1]), 3),
                                   round(float(point[2]), 3)])
                face.append(idx)
            if len(face) != 3 or len(set(face)) < 3:
                continue
            canonical = tuple(sorted(face))
            if canonical in seen_faces:
                continue
            seen_faces.add(canonical)
            faces.append(face)
            if len(faces) > 2500:
                break
        if faces and len(faces) <= 2500 and len(points) <= 7500:
            return {"points": points, "faces": faces}
        cell *= 1.6
    # Deterministic uniform stride fallback on raw triangles if welding remained dense.
    stride = max(1, math.ceil(len(triangles) / 2500))
    sampled = triangles[::stride][:2500]
    preview = _triangles_to_preview(sampled, max_faces=2500, decimals=2)
    if preview is not None:
        return preview
    raise CadWorkerError("Solid preview exceeds the bounded mesh policy")


def _parse_stl_triangles(data: bytes, *, max_facets: int = MAX_MEASUREMENT_FACETS) -> list[tuple]:
    """Parse binary or ASCII STL triangles up to the measurement facet budget."""
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else 0
    if len(data) == 84 + count * 50 and count:
        if count > max_facets:
            raise CadWorkerError("Model mesh exceeds the measurement facet budget.")
        triangles: list[tuple] = []
        for offset in range(84, len(data), 50):
            values = struct.unpack_from("<12f", data, offset)
            vertices = (values[3:6], values[6:9], values[9:12])
            if not all(math.isfinite(value) for vertex in vertices for value in vertex):
                raise CadWorkerError("Model mesh contains invalid coordinates.")
            triangles.append(vertices)
        return triangles

    if not data.lstrip().startswith(b"solid"):
        raise CadWorkerError("Model mesh is not a valid STL file.")
    triangles = []
    vertices: list[tuple[float, float, float]] = []
    for line in data.splitlines():
        words = line.split()
        if len(words) == 4 and words[0].lower() == b"vertex":
            try:
                vertex = (float(words[1]), float(words[2]), float(words[3]))
            except ValueError as error:
                raise CadWorkerError("Model mesh contains invalid coordinates.") from error
            if not all(math.isfinite(value) for value in vertex):
                raise CadWorkerError("Model mesh contains invalid coordinates.")
            vertices.append(vertex)
            if len(vertices) == 3:
                if len(triangles) >= max_facets:
                    raise CadWorkerError("Model mesh exceeds the measurement facet budget.")
                triangles.append((vertices[0], vertices[1], vertices[2]))
                vertices.clear()
    if not triangles or vertices:
        raise CadWorkerError("Model mesh has no complete triangles.")
    return triangles


def _bounds(bodies: list[dict]) -> tuple[list, list]:
    return ([min(b["bbox"]["min"][axis] for b in bodies) for axis in range(3)],
            [max(b["bbox"]["max"][axis] for b in bodies) for axis in range(3)])


def _measure(bodies: list[dict]) -> dict:
    def finite(value):
        return type(value) in (float, int) and abs(value) < 1e100

    for body in bodies:
        bbox = body.get("bbox")
        if (body.get("closed") is not True or not finite(body.get("volume_mm3")) or body["volume_mm3"] <= 0
                or not finite(body.get("area_mm2", 0)) or body.get("area_mm2", 0) < 0
                or type(body.get("faces", 0)) is not int or body.get("faces", 0) < 0):
            raise CadWorkerError("Final solid is open, invalid, or empty.")
        if (not isinstance(bbox, dict)
                or any(not isinstance(v, list) or len(v) != 3 or not all(map(finite, v))
                       for v in (bbox.get("min"), bbox.get("max")))
                or any(a >= b for a, b in zip(bbox["min"], bbox["max"]))):
            raise CadWorkerError("SolidCraft body did not report bounding dimensions")
    bmin, bmax = _bounds(bodies)
    width, depth, height = (b - a for a, b in zip(bmin, bmax))
    return {
        "width_mm": round(width, 3),
        "depth_mm": round(depth, 3),
        "height_mm": round(height, 3),
        "bbox_mm": [round(width, 3), round(depth, 3), round(height, 3)],
        "bbox_min_mm": [round(float(v), 4) for v in bmin],
        "bbox_max_mm": [round(float(v), 4) for v in bmax],
        "volume_mm3": round(sum(b["volume_mm3"] for b in bodies), 3),
        "area_mm2": round(sum(b.get("area_mm2", 0) for b in bodies), 3),
        "faces": sum(b.get("faces", 0) for b in bodies),
        "closed": True,
        "solid_count": len(bodies),
    }


class SolidCraftWorker:
    """Execute headless SolidCraft builds, inspections, and STL exports."""

    def __init__(self, binary: str | None = None):
        self.binary = binary
        self._version: str | None = None

    @classmethod
    def from_env(cls, binary: str | None = None) -> "SolidCraftWorker":
        return cls(binary=binary)

    def _command(self) -> list[str]:
        return resolve_solidcraft_command(self.binary)

    def _run_cli(
        self,
        args: list[str],
        *,
        cwd: Path | None = None,
        timeout: int = COMMAND_TIMEOUT,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [*self._command(), *args]
        try:
            if cwd is not None:
                return subprocess.run(
                    cmd,
                    cwd=str(cwd),
                    env=_clean_env(),
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=timeout,
                    check=False,
                )
            with tempfile.TemporaryDirectory(prefix="enmesh-sc-cmd-") as temp:
                return subprocess.run(
                    cmd,
                    cwd=temp,
                    env=_clean_env(),
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=timeout,
                    check=False,
                )
        except OSError as error:
            raise CadWorkerError(f"SolidCraft execution failed: {_sanitize_error(str(error))}") from error
        except subprocess.TimeoutExpired as error:
            raise CadWorkerTimeout(f"SolidCraft exceeded {timeout} seconds.") from error

    def check_ready(self) -> str:
        with tempfile.TemporaryDirectory(prefix="enmesh-sc-ready-") as temp:
            result = self._run_cli(["--version"], cwd=Path(temp), timeout=VERSION_TIMEOUT)
        output = (result.stdout or result.stderr or "").strip()
        if result.returncode or "solidcraft" not in output.lower():
            raise CadWorkerError("SolidCraft CLI failed its readiness check.")
        self._version = output.splitlines()[0][:80]
        return self._version

    def _validate_document(self, path: Path) -> Path:
        doc = Path(path)
        if doc.is_symlink() or not doc.is_file():
            raise CadWorkerError("Parent SolidCraft document is unavailable")
        if doc.suffix.lower() not in SUPPORTED_DOCUMENT_SUFFIXES:
            raise CadWorkerError("Unsupported CAD document format. Use .sc, .step, or .stp.")
        size = doc.stat().st_size
        if not 0 < size <= MAX_DOCUMENT:
            raise CadWorkerError("CAD document is empty or exceeds 32 MiB")
        return doc

    def _eval_document(self, doc_path: Path, *, cwd: Path) -> dict[str, Any]:
        result = self._run_cli(["eval", str(doc_path)], cwd=cwd)
        if result.returncode:
            detail = _sanitize_error((result.stderr or result.stdout).strip())
            raise CadWorkerError(f"CAD evaluation failed: {detail}" if detail else "CAD evaluation failed")
        try:
            data = json.loads(result.stdout)
        except (ValueError, UnicodeDecodeError) as error:
            raise CadWorkerError("SolidCraft eval returned unreadable JSON") from error
        if not isinstance(data, dict):
            raise CadWorkerError("SolidCraft eval returned an invalid report")

        for item in data.get("timeline") or ():
            if isinstance(item, dict) and item.get("error"):
                raise CadWorkerError(
                    f"Timeline feature {item.get('name', 'unknown')} failed: "
                    f"{_sanitize_error(str(item['error']))}"
                )

        bodies = data.get("bodies") or []
        if (not isinstance(bodies, list) or not 1 <= len(bodies) <= MAX_COMMANDS
                or data.get("body_count", len(bodies)) != len(bodies)):
            raise CadWorkerError("SolidCraft returned an invalid body count.")
        names = set()
        for body in bodies:
            if not isinstance(body, dict):
                raise CadWorkerError("SolidCraft returned an invalid body.")
            name = body.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 256 or name in names:
                raise CadWorkerError("Each body needs a unique name.")
            names.add(name)
        return data

    def _build_preview(self, doc_path: Path, stl_bytes: bytes, bbox_min: list[float], bbox_max: list[float],
                       temp_dir: Path, *, interactive: bool = False) -> dict:
        triangles: list[tuple] | None = None
        try:
            triangles = list(_triangles(stl_bytes))
        except RenderBudgetExceeded:
            triangles = None
        if triangles is not None:
            direct = _triangles_to_preview(triangles, max_faces=25000 if interactive else 2500)
            if direct is not None:
                return direct

        # The saved STL already contains the complete part. Reopening the CAD
        # document for a thumbnail can cost more than building the part itself.
        if triangles is not None and not interactive:
            preview = _decimate_preview(triangles, bbox_min, bbox_max)
            detail = studio_preview(triangles, bbox_min, bbox_max)
            if detail:
                preview["home_png"] = detail
            return {**preview, "simplified": True}

        # For very dense parts, try one bounded export before reducing the
        # original mesh. Failures here must not mask failures of the real build.
        coarse_stl = temp_dir / "preview.stl"
        chord = round(max(math.dist(bbox_min, bbox_max) * (0.002 if interactive else 0.015), 0.02), 3)
        try:
            res = self._run_cli(
                ["run", "--in", str(doc_path), "--out", str(coarse_stl), "--chord", str(chord), "--quiet"],
                cwd=temp_dir, timeout=PREVIEW_TIMEOUT,
            )
            if res.returncode == 0 and 0 < coarse_stl.stat().st_size <= MAX_DOCUMENT:
                candidate = _triangles_to_preview(list(_triangles(coarse_stl.read_bytes())),
                                                  max_faces=25000 if interactive else 2500)
                if candidate is not None:
                    return {**candidate, "simplified": True}
        except (CadWorkerError, OSError, ValueError):
            pass  # Only the optional export failed. Validate the original below.
        if triangles is None:
            triangles = _parse_stl_triangles(stl_bytes)
        return {**_decimate_preview(triangles, bbox_min, bbox_max), "simplified": True}

    def _build_report(self, doc_path: Path, stl_path: Path, checks: list[dict], temp_dir: Path,
                      *, selection: str | None = None, inspect_only: bool = False,
                      interactive: bool = False) -> dict[str, Any]:
        eval_data = self._eval_document(doc_path, cwd=temp_dir)
        bodies = eval_data["bodies"]
        items = [{"id": f"body:{i}", "name": body["name"], "measurements": _measure([body])}
                 for i, body in enumerate(bodies, 1)]
        selected = bodies
        if selection is None and len(bodies) > 1 and not inspect_only:
            raise CadWorkerError(f"Expected one final solid, found {len(bodies)}. Choose a body or plate.")
        if selection not in (None, "plate"):
            selected = [body for body, item in zip(bodies, items) if item["id"] == selection]
            if len(selected) != 1:
                raise CadWorkerError("Choose a body from this document or the entire plate.")
            # Only the worker can issue file.export. Never accept a path from a client.
            script = temp_dir / "select.json"
            selected_stl = temp_dir / "selected.stl"
            script.write_text(json.dumps({"commands": [{"command": "file.export", "params": {
                "path": selected_stl.name, "bodies": [selected[0]["name"]]
            }}]}))
            result = self._run_cli(["run", str(script), "--in", str(doc_path), "--quiet"], cwd=temp_dir)
            if result.returncode or not selected_stl.is_file() or selected_stl.is_symlink():
                raise CadWorkerError("SolidCraft could not export the selected body.")
            selected_stl.replace(stl_path)
        elif not stl_path.exists():
            result = self._run_cli(["run", "--in", str(doc_path), "--out", str(stl_path), "--quiet"], cwd=temp_dir)
            if result.returncode or not stl_path.is_file():
                detail = _sanitize_error((result.stderr or result.stdout).strip())
                raise CadWorkerError(f"CAD inspect failed: {detail}" if detail else "CAD inspect failed")
        if not 0 < stl_path.stat().st_size <= MAX_DOCUMENT:
            raise CadWorkerError("CAD inspector mesh is empty or exceeds 32 MiB")
        measurements = _measure(selected)
        bmin, bmax = _bounds(selected)
        stl_bytes = stl_path.read_bytes()
        if len(selected) != len(bodies):
            # A coarse export of the original document would reintroduce the other bodies.
            facets = _parse_stl_triangles(stl_bytes)
            preview = _triangles_to_preview(facets) or _decimate_preview(facets, bmin, bmax)
        else:
            preview = self._build_preview(doc_path, stl_bytes, bmin, bmax, temp_dir, interactive=interactive)
        needs_probes = any(
            isinstance(item, dict) and item.get("kind") in ("material_span", "void_span")
            for item in checks
        )
        triangles = _parse_stl_triangles(stl_bytes) if needs_probes else []

        features: list[dict[str, Any]] = []
        for item in eval_data.get("timeline") or ():
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", ""))[:100]
            if not name:
                continue
            entry: dict[str, Any] = {
                "name": name,
                "label": name,
                "type": str(item.get("type", "Feature"))[:100],
                "dependencies": [],
                "suppressed": bool(item.get("suppressed", False)),
            }
            feat_bbox = item.get("bbox")
            if isinstance(feat_bbox, dict):
                fmin, fmax = feat_bbox.get("min"), feat_bbox.get("max")
                if isinstance(fmin, list) and isinstance(fmax, list) and len(fmin) == 3 and len(fmax) == 3:
                    entry["bbox_min"] = fmin
                    entry["bbox_max"] = fmax
            features.append(entry)
        parameters = [
            {
                "name": str(param.get("name", ""))[:100],
                "expression": str(param.get("expression", ""))[:120],
                "value": param.get("value"),
                "unit": str(param.get("unit", "mm"))[:20],
                "model": bool(param.get("model", False)),
            }
            for param in (eval_data.get("params") or ())
            if isinstance(param, dict) and isinstance(param.get("name"), str)
        ]

        active_features = [f["name"] for f in features if not f.get("suppressed")]
        final_feature = active_features[-1] if active_features else selected[0]["name"]
        if not features:
            # Imported STEP/STP files have a single body with an empty timeline.
            features.append({
                "name": final_feature,
                "label": final_feature,
                "type": "ImportedBody",
                "dependencies": [],
            })

        checked = check_dimensions(
            bmin, bmax, triangles, checks,
            parameters=parameters, features=features,
        )
        version = self._version or self.check_ready()
        return {
            "bodies": items,
            "selection": selection,
            "measurements": measurements,
            "preview": preview,
            "final_feature": final_feature,
            "final_tip": final_feature,
            "features": features,
            "parameters": parameters,
            "checks": checked,
            "runtime": {"engine": "solidcraft", "solidcraft_version": version},
        }

    def inspect(self, parent: Path) -> dict[str, Any]:
        return self.inspect_document(parent)

    def inspect_document(self, parent: Path, *, single_mesh: Path | None = None) -> dict[str, Any]:
        """Return the assembly report and optionally include a mesh for single solids."""
        return self._inspect(parent, single_mesh, None, inspect_only=True)

    def export_mesh(self, parent: Path, output: Path, *, selection: str | None = None) -> dict[str, Any]:
        return self._inspect(parent, Path(output), selection)

    def _inspect(self, parent: Path, target: Path | None, selection: str | None,
                 *, inspect_only: bool = False) -> dict[str, Any]:
        source = self._validate_document(parent)
        with tempfile.TemporaryDirectory(prefix="enmesh-sc-inspect-") as temp:
            root = Path(temp)
            staged = root / ("input" + source.suffix.lower())
            stl = root / "model.stl"
            staged.write_bytes(source.read_bytes())
            report = self._build_report(staged, stl, [], root, selection=selection, inspect_only=inspect_only)
            if target is not None and (not inspect_only or len(report["bodies"]) == 1):
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_symlink():
                    raise CadWorkerError("CAD mesh path is a symlink")
                target.write_bytes(stl.read_bytes())
            return report

    def build(self, program: str, parent: Path | None, output: Path, checks: list[dict],
              *, selection: str | None = None,
              inspect_results: Callable[[list], None] | None = None,
              interactive: bool = False) -> dict[str, Any]:
        if selection not in (None, "plate"):
            raise CadWorkerError("Build the plate first. Select individual bodies during inspection.")
        parsed = validate_program_json(program)
        if not isinstance(checks, list) or len(checks) > 32:
            raise CadWorkerError("Too many dimension checks")
        parent_path = self._validate_document(parent) if parent is not None else None
        out_dir = Path(output)
        out_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="enmesh-sc-build-") as temp:
            root = Path(temp)
            script = root / "program.json"
            script.write_text(json.dumps(parsed, separators=(",", ":"), allow_nan=False), encoding="utf-8")
            out_sc = root / "model.sc"
            out_stl = root / "model.stl"
            out_step = root / "model.step"
            args = ["run", str(script)]
            if parent_path is not None:
                parent_copy = root / ("parent" + parent_path.suffix.lower())
                parent_copy.write_bytes(parent_path.read_bytes())
                args.extend(["--in", str(parent_copy)])
            args.extend([
                "--save", str(out_sc),
                "--out", str(out_stl),
                "--out", str(out_step),
                "--param-check", "strict",
                "--validation", "each_feature",
                "--results",
                "--quiet",
            ])
            res = self._run_cli(args, cwd=root)
            if res.returncode:
                raise self._build_error(res.stdout, res.stderr)
            if inspect_results is not None:
                results = json.loads(res.stdout)
                if not isinstance(results, list) or len(results) != len(parsed["commands"]):
                    raise CadWorkerError("SolidCraft did not return all feature measurements.")
                inspect_results(results)
            for artifact in (out_sc, out_stl, out_step):
                if not artifact.is_file() or not 0 < artifact.stat().st_size <= MAX_DOCUMENT:
                    raise CadWorkerError("SolidCraft worker did not produce expected model artifacts")

            report = self._build_report(out_sc, out_stl, checks, root, selection=selection, interactive=interactive)
            for name, src in (("model.sc", out_sc), ("model.stl", out_stl), ("model.step", out_step)):
                dest = out_dir / name
                if dest.is_symlink():
                    raise CadWorkerError("CAD output path is a symlink")
                dest.write_bytes(src.read_bytes())
            return report

    @staticmethod
    def _build_error(stdout: str, stderr: str) -> CadWorkerError:
        try:
            payload = json.loads(stdout)
        except ValueError:
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            return CadStepError.from_detail(payload["error"])
        detail = _sanitize_error((stderr or stdout).strip())
        return CadWorkerError(f"CAD build failed: {detail}" if detail else "CAD build failed")


# Preserve symbol compatibility for existing caller imports where helpful.
CadWorker = SolidCraftWorker
