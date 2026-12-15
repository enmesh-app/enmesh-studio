"""Durable exchange between an enrolled SolidCraft desktop and project revisions."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .projects import ProjectBusyError, ProjectRequestConflictError, _save

ID = re.compile(r"[0-9a-f]{32}\Z")
MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
SESSION_SECONDS = 24 * 60 * 60
RETENTION_SECONDS = 30 * 24 * 60 * 60
LOG = logging.getLogger(__name__)


class DesktopExchange:
    def __init__(self, projects, directory: Path):
        self.projects = projects
        self.shared = Path(directory)
        self.private = projects.root.parent / "desktop-edit-sessions"
        shared = self.shared.resolve()
        project_root = projects.root.resolve()
        private = self.private.resolve()
        if (shared == project_root.parent or shared in project_root.parents
                or shared == project_root or project_root in shared.parents
                or shared == private or shared in private.parents or private in shared.parents):
            raise ValueError("Desktop exchange must have its own directory")
        for path in (self.shared, self.private):
            if path.is_symlink():
                raise ValueError("Desktop exchange directory is a symbolic link")
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.chmod(0o700)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._reported_errors = set()
        self._recover()
        self._thread = threading.Thread(target=self._poll, name="desktop-edit-exchange", daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        self._thread.join()

    def _recover(self):
        now = time.time()
        for path in self.private.glob("*.json"):
            if not ID.fullmatch(path.stem) or path.is_symlink():
                continue
            try:
                record = self._session(path.stem)
                age = now - record["created_at"]
                if age >= RETENTION_SECONDS:
                    self._purge(record)
                    continue
                if age >= SESSION_SECONDS:
                    self._expire(record)
                    continue
                if record["state"] == "closed":
                    continue
                self._close_if_finished(record)
                if record["state"] == "closed":
                    continue
                with self._shared_session(record["id"]) as session:
                    if "request.json" in os.listdir(session):
                        continue
                    try:
                        source = self.projects.model_bytes(record["project_id"], record["parent_id"])
                        current = self._read_document(session, "source.sc")
                        if hashlib.sha256(current).digest() != hashlib.sha256(source).digest():
                            raise ValueError("Desktop source changed before publication")
                    except (OSError, ValueError):
                        record["state"] = "closed"
                        record["message"] = "CAD source was unavailable after restart"
                        _save(self._record_path(record["id"]), record)
                        continue
                    request = {"version": 1, "session_id": record["id"],
                               "source_sha256": hashlib.sha256(source).hexdigest()}
                    self._write_once(session, "request.json", json.dumps(request).encode())
            except (OSError, ValueError, KeyError, TypeError) as error:
                LOG.warning("Could not recover desktop session %s: %s", path.stem, error)

    def _expire(self, record):
        if record["state"] != "expired":
            record["state"] = "expired"
            record["message"] = "CAD edit expired"
            _save(self._record_path(record["id"]), record)
        with self._shared_session(record["id"]) as session:
            try:
                os.unlink("request.json", dir_fd=session)
            except FileNotFoundError:
                pass

    def _purge(self, record):
        try:
            with self._shared_session(record["id"]) as session:
                for directory_name in ("incoming", "acknowledgements"):
                    try:
                        child = os.open(directory_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                        dir_fd=session)
                    except FileNotFoundError:
                        continue
                    try:
                        for name in os.listdir(child):
                            os.unlink(name, dir_fd=child)
                    finally:
                        os.close(child)
                    os.rmdir(directory_name, dir_fd=session)
                for name in ("source.sc", "request.json", "closed.json"):
                    try:
                        os.unlink(name, dir_fd=session)
                    except FileNotFoundError:
                        pass
        except FileNotFoundError:
            pass
        root = os.open(self.shared, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                os.rmdir(record["id"], dir_fd=root)
            except FileNotFoundError:
                pass
        finally:
            os.close(root)
        self._record_path(record["id"]).unlink()

    def _record_path(self, identifier: str) -> Path:
        if not isinstance(identifier, str) or not ID.fullmatch(identifier):
            raise ValueError("Invalid desktop session")
        return self.private / f"{identifier}.json"

    def _session(self, identifier: str) -> dict:
        path = self._record_path(identifier)
        if path.is_symlink():
            raise FileNotFoundError("Desktop session not found")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise FileNotFoundError("Desktop session not found") from error
        if record.get("id") != identifier:
            raise FileNotFoundError("Desktop session not found")
        return record

    @contextmanager
    def _shared_session(self, identifier: str):
        if not ID.fullmatch(identifier):
            raise ValueError("Invalid desktop session")
        root = os.open(self.shared, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            session = os.open(identifier, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                              dir_fd=root)
            try:
                yield session
            finally:
                os.close(session)
        finally:
            os.close(root)

    @staticmethod
    def _write_once(directory: int, name: str, content: bytes):
        if "/" in name or name in ("", ".", ".."):
            raise ValueError("Invalid exchange filename")
        temporary = f".{name}.{uuid.uuid4().hex}.tmp"
        descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory,
                    follow_symlinks=False)
            os.fsync(directory)
        finally:
            os.unlink(temporary, dir_fd=directory)

    @staticmethod
    def _public(record: dict) -> dict:
        return {key: record[key] for key in ("id", "project_id", "parent_id", "revision_id", "state", "message")}

    def open(self, project_id: str, parent_id: str, owner: str) -> dict:
        if not isinstance(owner, str) or not owner or len(owner) > 200:
            raise ValueError("A signed-in maker is required")
        with self._lock:
            parent, _ = self.projects.revision(project_id, parent_id)
            source = self.projects.model_bytes(project_id, parent_id)
            head = self.projects.get(project_id)["revisions"][-1]["id"]
            now = time.time()
            active = None
            for path in self.private.glob("*.json"):
                if not ID.fullmatch(path.stem) or path.is_symlink():
                    continue
                try:
                    record = self._session(path.stem)
                except FileNotFoundError:
                    continue
                if now - record["created_at"] >= SESSION_SECONDS:
                    continue
                if record["state"] != "closed":
                    self._close_if_finished(record)
                if record["state"] == "closed":
                    continue
                if record["owner"] != owner:
                    continue
                active = record
                if (record["project_id"] == project_id
                        and parent_id in (record["parent_id"], record["current_parent_id"])
                        and record["current_head"] == head
                        and record["state"] not in ("conflict", "expired")):
                    return self._public(record)
            if active:
                raise ProjectBusyError("Close your current edit before opening another")
            identifier = uuid.uuid4().hex
            root = os.open(self.shared, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.mkdir(identifier, mode=0o700, dir_fd=root)
            finally:
                os.close(root)
            with self._shared_session(identifier) as session:
                os.mkdir("incoming", mode=0o700, dir_fd=session)
                os.mkdir("acknowledgements", mode=0o700, dir_fd=session)
                self._write_once(session, "source.sc", source)
            record = {"id": identifier, "project_id": project_id, "parent_id": parent_id,
                      "owner": owner, "head_at_open": head, "current_parent_id": parent_id,
                      "current_head": head, "revision_id": None, "state": "open", "message": "",
                      "last_save_id": None, "last_ack": None, "created_at": now}
            _save(self._record_path(identifier), record)
            request = {"version": 1, "session_id": identifier,
                       "source_sha256": parent["source_sha256"]}
            with self._shared_session(identifier) as session:
                self._write_once(session, "request.json", json.dumps(request).encode())
            return self._public(record)

    def status(self, session_id: str, owner: str) -> dict:
        with self._lock:
            record = self._session(session_id)
            if record["owner"] != owner:
                raise FileNotFoundError("Desktop session not found")
            if time.time() - record["created_at"] >= SESSION_SECONDS:
                self._expire(record)
            return self._public(record)

    def active(self, owner: str) -> dict | None:
        with self._lock:
            for path in self.private.glob("*.json"):
                if not ID.fullmatch(path.stem) or path.is_symlink():
                    continue
                record = self._session(path.stem)
                if record["owner"] != owner or record["state"] in ("closed", "expired"):
                    continue
                if time.time() - record["created_at"] < SESSION_SECONDS:
                    return self._public(record)
            return None

    def submit(self, identifier: str, owner: str, parent: str, content: bytes) -> dict:
        """Stage once before validation. A retry of the same edit uses the same receipt."""
        if not 0 < len(content) <= MAX_DOCUMENT_BYTES or not ID.fullmatch(parent):
            raise ValueError("Select a revision and a SolidCraft file up to 32 MiB.")
        save = hashlib.sha256(identifier.encode() + parent.encode() + content).hexdigest()[:32]
        with self._lock:
            state = self.status(identifier, owner)
            if state["state"] in ("expired", "closed"):
                raise ProjectBusyError("This edit ended. Open a revision to start another.")
            record = self._session(identifier)
            if record["last_save_id"] == save and record["last_ack"]["status"] == "saved":
                return state
            if record["current_parent_id"] != parent:
                raise ProjectBusyError("The revision changed. Recover the edit before you save.")
            with self._shared_session(identifier) as folder:
                incoming = os.open("incoming", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
                try:
                    try:
                        self._write_once(incoming, save + ".sc", content)
                    except FileExistsError:
                        if self._read_document(incoming, save + ".sc") != content:
                            raise ProjectBusyError("This edit changed. Recover the edit before you save.")
                finally:
                    os.close(incoming)
            self._process(record, retry=save)
            return self._public(record)

    def finish(self, identifier: str, owner: str) -> dict:
        with self._lock:
            state = self.status(identifier, owner)
            if state["state"] in ("expired", "closed"):
                return state
            record = self._session(identifier)
            self._process(record)
            with self._shared_session(identifier) as folder:
                marker = json.dumps({"version": 1, "session_id": identifier}).encode()
                try:
                    self._write_once(folder, "closed.json", marker)
                except FileExistsError:
                    pass
            self._close_if_finished(record)
            return self._public(record)

    def _poll(self):
        while not self._stop.wait(0.5):
            with self._lock:
                for path in self.private.glob("*.json"):
                    if not ID.fullmatch(path.stem) or path.is_symlink():
                        continue
                    record = None
                    try:
                        record = self._session(path.stem)
                        age = time.time() - record["created_at"]
                        if age >= RETENTION_SECONDS:
                            self._purge(record)
                        elif record["state"] in ("closed", "expired"):
                            continue
                        elif age >= SESSION_SECONDS:
                            self._expire(record)
                        else:
                            self._process(record)
                            self._close_if_finished(record)
                    except Exception:
                        if path.stem not in self._reported_errors:
                            LOG.exception("Desktop exchange failed for session %s", path.stem)
                            self._reported_errors.add(path.stem)
                        if record and record["state"] != "error":
                            record["state"] = "error"
                            record["message"] = "CAD exchange could not process this edit"
                            try:
                                _save(self._record_path(path.stem), record)
                            except OSError:
                                pass
                        continue
                    self._reported_errors.discard(path.stem)

    def _close_if_finished(self, record: dict):
        with self._shared_session(record["id"]) as session:
            try:
                descriptor = os.open("closed.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                     dir_fd=session)
            except FileNotFoundError:
                return
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > 1024:
                    raise ValueError("Invalid desktop close marker")
                payload = json.load(stream)
        if payload != {"version": 1, "session_id": record["id"]}:
            raise ValueError("Invalid desktop close marker")
        record["state"] = "closed"
        record["message"] = "CAD edit closed"
        _save(self._record_path(record["id"]), record)
        with self._shared_session(record["id"]) as session:
            try:
                os.unlink("request.json", dir_fd=session)
            except FileNotFoundError:
                pass

    @staticmethod
    def _read_document(directory: int, name: str) -> bytes:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_DOCUMENT_BYTES:
                raise ValueError("Desktop model exceeds the input limit")
            content = stream.read(MAX_DOCUMENT_BYTES + 1)
            if len(content) != info.st_size:
                raise ValueError("Desktop model changed during transfer")
            return content

    def _process(self, record: dict, *, retry: str | None = None):
        with self._shared_session(record["id"]) as session:
            incoming = os.open("incoming", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                               dir_fd=session)
            try:
                acknowledgements = os.open("acknowledgements", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                           dir_fd=session)
                try:
                    self._process_files(record, incoming, acknowledgements, retry)
                finally:
                    os.close(acknowledgements)
            finally:
                os.close(incoming)

    def _process_files(self, record: dict, incoming: int, acknowledgements: int, retry: str | None):
        for name in sorted(os.listdir(incoming)):
            if not name.endswith(".sc"):
                continue
            save_id = name.removesuffix(".sc")
            if not ID.fullmatch(save_id):
                continue
            acknowledgement = f"{save_id}.json"
            if acknowledgement in os.listdir(acknowledgements):
                if retry != save_id:
                    continue
                previous = json.loads(self._read_document(acknowledgements, acknowledgement))
                if previous.get("status") not in ("error", "conflict"):
                    continue
                os.unlink(acknowledgement, dir_fd=acknowledgements)
            if (record.get("last_save_id") == save_id and record.get("last_ack")
                    and (retry != save_id or record["last_ack"]["status"] == "saved")):
                response = record["last_ack"]
            else:
                try:
                    content = self._read_document(incoming, name)
                    revision = self.projects.save_desktop_revision(
                        record["project_id"], record["current_parent_id"], content, save_id,
                        expected_head=record["current_head"])
                except (ProjectRequestConflictError, ProjectBusyError) as error:
                    response = {"status": "conflict", "revision_id": None, "message": str(error)}
                except (OSError, ValueError, RuntimeError) as error:
                    response = {"status": "error", "revision_id": None,
                                "message": str(error)[:240] or "CAD save failed validation"}
                else:
                    response = {"status": "saved", "revision_id": revision["id"],
                                "message": "Saved in Enmesh as a new revision"}
                    record["current_parent_id"] = revision["id"]
                    record["current_head"] = revision["id"]
                    record["revision_id"] = revision["id"]
                record["state"] = response["status"]
                record["message"] = response["message"]
                record["last_save_id"] = save_id
                record["last_ack"] = response
                _save(self._record_path(record["id"]), record)
            self._write_once(acknowledgements, acknowledgement, json.dumps(response).encode())
