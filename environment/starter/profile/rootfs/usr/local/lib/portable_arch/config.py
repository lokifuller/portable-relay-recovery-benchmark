from pathlib import Path
from types import SimpleNamespace
import tomllib


def load() -> SimpleNamespace:
    with Path("/etc/portable-arch/provisioning.toml").open("rb") as source:
        v = tomllib.load(source)
    return SimpleNamespace(
        host=v["server"]["host"], port=int(v["server"]["port"]),
        ssid=v["network"]["primary_ssid"],
        reading_uuid=v["bluetooth"]["reading_characteristic_uuid"],
        ack_uuid=v["bluetooth"]["ack_characteristic_uuid"],
        results=Path(v["paths"]["report_file"]),
        workflow=float(v["timeouts"]["workflow_seconds"]),
        http=float(v["timeouts"]["http_seconds"]),
        bluetooth=float(v["timeouts"]["bluetooth_seconds"]),
    )
