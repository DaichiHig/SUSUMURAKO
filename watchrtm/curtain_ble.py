from argparse import ArgumentParser
import asyncio
from dataclasses import dataclass
import time


ADVERTISEMENT_UUID = "0000fd3d-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "cba20002-224d-11e6-9fb8-0002a5d5c51b"
NOTIFY_UUID = "cba20003-224d-11e6-9fb8-0002a5d5c51b"
POSITIONS = {"open": 0, "close": 100}
# SwitchBot Curtain 3 BLE: extended command / Curtain action / chain / performance mode.
POSITION_REQUEST = bytes.fromhex("57 0f 45 01 05 00")
DEVICE_INFO_REQUEST = bytes.fromhex("57 02")
REPLY_ERRORS = {2: "execution error", 3: "device busy", 4: "incompatible protocol",
                5: "unsupported command", 6: "low battery", 13: "unsupported in current mode",
                14: "device disconnected"}


@dataclass(frozen=True)
class CurtainStatus:
    calibrated: bool
    connectable: bool
    moving: bool
    position: int

    @classmethod
    def from_advertisement(cls, advertisement):
        raw = advertisement.service_data.get(ADVERTISEMENT_UUID, b"")
        if len(raw) < 3 or raw[0] & 0x7f not in (0x5b, 0x7b):
            return None
        manufacturer = advertisement.manufacturer_data.get(0x0969, b"")
        motion = manufacturer[8] if len(manufacturer) >= 13 else raw[2]
        return cls(bool(raw[1] & 0x40), bool(raw[1] & 0x80), bool(motion & 0x80), motion & 0x7f)


class Curtain3BLE:
    def __init__(self, address):
        self.address = address.upper()

    def move(self, action, expires_at):
        return asyncio.run(self._move(POSITIONS[action], expires_at))

    async def _find(self, timeout):
        from bleak import BleakScanner

        status = None

        def match(device, advertisement):
            nonlocal status
            if device.address.upper() != self.address:
                return False
            status = CurtainStatus.from_advertisement(advertisement)
            return status is not None

        device = await BleakScanner.find_device_by_filter(match, timeout=timeout)
        if device is None:
            raise RuntimeError("指定したカーテン3がBluetoothで見つかりません")
        return device, status

    async def _move(self, position, expires_at):
        remaining = expires_at - time.time()
        if remaining <= 0:
            return "expired", "操作の有効時間が経過しました"
        device, status = await self._find(min(4, remaining))
        if not status.calibrated:
            return "skipped", "純正アプリでカーテン3の移動距離を調節してください"
        if not status.connectable or status.moving:
            return "skipped", "カーテン3の動作が止まり、ほかのアプリとの接続が切れてから試してください"

        result = await self._request(device, POSITION_REQUEST + bytes([position]), expires_at)
        if result is None:
            return "expired", "Bluetooth接続中に操作の有効時間が経過しました"
        return "accepted", "カーテン3がBluetoothで開閉命令を受理しました"

    async def check(self):
        device, _ = await self._find(8)
        reply = await self._request(device, DEVICE_INFO_REQUEST)
        if len(reply) < 7:
            raise RuntimeError("カーテン3の状態応答の長さが不正です")
        return bool(reply[5] & 4)

    @staticmethod
    async def _request(device, packet, expires_at=None):
        from bleak import BleakClient

        reply = asyncio.get_running_loop().create_future()
        sending = False

        def notified(_characteristic, value):
            if sending and value and not reply.done():
                reply.set_result(bytes(value))

        # The RTC's device worker calls this outside the 20 ms execution context.
        async with asyncio.timeout(9), BleakClient(device, timeout=5) as client:
            await client.start_notify(NOTIFY_UUID, notified)
            write = client.services.get_characteristic(WRITE_UUID)
            if write is None:
                raise RuntimeError("カーテン3のBluetooth書き込み特性が見つかりません")
            if expires_at is not None and time.time() >= expires_at:
                return None
            sending = True
            await client.write_gatt_char(write, packet, response="write" in write.properties)
            try:
                result = await asyncio.wait_for(reply, timeout=2)
            except TimeoutError as error:
                message = "カーテン3の応答なし"
                if expires_at is not None:
                    message += "。実機の位置を確認してください"
                raise RuntimeError(message) from error
        if result[0] != 1:
            code = result[0]
            raise RuntimeError(f"カーテン3の応答 0x{code:02X} ({REPLY_ERRORS.get(code, 'unknown status')})")
        return result


async def scan():
    from bleak import BleakScanner

    found = {}

    def record(device, advertisement):
        status = CurtainStatus.from_advertisement(advertisement)
        if status is not None:
            found[device.address] = status

    async with BleakScanner(detection_callback=record):
        await asyncio.sleep(8)
    for address, status in sorted(found.items()):
        print(f"Curtain 3 {address} | calibrated={status.calibrated} | moving={status.moving} | position={status.position}%")
    return bool(found)


def main():
    parser = ArgumentParser(description="Read-only discovery and connection check for SwitchBot Curtain 3")
    parser.add_argument("--check", action="store_true", help="Read status from the configured device via BLE")
    parser.add_argument("--config", default="config.json", help="Path to WatchRTM config for --check")
    args = parser.parse_args()
    if args.check:
        from .settings import Settings

        try:
            address = Settings.load(args.config).output.curtain_ble_address
            if not address:
                raise ValueError("Set output.curtain_ble_address in config.json first.")
            calibrated = asyncio.run(Curtain3BLE(address).check())
        except Exception as error:
            print(f"Bluetooth status check failed: {error or type(error).__name__}")
            return 1
        print(f"Bluetooth OK: Curtain 3 {address} replied to status request (calibrated={calibrated}).")
        return 0
    if not asyncio.run(scan()):
        print("No Curtain 3 found. Turn it on and move it within Bluetooth range of the PC.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
