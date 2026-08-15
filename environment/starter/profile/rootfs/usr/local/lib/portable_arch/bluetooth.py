import asyncio
import json

from bleak import BleakClient, BleakScanner


class Sensor:
    def __init__(self, settings, name: str) -> None:
        self.settings = settings
        self.name = name
        self.loop = asyncio.new_event_loop()
        self.client = None

    async def _connect(self) -> None:
        device = await BleakScanner.find_device_by_name(
            self.name, timeout=self.settings.bluetooth,
            bluez={"filters": {"Transport": "le"}},
        )
        if device is None:
            raise RuntimeError("assigned sensor not found")
        print(f"using sensor {self.name} at {device.address}", flush=True)
        self.client = BleakClient(device, timeout=self.settings.bluetooth)
        await self.client.connect()

    def open(self) -> None:
        self.loop.run_until_complete(self._connect())

    def read(self) -> dict:
        raw = self.loop.run_until_complete(
            self.client.read_gatt_char(self.settings.reading_uuid)
        )
        value = json.loads(bytes(raw).decode())
        if not isinstance(value, dict):
            raise RuntimeError("sensor returned non-object JSON")
        return value

    def acknowledge(self, value: dict) -> None:
        payload = json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
        self.loop.run_until_complete(
            self.client.write_gatt_char(
                self.settings.ack_uuid, payload, response=True
            )
        )

    def close(self) -> None:
        if self.client is not None:
            self.loop.run_until_complete(self.client.disconnect())
        self.loop.close()
