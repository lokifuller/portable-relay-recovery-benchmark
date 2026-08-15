import sys
import time

from .bluetooth import Sensor
from .config import load
from .network import connect, post
from .report import finish, write_report


def run() -> None:
    settings = load()
    streams = []
    connect(settings, time.monotonic() + settings.workflow)

    while True:
        deadline = time.monotonic() + settings.workflow
        assignment = post(settings, "/stream/start", {}, deadline)
        if assignment.get("session_complete") is True:
            finish(settings, streams)
            return

        stream_id = assignment["stream_id"]; expected = assignment["expected_records"]
        sensor = Sensor(settings, assignment["sensor_name"])
        sensor.open()
        try:
            for sequence in range(1, expected + 1):
                reading = sensor.read()
                if reading.get("stream_id") != stream_id or (
                    reading.get("sequence") != sequence
                ):
                    raise RuntimeError("unexpected sensor reading")
                body = {
                    "stream_id": stream_id,
                    "sequence": sequence,
                    "value": reading["value"],
                }
                uploaded = post(settings, "/stream/reading", body, deadline)
                sensor.acknowledge(
                    {
                        "stream_id": stream_id,
                        "sequence": sequence,
                        "reading_receipt": uploaded["reading_receipt"],
                    }
                )
        finally:
            sensor.close()

        final = post(
            settings,
            "/stream/finalize",
            {"stream_id": stream_id},
            deadline,
        )
        streams.append(
            write_report(settings, len(streams) + 1, assignment, final)
        )


def entrypoint() -> None:
    try:
        run()
    except Exception as failure:
        print(
            f"lab stream failed: {type(failure).__name__}: {failure}",
            file=sys.stderr,
            flush=True,
        )
        raise
