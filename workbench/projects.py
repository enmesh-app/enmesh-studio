"""Durable local conversations and immutable SolidCraft model revisions."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import os
import re
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from .cad_worker.solidcraft import CadWorkerTimeout
from .drafts import check_constraint, check_size, draft_prompt, hole_centers, parse_draft, require_review, review_token
from .manual import FeatureError, build_manual, compile_design

PROJECT_ID = re.compile(r"[0-9a-f]{32}\Z")
MAX_MESSAGE_CHARS = 4000
RUN_ID = PROJECT_ID
RUN_STATES = frozenset(("queued", "working"))


class ProjectBusyError(ValueError):
    """A project already has a design attempt in progress."""


class ProjectRequestConflictError(ValueError):
    """The same idempotency key was used for different input."""


class ProjectUnavailableError(ValueError):
    """Native design cannot be admitted yet."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _save(path: Path, record: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


class CadSettings:
    """One persisted backend selection for this workspace."""

    def __init__(self, data_dir, solidcraft: str | None = None):
        self.path = Path(data_dir) / "cad-settings.json"
        self.solidcraft = solidcraft

    def selected(self):
        try:
            return json.loads(self.path.read_text())["backend"]
        except FileNotFoundError:
            return "local"

    def worker(self, backend=None):
        from .cad_worker import CadWorkerError, SolidCraftWorker
        from .cad_worker.mcp import HostedSolidCraft
        backend = self.selected() if backend is None else backend
        if backend == "local":
            return SolidCraftWorker.from_env(self.solidcraft)
        if backend == "hosted":
            return HostedSolidCraft()
        raise CadWorkerError("Unknown CAD backend.")

    def select(self, backend):
        if backend not in ("local", "hosted"):
            raise ValueError("Select a CAD backend.")
        self.worker(backend).check_ready()
        _save(self.path, {"backend": backend})


