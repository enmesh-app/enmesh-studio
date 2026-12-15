"""Opt-in, three-request check of a synthetic edit. Never load a maker's files."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from workbench import adviser, providers
from workbench.cad_worker import SolidCraftWorker
from workbench.projects import CadSettings
from workbench.visual_views import render_views


class CheckFailed(Exception):
    """Safe diagnostic for the test report."""


def check_block(report: dict, length: int) -> None:
    measured = report["measurements"]
    if (measured["bbox_mm"] != [length, 10, 3] or measured["solid_count"] != 1
            or not measured["closed"] or abs(measured["volume_mm3"] - length * 30) > 0.001):
        raise CheckFailed("Unexpected block geometry")


def check_edit(root: Path, worker: SolidCraftWorker) -> None:
    original, edited = root / "original", root / "edited"
    program = json.dumps({"commands": [
        {"command": "parameters.add", "params": {"name": "BlockLength", "expression": "20 mm"}},
        {"command": "solid.box", "params": {"length": "BlockLength", "width": 10, "height": 3}},
    ]})
    context = worker.build(program, None, original, [])
    check_block(context, 20)
    parent = original / "model.sc"
    before = parent.read_bytes()
    image = render_views(original / "model.stl")
    (original / "visual-review.png").write_bytes(image)
    context.update(program=program, design_brief="A plain 20 × 10 × 3 mm rectangular block.",
                   visual_review_sha256=hashlib.sha256(image).hexdigest())
    result = adviser.run_design(
        message="Change BlockLength to 25 mm. Keep the width at 10 mm and height at 3 mm. "
                "Change only this parameter on the existing box. Check all three extents.",
        history=[], parent_model=parent, parent_context=context, output=edited, worker=worker, progress=None,
    )
    if parent.read_bytes() != before:
        raise CheckFailed("The original revision changed")
    if result["state"] != "ready":
        diagnostics = result.get("diagnostics", [])
        phase = diagnostics[0]["phase"] if diagnostics else result["state"]
        raise CheckFailed(f"Edit stopped during {phase}")
    check_block(result["report"], 25)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hosted", action="store_true", help="Use the configured HTTPS SolidCraft worker.")
    parser.add_argument("--live", required=True, choices=("openai", "gemini"))
    args = parser.parse_args()
    prefix = args.live.upper()
    if os.environ.get("CI"):
        parser.error("Run this check outside CI.")
    if not os.environ.get(prefix + "_API_KEY") or not os.environ.get(prefix + "_MODEL"):
        parser.error(f"Set {prefix}_API_KEY and {prefix}_MODEL")
    stages = ["native_design_action", "shape_reading", "visual_review"]
    calls = []
    failure = []

    def once(instructions, content, **options):
        stage = options["name"]
        if len(calls) >= len(stages) or stages[len(calls)] != stage:
            raise providers.AdviserError("No retries in the live check.")
        calls.append(stage)
        try:
            return providers.provider_json(instructions, content, **options)
        except providers.AdviserError as exc:
            failure.append(str(exc))
            raise

    env = {"STUDIO_AI_PROVIDER": args.live, "ENMESH_TYPESAFE_VISUAL_GATE": "0"}
    with patch.dict(os.environ, env), patch.object(adviser, "_provider_json", once), TemporaryDirectory() as tmp:
        try:
            worker = CadSettings(tmp).worker("hosted" if args.hosted else "local")
            check_edit(Path(tmp), worker)
            if calls != stages:
                raise CheckFailed("Missing review")
        except Exception as exc:
            detail = failure[0] if failure else str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__
            print(f"TEST {args.live} failed after {len(calls)} requests ({detail}).")
            return 1
    print(f"TEST {args.live} passed. Three requests. Original intact. One closed 25 × 10 × 3 mm solid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
