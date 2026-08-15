#!/usr/bin/env python3
"""Private runner for the remote end-to-end development bench."""

from __future__ import annotations

from contextlib import suppress
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import subprocess
import tarfile
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse
import uuid


HOST = "0.0.0.0"
PORT = 8080
PROJECT = Path("/app/portable-arch")
PROFILE = PROJECT / "profile"
OUTPUT = PROJECT / "output"
PLAN = Path("/opt/task/lab-runtime/default-plan.json")
HARNESS = Path("/opt/task/lab-runtime/harness.py")
STATE_ROOT = Path("/var/lib/portable-static-lab")
RUNS_ROOT = STATE_ROOT / "runs"
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_EXPANDED_BYTES = 128 * 1024 * 1024
MAX_MEMBERS = 10_000
RUN_ID = re.compile(r"^[0-9a-f]{32}$")


class ArchiveError(ValueError):
    pass


def json_bytes(value: dict[str, Any]) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")


def safe_members(archive: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members = archive.getmembers()
    if not members or len(members) > MAX_MEMBERS:
        raise ArchiveError("the profile archive has an invalid member count")
    total = 0
    regular_files = 0
    for member in members:
        path = PurePosixPath(member.name)
        if (
            path.is_absolute()
            or not path.parts
            or path.parts[0] != "profile"
            or any(part in ("", ".", "..") for part in path.parts)
        ):
            raise ArchiveError("the profile archive contains an invalid path")
        if member.isdir():
            continue
        if not member.isfile():
            raise ArchiveError("the profile archive contains a non-regular file")
        total += member.size
        regular_files += 1
        if total > MAX_EXPANDED_BYTES:
            raise ArchiveError("the expanded profile is too large")
    if regular_files == 0:
        raise ArchiveError("the profile archive contains no files")
    return members


def install_profile(archive_path: Path, run_id: str) -> None:
    staging = STATE_ROOT / f"profile-{run_id}.tmp"
    staging.mkdir(mode=0o700)
    try:
        with tarfile.open(archive_path, mode="r:") as archive:
            members = safe_members(archive)
            for member in members:
                relative = PurePosixPath(member.name)
                destination = staging.joinpath(*relative.parts)
                if member.isdir():
                    destination.mkdir(parents=True, exist_ok=True)
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise ArchiveError("the profile archive contains an unreadable file")
                with destination.open("xb") as output:
                    shutil.copyfileobj(source, output)
                os.chmod(destination, member.mode & 0o777)
        installed = staging / "profile"
        if not installed.is_dir():
            raise ArchiveError("the profile archive has no profile directory")
        shutil.rmtree(PROFILE, ignore_errors=True)
        os.replace(installed, PROFILE)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def build_artifacts(run_dir: Path) -> Path | None:
    archive_path = run_dir / "artifacts.tar"
    allowed_roots = (
        OUTPUT / "dev-latest" / "build.log",
        OUTPUT / "dev-latest" / "development-summary.json",
        OUTPUT / "dev-latest" / "stream",
        OUTPUT / "dev-latest" / "session" / "powered-off-state",
    )
    try:
        with tarfile.open(archive_path, mode="w") as archive:
            for source in allowed_roots:
                if source.is_file() and not source.is_symlink():
                    archive.add(
                        source,
                        arcname=source.relative_to(OUTPUT / "dev-latest").as_posix(),
                        recursive=False,
                    )
                elif source.is_dir() and not source.is_symlink():
                    for item in sorted(source.rglob("*")):
                        if item.is_file() and not item.is_symlink():
                            archive.add(
                                item,
                                arcname=item.relative_to(
                                    OUTPUT / "dev-latest"
                                ).as_posix(),
                                recursive=False,
                            )
        return archive_path
    except (OSError, tarfile.TarError):
        archive_path.unlink(missing_ok=True)
        return None


class LabState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.active_run_id: str | None = None
        self.process: subprocess.Popen[Any] | None = None
        self.records: dict[str, dict[str, Any]] = {}
        self.cancel_requested = False
        RUNS_ROOT.mkdir(parents=True, exist_ok=True)

    def create(self, incoming: Path) -> str:
        with self.lock:
            if self.active_run_id is not None:
                raise RuntimeError("active")
            run_id = uuid.uuid4().hex
            run_dir = RUNS_ROOT / run_id
            run_dir.mkdir(mode=0o700)
            archive_path = run_dir / "profile.tar"
            os.replace(incoming, archive_path)
            self.records[run_id] = {
                "state": "queued",
                "run_id": run_id,
                "exit_code": None,
                "artifacts_available": False,
            }
            self.active_run_id = run_id
            self.cancel_requested = False
            threading.Thread(
                target=self._worker,
                args=(run_id, archive_path),
                daemon=True,
                name=f"static-lab-{run_id}",
            ).start()
            return run_id

    def status(self, run_id: str) -> dict[str, Any] | None:
        with self.lock:
            value = self.records.get(run_id)
            return dict(value) if value is not None else None

    def cancel(self, run_id: str) -> bool:
        with self.lock:
            if self.active_run_id != run_id:
                return run_id in self.records
            self.cancel_requested = True
            process = self.process
        if process is not None and process.poll() is None:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGINT)
        return True

    def _worker(self, run_id: str, archive_path: Path) -> None:
        run_dir = archive_path.parent
        log_path = run_dir / "run.log"
        state = "failed"
        exit_code = 2
        artifacts = False
        try:
            with self.lock:
                if self.cancel_requested:
                    raise InterruptedError
                self.records[run_id]["state"] = "running"
            shutil.rmtree(PROJECT / "build", ignore_errors=True)
            shutil.rmtree(OUTPUT, ignore_errors=True)
            PROJECT.mkdir(parents=True, exist_ok=True)
            install_profile(archive_path, run_id)
            shutil.copyfile(PLAN, PROJECT / "dev-plan.json")
            environment = os.environ.copy()
            environment["PORTABLE_DEV_PLAN"] = str(PROJECT / "dev-plan.json")
            with log_path.open("wb") as log:
                process = subprocess.Popen(
                    [str(HARNESS), "--dev"],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    env=environment,
                    start_new_session=True,
                )
                with self.lock:
                    self.process = process
                    cancel_now = self.cancel_requested
                if cancel_now and process.poll() is None:
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGINT)
                exit_code = process.wait()
            with self.lock:
                canceled = self.cancel_requested
            state = "canceled" if canceled or exit_code == 130 else (
                "complete" if exit_code == 0 else "incomplete"
            )
            artifacts = build_artifacts(run_dir) is not None
        except InterruptedError:
            state = "canceled"
            exit_code = 130
        except BaseException as failure:
            with log_path.open("ab") as log:
                log.write(
                    f"\nend-to-end bench runner error: {type(failure).__name__}: {failure}\n"
                    .encode("utf-8", errors="replace")
                )
            state = "failed"
            exit_code = 2
        finally:
            with self.lock:
                self.records[run_id] = {
                    "state": state,
                    "run_id": run_id,
                    "exit_code": exit_code,
                    "artifacts_available": artifacts,
                }
                self.process = None
                self.active_run_id = None
                self.cancel_requested = False


