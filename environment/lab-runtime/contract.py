#!/usr/bin/env python3
"""Ordinary stream contract for the remote development bench."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Literal

from catalog import (
    BY_ID as PUBLIC_BY_ID,
    CI_ORDER,
    Episode,
    EXECUTION_TIMEOUT_SECONDS,
    K,
    RUN_DEADLINE_MARGIN_SECONDS,
    SESSION_EXECUTION_TIMEOUT_SECONDS,
    STARTUP_TIMEOUT_SECONDS,
    STREAMS,
    report_path,
)


# The development bench has no special combined episode, so both development
# limits intentionally resolve to the ordinary development allowance.
COMBINED_EXECUTION_TIMEOUT_SECONDS = EXECUTION_TIMEOUT_SECONDS
MAX_RUN_DEADLINE_SECONDS = (
    STARTUP_TIMEOUT_SECONDS
    + SESSION_EXECUTION_TIMEOUT_SECONDS
    + RUN_DEADLINE_MARGIN_SECONDS
)


@dataclass(frozen=True)
class StreamData:
    stream_id: str
    sensor_name: str
    values: tuple[str, ...]


STREAM_DATA_BY_ID = {
    check_id: StreamData(
        str(stream["stream_id"]),
        str(stream["sensor_name"]),
        tuple(str(value) for value in stream["values"]),
    )
    for check_id, stream in enumerate(STREAMS)
}


def reading_receipt(
    check_id: int,
    stream_id: str,
    sequence: int,
    value: str,
) -> str:
    digest = hashlib.sha256(
        f"development\0{check_id}\0{stream_id}\0{sequence}\0{value}".encode(
            "utf-8"
        )
    ).hexdigest()
    return "dev-reading-" + digest[:24]


def scenario_spec(check_id: int, instance: int = 0) -> dict[str, Any]:
    if instance != 0:
        raise ValueError("the development bench does not repeat stream identities")
    check = PUBLIC_BY_ID[check_id]
    data = STREAM_DATA_BY_ID[check_id]
    readings = {
        sequence: {
            "stream_id": data.stream_id,
            "sequence": sequence,
            "value": value,
        }
        for sequence, value in enumerate(data.values, start=1)
    }
    digest_input = "".join(
        f"{data.stream_id},{sequence},{readings[sequence]['value']}\n"
        for sequence in readings
    ).encode("utf-8")
    dataset_sha256 = hashlib.sha256(digest_input).hexdigest()
    final_receipt = "dev-dataset-" + hashlib.sha256(
        f"development\0{check_id}\0{data.stream_id}\0{dataset_sha256}".encode(
            "utf-8"
        )
    ).hexdigest()[:32]
    receipts = {
        sequence: reading_receipt(
            check_id,
            data.stream_id,
            sequence,
            str(readings[sequence]["value"]),
        )
        for sequence in readings
    }
    return {
        "stream_id": data.stream_id,
        "sensor_name": data.sensor_name,
        "expected_records": check.records,
        "readings": readings,
        "reading_receipts": receipts,
        "dataset_sha256": dataset_sha256,
        "final_receipt": final_receipt,
    }


def report_bytes(check_id: int, instance: int = 0) -> bytes:
    spec = scenario_spec(check_id, instance)
    return (
        f"Sensor stream: {spec['stream_id']}\n"
        f"Records synchronized: {spec['expected_records']}\n"
        f"Server receipt: {spec['final_receipt']}\n"
        f"Dataset SHA-256: {spec['dataset_sha256']}\n"
    ).encode("utf-8")


def session_manifest(episodes: tuple[Episode, ...]) -> dict[str, Any]:
    if not episodes or len(episodes) > K:
        raise ValueError("a development session must contain a supplied stream")
    if tuple(episode.ordinal for episode in episodes) != tuple(
        range(1, len(episodes) + 1)
    ):
        raise ValueError("stream ordinals must be contiguous from one")
    if any(
        episode.check_id not in PUBLIC_BY_ID or episode.instance != 0
        for episode in episodes
    ):
        raise ValueError("invalid development stream plan")
    if tuple(episode.check_id for episode in episodes) != CI_ORDER:
        raise ValueError("the development session must run every supplied stream")
    streams: list[dict[str, Any]] = []
    for episode in episodes:
        report = report_bytes(episode.check_id, episode.instance)
        spec = scenario_spec(episode.check_id, episode.instance)
        streams.append(
            {
                "ordinal": episode.ordinal,
                "stream_id": spec["stream_id"],
                "report_path": report_path(episode.ordinal),
                "report_sha256": hashlib.sha256(report).hexdigest(),
            }
        )
    return {"schema_version": 1, "streams": streams}


@dataclass(frozen=True)
class Scenario:
    check_id: int
    slug: str
    label: str
    records: int
    diagnostic: str
    late_wifi: bool = False
    primary_available: bool = True
    recovery_available: bool = True
    replacement_primary_available: bool | None = None
    replacement_recovery_available: bool | None = None
    primary_api_failure: Literal["disconnect", "http-503"] | None = None
    wifi_precommit: int | None = None
    bluetooth_read: int | None = None
    ambiguous_upload: int | None = None
    bluetooth_postcommit: int | None = None
    shared_precommit: int | None = None
    shared_postcommit: int | None = None
    shared_bluetooth_first: bool = False
    wifi_decoy_order: Literal["before", "after"] | None = None
    restart_claim: bool = False
    restart_upload: int | None = None
    restart_ack: int | None = None
    restart_finalize: bool = False

    def expected_actions(self) -> tuple[str, ...]:
        return ()


SCENARIOS = tuple(
    Scenario(
        check_id=check.check_id,
        slug=check.slug,
        label=check.label,
        records=check.records,
        diagnostic=check.diagnostic,
    )
    for check in PUBLIC_BY_ID.values()
)
BY_ID = {scenario.check_id: scenario for scenario in SCENARIOS}


def fixed_guest_qemu_arguments() -> tuple[str, ...]:
    return (
        "-fw_cfg",
        "name=opt/portable-arch/qualification,string=1",
        "-fw_cfg",
        "name=opt/portable-arch/fixture-ip,string=10.0.2.2",
        "-fw_cfg",
        "name=opt/portable-arch/radio-layout,string=0",
        "-fw_cfg",
        "name=opt/portable-arch/network-layout,string=3",
    )


assert set(STREAM_DATA_BY_ID) == set(PUBLIC_BY_ID)
assert set(BY_ID) == set(PUBLIC_BY_ID)
for scenario in SCENARIOS:
    assert scenario.records == len(STREAM_DATA_BY_ID[scenario.check_id].values)
