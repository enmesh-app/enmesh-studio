"""Local engine selection. Only the server operator supplies executable paths."""

from __future__ import annotations

import json
from pathlib import Path

ENGINES = {"orca": "OrcaSlicer", "prusa": "PrusaSlicer"}
EXTERNAL = ("OrcaSlicer", "PrusaSlicer", "Bambu Studio", "UltiMaker Cura", "Anycubic Slicer Next", "Other")


def settings_keys(profile: dict) -> tuple[str, ...]:
    engine = profile.get("engine", "orca")
    if engine == "prusa":
        return ("config",)
    if engine == "orca":
        return ("machine", "process", "filament")
    raise ValueError("Choose the orca or prusa engine.")


def validate_prusa(config: Path) -> None:
    """Read only operator-installed profiles. Never accept scripts via the profile editor."""
    if config.suffix.lower() not in (".json", ".ini") or not 0 < config.stat().st_size <= 4*1024*1024:
        raise ValueError("Use a PrusaSlicer JSON or INI configuration up to 4 MiB.")
    text = config.read_text(encoding="utf-8-sig")
    if config.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise ValueError("Invalid PrusaSlicer JSON.") from exc
        if not isinstance(data, dict) or not isinstance(data.get("configuration"), dict):
            raise ValueError("Use a PrusaSlicer configuration from --save.")
        pending = [data]
        while pending:
            node = pending.pop()
            if isinstance(node, dict):
                if node.get("post_process"):
                    raise ValueError("Remove post-processing scripts from the PrusaSlicer profile.")
                pending.extend(node.values())
            elif isinstance(node, list):
                pending.extend(node)
    else:
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower() == "post_process" and value.strip():
                raise ValueError("Remove post-processing scripts from the PrusaSlicer profile.")


def command(profile: dict, settings: list[Path], stl: Path, output: Path, *,
            orca: str | None, prusa: str | None) -> list[str]:
    if profile.get("engine") == "prusa":
        if not prusa:
            raise ValueError("Configure --prusa to use this profile.")
        validate_prusa(settings[0])
        data = output.parent / "prusa-data"
        data.mkdir(mode=0o700)
        return [prusa, "--datadir", str(data), "--load", str(settings[0]), "--no-binary-gcode",
                "--export-gcode", "--output", str(output / "plate.gcode"), str(stl)]
    if not orca:
        raise ValueError("Configure --orca to use this profile.")
    args = [orca, str(stl), "--load-settings", f"{settings[0]};{settings[1]}",
            "--load-filaments", str(settings[2])]
    if profile.get("bed_type"):
        args.extend(["--curr-bed-type", str(profile["bed_type"])])
    return args + ["--arrange", "1", "--slice", "0", "--outputdir", str(output)]