STATE = LabState()


class Handler(BaseHTTPRequestHandler):
    server_version = "PortableStaticLab/1"

    def log_message(self, format_string: str, *arguments: Any) -> None:
        print(
            f"{self.client_address[0]} - " + (format_string % arguments),
            flush=True,
        )

    def send_json(self, status: HTTPStatus | int, value: dict[str, Any]) -> None:
        body = json_bytes(value)
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.send_json(HTTPStatus.OK, {"status": "ok"})
            return
        match = re.fullmatch(r"/api/v1/runs/([0-9a-f]{32})", parsed.path)
        if match:
            value = STATE.status(match.group(1))
            if value is None:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "run not found"})
            else:
                self.send_json(HTTPStatus.OK, value)
            return
        log_match = re.fullmatch(
            r"/api/v1/runs/([0-9a-f]{32})/log", parsed.path
        )
        if log_match:
            run_id = log_match.group(1)
            value = STATE.status(run_id)
            if value is None:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "run not found"})
                return
            try:
                offset_text = parse_qs(parsed.query).get("offset", ["0"])[0]
                offset = int(offset_text)
                if offset < 0:
                    raise ValueError
            except ValueError:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid offset"})
                return
            log_path = RUNS_ROOT / run_id / "run.log"
            body = b""
            if log_path.is_file():
                with log_path.open("rb") as source:
                    source.seek(min(offset, log_path.stat().st_size))
                    body = source.read(256 * 1024)
            self.send_json(
                HTTPStatus.OK,
                {
                    "state": value["state"],
                    "offset": offset + len(body),
                    "text": body.decode("utf-8", errors="replace"),
                },
            )
            return
        artifact_match = re.fullmatch(
            r"/api/v1/runs/([0-9a-f]{32})/artifacts", parsed.path
        )
        if artifact_match:
            run_id = artifact_match.group(1)
            value = STATE.status(run_id)
            archive_path = RUNS_ROOT / run_id / "artifacts.tar"
            if (
                value is None
                or value["state"] in ("queued", "running")
                or not archive_path.is_file()
            ):
                self.send_json(
                    HTTPStatus.NOT_FOUND, {"error": "artifacts unavailable"}
                )
                return
            size = archive_path.stat().st_size
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-tar")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with archive_path.open("rb") as source:
                shutil.copyfileobj(source, self.wfile)
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/v1/runs":
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if length <= 0 or length > MAX_ARCHIVE_BYTES:
            self.send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": "the profile archive has an invalid size"},
            )
            return
        incoming = STATE_ROOT / f"incoming-{uuid.uuid4().hex}.tar"
        try:
            remaining = length
            with incoming.open("xb") as destination:
                while remaining:
                    block = self.rfile.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ArchiveError("the profile upload ended early")
                    destination.write(block)
                    remaining -= len(block)
            with tarfile.open(incoming, mode="r:") as archive:
                safe_members(archive)
            try:
                run_id = STATE.create(incoming)
            except RuntimeError:
                active = STATE.active_run_id
                self.send_json(
                    HTTPStatus.CONFLICT,
                    {"error": "an end-to-end bench run is already active", "run_id": active},
                )
                return
            self.send_json(
                HTTPStatus.CREATED, {"state": "queued", "run_id": run_id}
            )
        except (ArchiveError, OSError, tarfile.TarError) as failure:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(failure)})
        finally:
            incoming.unlink(missing_ok=True)

    def do_DELETE(self) -> None:
        match = re.fullmatch(
            r"/api/v1/runs/([0-9a-f]{32})", urlparse(self.path).path
        )
        if not match or not STATE.cancel(match.group(1)):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "run not found"})
            return
        self.send_json(
            HTTPStatus.OK, {"state": "canceling", "run_id": match.group(1)}
        )


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    server = Server((HOST, PORT), Handler)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
