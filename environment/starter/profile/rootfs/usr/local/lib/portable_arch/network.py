import http.client
import json
from pathlib import Path
import subprocess
import time
import uuid


def connect(settings, deadline: float) -> None:
    saved = json.loads(
        Path("/var/lib/portable-arch/radio.json").read_text(encoding="utf-8")
    )
    station = saved.get("name")
    expected_ifindex = saved.get("ifindex")
    if not isinstance(station, str) or not isinstance(expected_ifindex, int):
        raise RuntimeError("prepared wireless interface is unavailable")
    current = Path(f"/sys/class/net/{station}/ifindex")
    if not current.exists() or int(current.read_text()) != expected_ifindex:
        raise RuntimeError("prepared wireless interface changed")
    result = subprocess.run(
        ["iwctl", "--dont-ask", "station", station, "connect", settings.ssid],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        timeout=min(35, max(1, deadline - time.monotonic())), check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stdout.strip() or "wireless association failed")


def post(settings, path: str, body: dict, deadline: float) -> dict:
    payload = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
    connection = http.client.HTTPConnection(
        settings.host,
        settings.port,
        timeout=min(settings.http, max(0.1, deadline - time.monotonic())),
    )
    try:
        headers = {
            "Connection": "close", "Content-Type": "application/json",
            "Idempotency-Key": uuid.uuid4().hex,
        }
        connection.request("POST", path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        if not 200 <= response.status < 300:
            raise RuntimeError(
                f"HTTP {response.status}: {raw.decode(errors='replace')}"
            )
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise RuntimeError("API returned non-object JSON")
        return value
    finally:
        connection.close()