class ProjectStore:
    def __init__(self, data_dir: Path, solidcraft: str | None = None, *, design_fn=None, worker=None):
        self.root = data_dir.expanduser().resolve() / "projects"
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)
        self.solidcraft = solidcraft
        self.cad = CadSettings(self.root.parent, solidcraft=solidcraft)
        self._design_fn = design_fn
        self._worker = worker
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="design-run")
        self._locks: dict[str, threading.RLock] = {}
        self._locks_lock = threading.Lock()
        self._recover_runs()

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)

    def _recover_runs(self) -> None:
        for pattern in ("*/revisions/.build-*", "*/revisions/.desktop-*"):
            for temporary in self.root.glob(pattern):
                if temporary.is_dir() and not temporary.is_symlink():
                    shutil.rmtree(temporary, ignore_errors=True)
        # A power loss between the revision rename and the project manifest write
        # leaves a complete but unpublished directory. Only recover marked saves.
        for marker in self.root.glob("*/revisions/*/.desktop-uncommitted"):
            destination = marker.parent
            project_directory = destination.parent.parent
            if (not PROJECT_ID.fullmatch(destination.name) or destination.is_symlink()
                    or not marker.is_file() or marker.is_symlink()):
                continue
            try:
                record = self.get(project_directory.name)
            except (FileNotFoundError, ValueError):
                continue
            if any(entry["id"] == destination.name for entry in record["revisions"]):
                marker.unlink()
            else:
                shutil.rmtree(destination)
        for path in self.root.glob("*/runs/*.json"):
            try:
                run = json.loads(path.read_text(encoding="utf-8"))
                if run.get("state") in RUN_STATES:
                    project = None
                    try:
                        project = json.loads((path.parent.parent / "project.json").read_text(encoding="utf-8"))
                        committed = next((revision for revision in project.get("revisions", []) if revision.get("run_id") == run.get("id")), None)
                    except (OSError, ValueError, TypeError):
                        committed = None
                    answered = next((entry for entry in project.get("messages", []) if entry.get("run_id") == run.get("id") and entry.get("role") == "assistant"), None) if isinstance(project, dict) else None
                    if committed or answered:
                        run.update(state="ready" if committed else run.get("result_state", "needs_input"),
                                   phase="complete", revision_id=committed["id"] if committed else None,
                                   message=answered["content"] if answered else run.get("message"), updated_at=_now())
                    else:
                        run.update(state="interrupted", phase="interrupted", updated_at=_now(),
                                   message="The service stopped before this design finished. Submit a new request to retry.")
                    _save(path, run)
            except (OSError, ValueError, TypeError):
                continue
        for project_path in self.root.glob("*/project.json"):
            try:
                project = json.loads(project_path.read_text(encoding="utf-8"))
                committed = {item["id"] for item in project.get("revisions", [])}
                for revision_path in (project_path.parent / "revisions").iterdir():
                    if PROJECT_ID.fullmatch(revision_path.name) and revision_path.name not in committed and revision_path.is_dir() and not revision_path.is_symlink():
                        shutil.rmtree(revision_path)
            except (OSError, ValueError, TypeError, KeyError):
                continue

    def _lock(self, identifier: str) -> threading.RLock:
        with self._locks_lock:
            return self._locks.setdefault(identifier, threading.RLock())

    def _folder(self, identifier: str) -> Path:
        if not isinstance(identifier, str) or not PROJECT_ID.fullmatch(identifier):
            raise ValueError("Invalid project ID")
        folder = self.root / identifier
        if not folder.is_dir() or folder.is_symlink():
            raise FileNotFoundError("Project not found")
        return folder

    def import_solid(self, model: Path, name: str) -> dict:
        """Publish an immutable original and a checked, editable SC copy together."""
        if model.suffix not in (".step", ".sc") or not name.isprintable() or not 1 <= len(name) <= 120:
            raise ValueError("Choose a solid with a short file name.")
        worker = self._worker or self.cad.worker("local")
        project_id, rid = uuid.uuid4().hex, uuid.uuid4().hex
        with tempfile.TemporaryDirectory(dir=self.root, prefix=".import-") as temp:
            folder = Path(temp) / project_id
            out = folder / "revisions" / rid
            out.mkdir(mode=0o700, parents=True)
            (folder / "runs").mkdir(mode=0o700)
            original = out / ("original" + model.suffix)
            original.write_bytes(model.read_bytes())
            program = '{"commands":[{"command":"inspect.center_of_mass","params":{}}]}'
            report = worker.build(program, original, out, [])
            m = report["measurements"]
            volume = m.get("volume_mm3")
            if (m.get("solid_count") != 1 or m.get("closed") is not True or
                    type(volume) not in (int, float) or not math.isfinite(volume) or volume <= 0):
                raise ValueError("Choose one closed solid for adaptation.")
            now = _now()
            revision = dict(id=rid, origin="import", parent_id=None, parent_source_sha256=None,
                            created_at=now, report=report, measurements=m, features=report.get("features", []),
                            preview=report.get("preview"), original_suffix=model.suffix, original_name=name,
                            original_sha256=hashlib.sha256(original.read_bytes()).hexdigest())
            for key, suffix in (("source", "sc"), ("mesh", "stl"), ("step", "step")):
                revision[key+"_sha256"] = hashlib.sha256((out / ("model."+suffix)).read_bytes()).hexdigest()
            record = dict(id=project_id, created_at=now, updated_at=now, name=name[:80],
                          messages=[], revisions=[revision])
            _save(folder / "project.json", record)
            os.rename(folder, self.root / project_id)
        return record

    def original_bytes(self, identifier, revision_id):
        revision, path = self.revision(identifier, revision_id)
        suffix = revision.get("original_suffix")
        if suffix not in (".sc", ".step"):
            raise FileNotFoundError("No original import.")
        source = path.with_name("original"+suffix)
        if source.is_symlink() or not source.is_file():
            raise FileNotFoundError("Missing original import.")
        content = source.read_bytes()
        if hashlib.sha256(content).hexdigest() != revision["original_sha256"]:
            raise ValueError("The original differs from the saved import.")
        return content, suffix

    def design_base(self, design, project_id=None):
        base = design.get("base")
        if base is None and "base" not in design:
            return None
        if (not isinstance(base, dict) or set(base) != {"project", "revision", "sha256"}
                or (project_id is not None and base["project"] != project_id)):
            raise ValueError("Choose a source revision in this project.")
        content = self.model_bytes(base["project"], base["revision"])
        if hashlib.sha256(content).hexdigest() != base["sha256"]:
            raise ValueError("The source revision differs from this variant.")
        return content

    def create(self) -> dict:
        identifier = uuid.uuid4().hex
        folder = self.root / identifier
        folder.mkdir(mode=0o700)
        (folder / "revisions").mkdir(mode=0o700)
        (folder / "runs").mkdir(mode=0o700)
        record = {"id": identifier, "created_at": _now(), "updated_at": _now(), "messages": [], "revisions": []}
        _save(folder / "project.json", record)
        return record

    def get(self, identifier: str) -> dict:
        folder = self._folder(identifier)
        with self._lock(identifier):
            try:
                record = json.loads((folder / "project.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise FileNotFoundError("Project record not found") from exc
            if record.get("id") != identifier:
                raise FileNotFoundError("Project record not found")
            return record

    def list(self) -> list[dict]:
        projects = []
        for folder in self.root.iterdir():
            if not PROJECT_ID.fullmatch(folder.name) or folder.is_symlink():
                continue
            try:
                record = self.get(folder.name)
            except FileNotFoundError:
                continue
            projects.append({"id": record["id"], "created_at": record["created_at"],
                             "updated_at": record["updated_at"],
                             "revision_count": len(record["revisions"]),
                             "preview": record.get("name") or next((entry["content"][:120] for entry in record["messages"] if entry["role"] == "user"), "")})
        return sorted(projects, key=lambda item: item["updated_at"], reverse=True)

    def revision(self, identifier: str, revision_id: str) -> tuple[dict, Path]:
        if not isinstance(revision_id, str) or not PROJECT_ID.fullmatch(revision_id):
            raise ValueError("Invalid revision ID")
        record = self.get(identifier)
        revision = next((entry for entry in record["revisions"] if entry["id"] == revision_id), None)
        if revision is None:
            raise FileNotFoundError("Revision not found")
        model = self._folder(identifier) / "revisions" / revision_id / "model.sc"
        if model.is_symlink() or not model.is_file():
            raise FileNotFoundError("Revision model not found")
        return revision, model

    def model_bytes(self, identifier: str, revision_id: str) -> bytes:
        revision, model = self.revision(identifier, revision_id)
        content = model.read_bytes()
        if hashlib.sha256(content).hexdigest() != revision["source_sha256"]:
            raise ValueError("The saved model does not match its revision record")
        return content

    def step_bytes(self, identifier: str, revision_id: str) -> bytes | None:
        revision, _ = self.revision(identifier, revision_id)
        expected = revision.get("step_sha256")
        if not isinstance(expected, str):
            return None
        step = self._folder(identifier) / "revisions" / revision_id / "model.step"
        if step.is_symlink() or not step.is_file():
            raise ValueError("The saved STEP export is missing")
        content = step.read_bytes()
        if not content or hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("The saved STEP export does not match its revision record")
        return content

    def mesh_bytes(self, identifier: str, revision_id: str) -> bytes | None:
        revision, _ = self.revision(identifier, revision_id)
        expected = revision.get("mesh_sha256")
        if expected is None:
            return None
        mesh = self._folder(identifier) / "revisions" / revision_id / "model.stl"
        if mesh.is_symlink() or not mesh.is_file():
            raise ValueError("The saved mesh is missing")
        content = mesh.read_bytes()
        if not content or hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("The saved mesh does not match its revision record")
        return content

    def program_bytes(self, identifier: str, revision_id: str) -> bytes | None:
        revision, _ = self.revision(identifier, revision_id)
        expected = revision.get("program_sha256")
        if not isinstance(expected, str):
            return None
        program = self._folder(identifier) / "revisions" / revision_id / "program.json"
        if program.is_symlink() or not program.is_file():
            raise ValueError("The saved CAD program is missing")
        content = program.read_bytes()
        if not content or hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("The saved CAD program does not match its revision record")
        return content

    def visual_review_bytes(self, identifier: str, revision_id: str) -> bytes:
        revision, model = self.revision(identifier, revision_id)
        expected = revision.get("visual_review_sha256")
        if not isinstance(expected, str):
            raise FileNotFoundError("Visual review not found")
        image = model.with_name("visual-review.png")
        if image.is_symlink() or not image.is_file():
            raise ValueError("The visual review image is missing")
        with image.open("rb") as stream:
            content = stream.read(4 * 1024 * 1024 + 1)
        if (len(content) > 4 * 1024 * 1024 or not content.startswith(b"\x89PNG\r\n\x1a\n")
                or hashlib.sha256(content).hexdigest() != expected):
            raise ValueError("The visual review image does not match its revision record")
        return content

    def _run_path(self, identifier: str, run_id: str) -> Path:
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ValueError("Invalid run ID")
        return self._folder(identifier) / "runs" / f"{run_id}.json"

    def run(self, identifier: str, run_id: str) -> dict:
        with self._lock(identifier):
            try:
                path = self._run_path(identifier, run_id)
                if path.is_symlink():
                    raise FileNotFoundError("Run not found")
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise FileNotFoundError("Run not found") from exc

    def latest_run(self, identifier: str) -> dict | None:
        with self._lock(identifier):
            paths = sorted((self._folder(identifier) / "runs").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for path in paths:
                try:
                    return self.run(identifier, path.stem)
                except (ValueError, FileNotFoundError):
                    continue
            return None

    def review_draft(self, identifier: str, revision_id: str, *, dimension: str | None = None,
                     draft: str | None = None, constraint: dict | None = None) -> dict:
        revision, _ = self.revision(identifier, revision_id)
        if self.get(identifier)["revisions"][-1]["id"] != revision_id:
            raise ProjectRequestConflictError("A newer revision exists. Reopen the design before review.")
        if draft is None:
            return {"prompt": draft_prompt(revision, dimension), "holes": hole_centers(revision["manual"])}
        design, changes = parse_draft(revision, draft)
        self.model_bytes(identifier, revision_id)
        with tempfile.TemporaryDirectory(prefix="studio-draft-") as folder:
            result = build_manual(design=design, output=Path(folder), worker=self._worker or self.cad.worker("local"),
                                  base=self.design_base(design, identifier), interactive=True)
        measured = result["report"]["measurements"]
        size = check_size(changes["size_mm"], measured)
        if constraint is not None:
            changes["constraint_result"] = check_constraint(design, measured, constraint)
        if self.get(identifier)["revisions"][-1]["id"] != revision_id:
            raise ProjectRequestConflictError("A newer revision exists. Reopen the design before review.")
        return {**changes, "size_mm": size, "before_size_mm": revision["measurements"]["bbox_mm"],
                "volume_mm3": measured["volume_mm3"], "review_token": review_token(revision, draft, constraint)}

    def approve_draft(self, identifier: str, revision_id: str, request_id: str, draft: str, token: str,
                      constraint: dict | None = None) -> dict:
        revision, _ = self.revision(identifier, revision_id)
        design, changes = parse_draft(revision, draft)
        require_review(revision, draft, token, constraint)
        if constraint is not None:
            changes["constraint"] = constraint
        return self.start_run(identifier, "Reviewed dimension edit", revision_id, request_id,
                              manual=design, expected_head=revision_id, reviewed_change=changes)

    def start_run(self, identifier: str, message: str, revision_id: str | None, request_id: str, *, wait: bool = False,
                  manual: dict | None = None, expected_head: str | None = None, reviewed_change: dict | None = None) -> dict:
        if manual is not None:
            compile_design(manual)
            self.design_base(manual, identifier)
            if expected_head is not None and (not isinstance(expected_head, str) or not PROJECT_ID.fullmatch(expected_head)):
                raise ValueError("Invalid expected head revision ID")
        if not isinstance(message, str) or not message.strip() or len(message) > MAX_MESSAGE_CHARS or "\x00" in message:
            raise ValueError("Enter a message of at most 4000 characters")
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128 or not re.fullmatch(r"[A-Za-z0-9_.:-]+", request_id):
            raise ValueError("Provide a stable request_id using letters, numbers, dot, dash, underscore or colon")
        if revision_id is not None and (not isinstance(revision_id, str) or not PROJECT_ID.fullmatch(revision_id)):
            raise ValueError("Invalid revision ID")
        folder = self._folder(identifier)
        with self._lock(identifier):
            project = self.get(identifier)
            existing_runs = []
            for path in (folder / "runs").glob("*.json"):
                try:
                    existing = self.run(identifier, path.stem)
                except (FileNotFoundError, ValueError):
                    continue
                existing_runs.append(existing)
                if existing.get("request_id") == request_id:
                    if (existing.get("message_input") != message.strip() or existing.get("requested_revision_id") != revision_id
                            or existing.get("manual") != manual or existing.get("expected_head") != expected_head
                            or existing.get("reviewed_change") != reviewed_change):
                        raise ProjectRequestConflictError("request_id already belongs to a different request")
                    return existing
            # Reject unavailable execution before persisting a paid or retryable request.
            if manual is not None:
                head = project["revisions"][-1]["id"] if project["revisions"] else None
                if head != expected_head:
                    raise ProjectRequestConflictError("A newer revision exists. Reopen the design before you save.")
            backend = "local" if manual is not None else self.cad.selected()
            if self._worker is None:
                from .cad_worker import CadWorkerError
                try:
                    self.cad.worker(backend).check_ready()
                except CadWorkerError as exc:
                    raise ProjectUnavailableError(str(exc)) from exc
            if manual is None and self._design_fn is None:
                from .adviser import configure_status
                if not configure_status()["configured"]:
                    raise ProjectUnavailableError("The assistant is not configured")
            if any(existing.get("state") in RUN_STATES for existing in existing_runs):
                raise ProjectBusyError("A design is already running in this project")
            requested_parent = revision_id
            if revision_id is None and project["revisions"]:
                revision_id = project["revisions"][-1]["id"]
            parent = next((r for r in project["revisions"] if r["id"] == revision_id), None)
            if revision_id is not None and parent is None:
                raise ValueError("Revision does not belong to this project")
            run_id = uuid.uuid4().hex
            newest = max(existing_runs, key=lambda item: item.get("created_at", ""), default=None)
            previous = (newest if newest and newest.get("state") == "needs_input"
                        and newest.get("parent_revision_id") == revision_id else None)
            run = {"id": run_id, "cad_backend": backend, "project_id": identifier, "request_id": request_id,
                   "status_url": f"/api/projects/{identifier}/runs/{run_id}",
                   "message_input": message.strip(), "requested_revision_id": requested_parent,
                   "parent_revision_id": revision_id, "parent_source_sha256": parent["source_sha256"] if parent else None,
                   "reply_to_run_id": previous["id"] if previous else None,
                   "state": "queued", "phase": "queued", "attempt": 0, "message": "Preparing design",
                   "revision_id": None, "created_at": _now(), "updated_at": _now()}
            if manual is not None:
                run.update(manual=manual, expected_head=expected_head, reply_to_run_id=None)
                if reviewed_change is not None:
                    run["reviewed_change"] = reviewed_change
            (folder / "runs").mkdir(exist_ok=True, mode=0o700)
            _save(self._run_path(identifier, run_id), run)
            future = self._executor.submit(self._process_run, identifier, run_id)
        if wait:
            future.result()
            return self.run(identifier, run_id)
        return run

    def _process_run(self, identifier: str, run_id: str) -> None:
        folder = self._folder(identifier)
        path = self._run_path(identifier, run_id)
        with self._lock(identifier):
            run = self.run(identifier, run_id)
            run.update(state="working", phase="planning", updated_at=_now())
            _save(path, run)
            project = self.get(identifier)
            parent = next((r for r in project["revisions"] if r["id"] == run["parent_revision_id"]), None)
            revision_by_id = {item["id"]: item for item in project["revisions"]}
            allowed_run_ids = set()
            ancestor = parent
            seen_revisions = set()
            lineage_unknown = False
            while ancestor is not None and ancestor["id"] not in seen_revisions:
                seen_revisions.add(ancestor["id"])
                if isinstance(ancestor.get("run_id"), str):
                    allowed_run_ids.add(ancestor["run_id"])
                elif ancestor.get("origin") not in ("desktop", "import"):
                    lineage_unknown = True
                ancestor = revision_by_id.get(ancestor.get("parent_id"))
            pending_run_ids = list(allowed_run_ids)
            if run.get("reply_to_run_id"):
                pending_run_ids.append(run["reply_to_run_id"])
            seen_runs = set()
            while pending_run_ids:
                prior_run_id = pending_run_ids.pop()
                if prior_run_id in seen_runs:
                    continue
                seen_runs.add(prior_run_id)
                allowed_run_ids.add(prior_run_id)
                try:
                    reply_run_id = self.run(identifier, prior_run_id).get("reply_to_run_id")
                except FileNotFoundError:
                    continue
                if reply_run_id:
                    pending_run_ids.append(reply_run_id)
            history = [{"role": entry["role"], "content": entry["content"]}
                       for entry in project["messages"]
                       if lineage_unknown or not entry.get("run_id") or entry["run_id"] in allowed_run_ids]
        temp = folder / "revisions" / f".build-{run_id}"
        try:
            temp.mkdir(mode=0o700)
            if self._worker is None:
                worker = self.cad.worker("local" if "manual" in run else run.get("cad_backend", "local"))
            else:
                worker = self._worker

            if "manual" in run:
                if parent:
                    self.model_bytes(identifier, parent["id"])
                with self._lock(identifier):
                    run.update(phase="building", updated_at=_now())
                    _save(path, run)
                result = build_manual(design=run["manual"], output=temp, worker=worker,
                                      base=self.design_base(run["manual"], identifier))
                if "reviewed_change" in run:
                    reviewed = dict(run["reviewed_change"])
                    measurements = result["report"]["measurements"]
                    check_size(reviewed["size_mm"], measurements)
                    if "constraint" in reviewed:
                        reviewed["constraint_result"] = check_constraint(run["manual"], measurements, reviewed["constraint"])
            else:
                result = self._assistant_result(identifier, run_id, run, folder, parent, history, worker, temp, path)
            if not isinstance(result, dict) or result.get("state") not in ("ready", "needs_input", "failed"):
                raise RuntimeError("The assistant returned an invalid result")
            reply = result.get("message")
            if not isinstance(reply, str) or not reply.strip() or len(reply) > MAX_MESSAGE_CHARS:
                raise RuntimeError("The assistant returned an invalid message")
            diagnostics = result.get("diagnostics", [])
            if diagnostics:
                _save(folder / "runs" / f".{run_id}.diagnostics", {"attempts": diagnostics})
            revision = None
            if result["state"] == "ready":
                model, mesh, step = temp / "model.sc", temp / "model.stl", temp / "model.step"
                if any(p.is_symlink() or not p.is_file() or p.stat().st_size == 0 for p in (model, mesh)):
                    raise ValueError("The CAD worker did not produce a model and mesh")
                if model.stat().st_size > 32 * 1024 * 1024 or mesh.stat().st_size > 64 * 1024 * 1024:
                    raise ValueError("The generated model or mesh exceeds the size limit")
                if step.is_symlink() or (step.exists() and step.stat().st_size > 32 * 1024 * 1024):
                    raise ValueError("The generated STEP export is invalid")
                design_brief = result.get("design_brief")
                if design_brief is not None and (not isinstance(design_brief, str) or not design_brief.strip() or len(design_brief) > 1000):
                    raise ValueError("The design brief is invalid")
                visual_review = temp / "visual-review.png"
                visual_review_content = None
                if visual_review.is_symlink() or visual_review.exists():
                    if not visual_review.is_file():
                        raise ValueError("The visual review image is invalid")
                    with visual_review.open("rb") as stream:
                        visual_review_content = stream.read(4 * 1024 * 1024 + 1)
                    if (len(visual_review_content) > 4 * 1024 * 1024
                            or not visual_review_content.startswith(b"\x89PNG\r\n\x1a\n")):
                        raise ValueError("The visual review image is invalid")
                program = result.get("program")
                if not isinstance(program, str) or hashlib.sha256(program.encode()).hexdigest() != result.get("program_sha256"):
                    raise ValueError("The generated program did not match its digest")
                (temp / "program.json").write_text(program, encoding="utf-8")
                revision_id = uuid.uuid4().hex
                report = result.get("report") or {}
                if not isinstance(report, dict):
                    raise ValueError("The CAD worker report is invalid")
                preview = report.get("preview")
                preview_digest = hashlib.sha256(json.dumps(preview, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest() if preview is not None else None
                old_features = {item.get("name"): item for item in (parent or {}).get("features", []) if isinstance(item, dict)}
                features = report.get("features", [])
                if not isinstance(features, list):
                    raise ValueError("The CAD worker feature list is invalid")
                current_features = {item["name"]: item for item in features if isinstance(item, dict) and item.get("name")}
                changed_features = {
                    "Added": sorted(current_features.keys() - old_features.keys()),
                    "Removed": sorted(old_features.keys() - current_features.keys()),
                    "Changed": sorted(name for name in current_features.keys() & old_features.keys()
                                      if current_features[name] != old_features[name]),
                }
                revision = {"id": revision_id, "parent_id": run["parent_revision_id"], "run_id": run_id,
                            "parent_source_sha256": run["parent_source_sha256"],
                            "source_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
                            "mesh_sha256": hashlib.sha256(mesh.read_bytes()).hexdigest(),
                            "program_sha256": result["program_sha256"], "report": report,
                            "measurements": report.get("measurements", {}),
                            "features": features, "preview": preview, "preview_sha256": preview_digest,
                            "checks": report.get("checks", []), "changed_features": changed_features,
                            "created_at": _now()}
                if "manual" in run:
                    revision.update(origin="manual", manual=run["manual"])
                    if "reviewed_change" in run:
                        revision["reviewed_change"] = reviewed
                if step.is_file() and step.stat().st_size > 0:
                    revision["step_sha256"] = hashlib.sha256(step.read_bytes()).hexdigest()
                if design_brief is not None:
                    revision["design_brief"] = design_brief
                if visual_review_content is not None:
                    revision["visual_review_sha256"] = hashlib.sha256(visual_review_content).hexdigest()
                os.replace(temp, folder / "revisions" / revision_id)
            with self._lock(identifier):
                run = self.run(identifier, run_id)
                if "elapsed_seconds" in result:
                    run["elapsed_seconds"] = result["elapsed_seconds"]
                run.update(result_state=result["state"], message=reply, revision_id=revision["id"] if revision else None, updated_at=_now())
                _save(path, run)
                project = self.get(identifier)
                if "manual" in run:
                    project["name"] = run["manual"]["name"]
                else:
                    project["messages"].extend(({"role": "user", "content": run["message_input"], "run_id": run_id},
                                                {"role": "assistant", "content": reply, "run_id": run_id}))
                if revision:
                    project["revisions"].append(revision)
                project["updated_at"] = _now()
                _save(folder / "project.json", project)
                run.update(state=result["state"], result_state=result["state"], phase="complete", message=reply,
                           revision_id=revision["id"] if revision else None, updated_at=_now())
                _save(path, run)
        except Exception as error:
            with self._lock(identifier):
                run = self.run(identifier, run_id)
                message = "Enmesh could not finish this request. You can retry or edit your description."
                if "manual" in run:
                    message = "SolidCraft could not build one closed part. Review the sketch, depth and feature overlap."
                if isinstance(error, CadWorkerTimeout):
                    message = "SolidCraft timed out. Try again or simplify the sketch."
                if isinstance(error, FeatureError):
                    message = str(error)
                if run.get("parent_revision_id"):
                    message += " Your previous revision is available."
                run.update(state="failed", phase="failed", message=message, updated_at=_now())
                _save(path, run)
        finally:
            shutil.rmtree(temp, ignore_errors=True)

    def _assistant_result(self, identifier, run_id, run, folder, parent, history, worker, temp, path):
        if parent is None:
            parent_model = None
            parent_context = None
        else:
            parent_model = folder / "revisions" / parent["id"] / "model.sc"
            if hashlib.sha256(parent_model.read_bytes()).hexdigest() != run["parent_source_sha256"]:
                raise ValueError("The parent revision changed before the design started")
            prior_program = parent_model.parent / "program.json"
            program = prior_program.read_text(encoding="utf-8") if prior_program.is_file() and not prior_program.is_symlink() else None
            if program and hashlib.sha256(program.encode()).hexdigest() != parent.get("program_sha256"):
                raise ValueError("The parent design program changed")
            parent_report = parent.get("report") if isinstance(parent.get("report"), dict) else {}
            parent_context = ({"measurements": parent.get("measurements", {}),
                               "features": parent.get("features", []),
                               "parameters": parent_report.get("parameters", []),
                               "checks": parent.get("checks", []),
                               "source_sha256": parent["source_sha256"], "program": program}
                              if isinstance(parent.get("report"), dict) else None)
        if self._design_fn is None:
            from .adviser import run_design
            design = run_design
        else:
            design = self._design_fn
        preserved_context = {}
        if parent is not None and isinstance(parent.get("design_brief"), str):
            preserved_context["design_brief"] = parent["design_brief"]
        if parent is not None and isinstance(parent.get("visual_review_sha256"), str):
            preserved_context["visual_review_sha256"] = parent["visual_review_sha256"]
        if preserved_context:
            if parent_context is None:
                parent_context = worker.inspect(parent_model)
            if not isinstance(parent_context, dict):
                raise ValueError("The parent model inspection is invalid")
            parent_context = {**parent_context, **preserved_context}

        def progress(event: dict) -> None:
            with self._lock(identifier):
                current = self.run(identifier, run_id)
                if current["state"] not in RUN_STATES:
                    return
                current.update(phase=event.get("phase", current["phase"]), attempt=event.get("attempt", current["attempt"]), updated_at=_now())
                if "elapsed_seconds" in event:
                    current["elapsed_seconds"] = event["elapsed_seconds"]
                _save(path, current)

        return design(message=run["message_input"], history=history, parent_model=parent_model,
                        parent_context=parent_context, output=temp, worker=worker, progress=progress)

    def save_desktop_revision(self, project_id: str, parent_id: str, source: bytes,
                              save_id: str, *, expected_head: str) -> dict:
        """Publish an inspected desktop edit as an immutable child revision."""
        from .cad_worker import MAX_DOCUMENT

        if not isinstance(parent_id, str) or not PROJECT_ID.fullmatch(parent_id):
            raise ValueError("Invalid parent revision ID")
        if not isinstance(expected_head, str) or not PROJECT_ID.fullmatch(expected_head):
            raise ValueError("Invalid expected head revision ID")
        if not isinstance(save_id, str) or not PROJECT_ID.fullmatch(save_id):
            raise ValueError("Invalid save ID")
        if not isinstance(source, bytes) or not source or len(source) > MAX_DOCUMENT:
            raise ValueError("SolidCraft document must be between 1 byte and 32 MiB")

        folder = self._folder(project_id)
        source_sha256 = hashlib.sha256(source).hexdigest()
        with self._lock(project_id):
            project = self.get(project_id)
            previous = next((revision for revision in project["revisions"]
                             if revision.get("desktop_save_id") == save_id), None)
            if previous is not None:
                if (previous.get("parent_id") != parent_id
                        or previous.get("expected_head") != expected_head
                        or previous["source_sha256"] != source_sha256):
                    raise ProjectRequestConflictError("Save ID belongs to another desktop edit")
                self.model_bytes(project_id, previous["id"])
                return previous

            parent = next((revision for revision in project["revisions"]
                           if revision["id"] == parent_id), None)
            if parent is None:
                raise FileNotFoundError("Parent revision not found")
            if project["revisions"][-1]["id"] != expected_head:
                raise ProjectRequestConflictError("A newer revision exists. Reopen the model before saving")
            if any(self.run(project_id, path.stem).get("state") in RUN_STATES
                   for path in (folder / "runs").glob("*.json") if RUN_ID.fullmatch(path.stem)):
                raise ProjectBusyError("A design is already running in this project")
            self.model_bytes(project_id, parent_id)
            if source_sha256 == parent["source_sha256"]:
                raise ValueError("The SolidCraft model has no changes to save")

            revision_id = uuid.uuid4().hex
            temp = folder / "revisions" / f".desktop-{revision_id}"
            temp.mkdir(mode=0o700)
            try:
                model = temp / "model.sc"
                mesh = temp / "model.stl"
                with model.open("wb") as stream:
                    stream.write(source)
                    stream.flush()
                    os.fsync(stream.fileno())
                worker = self._worker or self.cad.worker()
                report = worker.export_mesh(model, mesh)
                if not isinstance(report, dict) or not mesh.is_file() or mesh.is_symlink():
                    raise ValueError("The CAD worker did not inspect the desktop edit")
                if not 0 < mesh.stat().st_size <= 64 * 1024 * 1024:
                    raise ValueError("The CAD mesh exceeds the size limit")
                with mesh.open("rb") as stream:
                    os.fsync(stream.fileno())
                features = report.get("features", [])
                if not isinstance(features, list):
                    raise ValueError("The CAD worker feature list is invalid")
                previous_features = {item["name"]: item for item in parent.get("features", [])
                                     if isinstance(item, dict) and item.get("name")}
                current_features = {item["name"]: item for item in features
                                    if isinstance(item, dict) and item.get("name")}
                preview = report.get("preview")
                preview_sha256 = (hashlib.sha256(json.dumps(preview, sort_keys=True, separators=(",", ":"),
                                                           allow_nan=False).encode()).hexdigest()
                                  if preview is not None else None)
                revision = {
                    "id": revision_id, "parent_id": parent_id, "expected_head": expected_head,
                    "desktop_save_id": save_id, "origin": "desktop",
                    "parent_source_sha256": parent["source_sha256"],
                    "source_sha256": source_sha256,
                    "mesh_sha256": hashlib.sha256(mesh.read_bytes()).hexdigest(),
                    "program_sha256": None, "report": report,
                    "measurements": report.get("measurements", {}),
                    "features": features, "preview": preview, "preview_sha256": preview_sha256,
                    "checks": report.get("checks", []),
                    "changed_features": {
                        "Added": sorted(current_features.keys() - previous_features.keys()),
                        "Removed": sorted(previous_features.keys() - current_features.keys()),
                        "Changed": sorted(name for name in current_features.keys() & previous_features.keys()
                                          if current_features[name] != previous_features[name]),
                    },
                    "created_at": _now(),
                }
                revision_folder = folder / "revisions" / revision_id
                (temp / ".desktop-uncommitted").touch(exist_ok=False)
                _sync_directory(temp)
                os.replace(temp, revision_folder)
                _sync_directory(revision_folder.parent)
                project["revisions"].append(revision)
                project["updated_at"] = _now()
                _save(folder / "project.json", project)
                (revision_folder / ".desktop-uncommitted").unlink()
                return revision
            except Exception:
                revision_folder = folder / "revisions" / revision_id
                if revision_folder.is_dir() and not revision_folder.is_symlink():
                    try:
                        committed = self.get(project_id)
                    except (FileNotFoundError, ValueError):
                        committed = None
                    if committed is not None and not any(entry["id"] == revision_id
                                                         for entry in committed["revisions"]):
                        shutil.rmtree(revision_folder)
                        _sync_directory(revision_folder.parent)
                raise
            finally:
                shutil.rmtree(temp, ignore_errors=True)

    def add_message(self, identifier: str, message: str, revision_id: str | None = None) -> dict:
        """Compatibility endpoint using the same native admission as async runs."""
        final = self.start_run(identifier, message, revision_id, uuid.uuid4().hex, wait=True)
        if final["state"] in ("failed", "interrupted"):
            raise RuntimeError(final["message"])
        return self.get(identifier)
