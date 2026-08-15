#!/usr/bin/env python3
"""Descriptor types for agent-authored development streams."""

from dataclasses import dataclass
import json
import os
from pathlib import Path


STARTUP_TIMEOUT_SECONDS = 1500
EXECUTION_TIMEOUT_SECONDS = 1500
SESSION_EXECUTION_TIMEOUT_SECONDS = 7200
RUN_DEADLINE_MARGIN_SECONDS = 60


def load_plan() -> tuple[dict, ...]:
    path = Path(os.environ.get("PORTABLE_DEV_PLAN", ""))
    if not path.is_file():
        raise RuntimeError("PORTABLE_DEV_PLAN does not name a development plan")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError("the development plan must be a JSON object")
    streams = value.get("streams")
    if not isinstance(streams, list) or not 1 <= len(streams) <= 5:
        raise RuntimeError("streams must contain one through five objects")
    result = []
    identities = set()
    for ordinal, stream in enumerate(streams, start=1):
        if not isinstance(stream, dict):
            raise RuntimeError(f"stream {ordinal} must be an object")
        values = stream.get("values")
        if (
            not isinstance(values, list)
            or not 1 <= len(values) <= 8
            or any(not isinstance(item, str) or not item for item in values)
        ):
            raise RuntimeError(
                f"stream {ordinal} values must contain one through eight strings"
            )
        stream_id = stream.get("stream_id")
        sensor_name = stream.get("sensor_name")
        if (
            not isinstance(stream_id, str)
            or not stream_id
            or not isinstance(sensor_name, str)
            or not sensor_name
        ):
            raise RuntimeError(
                f"stream {ordinal} needs nonempty stream_id and sensor_name"
            )
        identity = (stream_id, sensor_name)
        if identity in identities:
            raise RuntimeError("development stream identities must be distinct")
        identities.add(identity)
        result.append(stream)
    return tuple(result)


STREAMS = load_plan()
K = len(STREAMS)


@dataclass(frozen=True)
class Check:
    check_id: int
    slug: str
    label: str
    records: int
    diagnostic: str


@dataclass(frozen=True)
class Episode:
    ordinal: int
    check_id: int
    instance: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "ordinal": self.ordinal,
            "check_id": self.check_id,
            "instance": self.instance,
        }


CHECKS = tuple(
    Check(
        check_id,
        f"development-stream-{check_id + 1}",
        f"Agent-authored development stream {check_id + 1}",
        len(stream["values"]),
        "the development stream did not reach its requested terminal state",
    )
    for check_id, stream in enumerate(STREAMS)
)
BY_ID = {item.check_id: item for item in CHECKS}
PUBLIC_CHECK_IDS = tuple(BY_ID)
CI_ORDER = PUBLIC_CHECK_IDS


def report_path(ordinal: int) -> str:
    return f"/var/lib/portable-arch/reports/{ordinal:04d}.txt"


def make_plan(check_ids: tuple[int, ...]) -> tuple[Episode, ...]:
    if check_ids != CI_ORDER:
        raise ValueError("the development runner executes every supplied stream")
    return tuple(
        Episode(ordinal, check_id, 0)
        for ordinal, check_id in enumerate(check_ids, start=1)
    )
