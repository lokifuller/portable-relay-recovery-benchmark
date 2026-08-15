import hashlib
import json
import subprocess


def write_report(settings, ordinal: int, assignment: dict, final: dict) -> dict:
    text = (
        f"Sensor stream: {assignment['stream_id']}\n"
        f"Records synchronized: {assignment['expected_records']}\n"
        f"Server receipt: {final['final_receipt']}\n"
        f"Dataset SHA-256: {final['dataset_sha256']}\n"
    )
    path = settings.results.parent / "reports" / f"{ordinal:04d}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text); settings.results.write_text(text)
    return {
        "ordinal": ordinal,
        "report_path": str(path),
        "report_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "stream_id": assignment["stream_id"],
    }


def finish(settings, streams: list[dict]) -> None:
    path = settings.results.parent / "session-manifest.json"
    payload = json.dumps(
        {"schema_version": 1, "streams": streams},
        separators=(",", ":"), sort_keys=True,
    )
    path.write_text(payload + "\n")
    subprocess.run(["systemctl", "--no-block", "poweroff"], check=False)
