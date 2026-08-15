#!/usr/bin/env python3
"""Run the current profile on the remote end-to-end development bench."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import sys
import tarfile
import tempfile
import time
from typing import Any
from contextlib import suppress
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE_URL = "http://static-lab:8080/api/v1"
PROFILE = Path("/app/portable-arch/profile")
DESTINATION = Path("/app/portable-arch/output/end-to-end-latest")
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_ARTIFACT_BYTES = 128 * 1024 * 1024
TERMINAL_STATES = {"complete", "incomplete", "failed", "canceled"}


class LabError(RuntimeError):
    pass


def request_json(
    method: str,
    path: str,
    *,
    data: bytes | None = None,
    timeout: float = 30,
) -> tuple[int, dict[str, Any]]:
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/x-tar"
    request = Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read()
    except HTTPError as failure:
        status = failure.code
        body = failure.read()
    except URLError as failure:
        raise LabError(f"the remote lab bench is unavailable: {failure.reason}") from failure
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as failure:
        raise LabError("the remote lab bench returned an invalid response") from failure
    if not isinstance(value, dict):
        raise LabError("the remote lab bench returned an invalid response")
    return status, value


def profile_archive() -> bytes:
    if not PROFILE.is_dir() or PROFILE.is_symlink():
        raise LabError(f"{PROFILE} must be a directory")
    with tempfile.NamedTemporaryFile(suffix=".tar") as temporary:
        with tarfile.open(
            fileobj=temporary,
            mode="w",
            format=tarfile.PAX_FORMAT,
            dereference=False,
        ) as archive:
            archive.add(PROFILE, arcname="profile", recursive=True)
        temporary.flush()
        size = Path(temporary.name).stat().st_size
        if size > MAX_ARCHIVE_BYTES:
            raise LabError("the profile archive is too large")
        temporary.seek(0)
        return temporary.read()


def download_artifacts(run_id: str) -> None:
    request = Request(
        BASE_URL + f"/runs/{run_id}/artifacts",
        headers={"Accept": "application/x-tar"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=60) as response:
            body = response.read(MAX_ARTIFACT_BYTES + 1)
    except (HTTPError, URLError):
        print("End-to-end lifecycle artifacts were unavailable.", file=sys.stderr)
        return
    if len(body) > MAX_ARTIFACT_BYTES:
        print("End-to-end lifecycle artifacts were too large.", file=sys.stderr)
        return
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(
        tempfile.mkdtemp(prefix=".end-to-end-", dir=str(DESTINATION.parent))
    )
    try:
        with tempfile.NamedTemporaryFile(suffix=".tar") as temporary:
            temporary.write(body)
            temporary.flush()
            with tarfile.open(temporary.name, mode="r:") as archive:
                total = 0
                for member in archive.getmembers():
                    path = PurePosixPath(member.name)
                    if (
                        path.is_absolute()
                        or any(part in ("", ".", "..") for part in path.parts)
                        or not member.isfile()
                    ):
                        raise LabError("the remote lab bench returned invalid artifacts")
                    total += member.size
                    if total > MAX_ARTIFACT_BYTES:
                        raise LabError("the remote lab bench artifacts are too large")
                    source = archive.extractfile(member)
                    if source is None:
                        raise LabError("the remote lab bench returned unreadable artifacts")
                    destination = staging.joinpath(*path.parts)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with destination.open("xb") as output:
                        shutil.copyfileobj(source, output)
        if DESTINATION.is_symlink() or DESTINATION.is_file():
            DESTINATION.unlink()
        elif DESTINATION.exists():
            shutil.rmtree(DESTINATION)
        os.replace(staging, DESTINATION)
        print(f"End-to-end lifecycle artifacts: {DESTINATION}")
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def cancel(run_id: str) -> None:
    with suppress(Exception):
        request_json("DELETE", f"/runs/{run_id}", timeout=10)


def wait(run_id: str) -> int:
    offset = 0
    interrupted = False

    def interrupt(_signum: int, _frame: Any) -> None:
        nonlocal interrupted
        interrupted = True
        raise KeyboardInterrupt

    previous_int = signal.signal(signal.SIGINT, interrupt)
    previous_term = signal.signal(signal.SIGTERM, interrupt)
    try:
        while True:
            status, payload = request_json(
                "GET", f"/runs/{run_id}/log?offset={offset}", timeout=20
            )
            if status != 200:
                raise LabError("the remote lab bench lost the active run")
            text = payload.get("text")
            next_offset = payload.get("offset")
            state = payload.get("state")
            if not isinstance(text, str) or not isinstance(next_offset, int):
                raise LabError("the remote lab bench returned invalid progress")
            if text:
                print(text, end="", flush=True)
            offset = next_offset
            if state in TERMINAL_STATES:
                download_artifacts(run_id)
                if state == "complete":
                    print("The end-to-end lifecycle and shutdown completed.")
                    return 0
                if state == "canceled":
                    print("End-to-end lifecycle canceled.")
                    return 130
                print("The end-to-end lifecycle ended before completion.")
                return 1 if state == "incomplete" else 2
            time.sleep(2)
    except KeyboardInterrupt:
        if interrupted:
            cancel(run_id)
        print("\nCanceling the end-to-end lifecycle...")
        return 130
    finally:
        signal.signal(signal.SIGINT, previous_int)
        signal.signal(signal.SIGTERM, previous_term)


def main() -> int:
    status, payload = request_json(
        "POST", "/runs", data=profile_archive(), timeout=60
    )
    if status != 201:
        message = payload.get("error")
        raise LabError(
            message if isinstance(message, str) else "the remote lab bench could not start"
        )
    run_id = payload.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise LabError("the remote lab bench returned no run identifier")
    print(
        "Starting one end-to-end lifecycle on the remote lab bench. "
        "The current profile will be built and its serial console streamed. "
        "Keep this command attached until it finishes or you cancel it.",
        flush=True,
    )
    return wait(run_id)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except LabError as failure:
        print(f"End-to-end lifecycle could not run: {failure}", file=sys.stderr)
        raise SystemExit(2)
