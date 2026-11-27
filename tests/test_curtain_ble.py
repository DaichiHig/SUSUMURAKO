import asyncio
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from watchrtm.curtain_ble import ADVERTISEMENT_UUID, NOTIFY_UUID, WRITE_UUID, Curtain3BLE
from watchrtm.devices import SwitchBot
from watchrtm.settings import Output


ADDRESS = "AA:BB:CC:DD:9D:BC"


class CurtainBluetoothTest(unittest.TestCase):
    def setUp(self):
        self.device = SimpleNamespace(address=ADDRESS)
        self.advertisement = SimpleNamespace(service_data={}, manufacturer_data={})
        self.characteristic = SimpleNamespace(properties=["write-without-response"])
        self.client = AsyncMock()
        self.client.__aenter__.return_value = self.client
        self.client.services = SimpleNamespace(get_characteristic=self.get_characteristic)
        self.client.start_notify.side_effect = self.subscribe
        self.client.write_gatt_char.side_effect = self.write_and_notify
        self.reply = b"\x01\x00\x00"
        bleak = SimpleNamespace(BleakClient=lambda *args, **kwargs: self.client,
                                BleakScanner=SimpleNamespace(find_device_by_filter=self.find))
        self.enterContext(patch.dict(sys.modules, {"bleak": bleak}))
        self.switchbot = SwitchBot(Output(curtain_ble_address=ADDRESS))

    def get_characteristic(self, uuid):
        self.assertEqual(uuid, WRITE_UUID)
        return self.characteristic

    def subscribe(self, uuid, callback):
        self.assertEqual(uuid, NOTIFY_UUID)
        self.callback = callback

    def write_and_notify(self, *_args, **_kwargs):
        self.callback(None, self.reply)

    async def find(self, predicate, timeout):
        other_curtain = SimpleNamespace(address="00:11:22:33:9D:BC")
        self.assertFalse(predicate(other_curtain, self.advertisement))
        return self.device if predicate(self.device, self.advertisement) else None

    def send(self, action):
        return self.switchbot({"target": "curtain", "action": action, "t": time.time()})

    def test_open_and_close_use_calibrated_exact_device_and_acknowledgement(self):
        self.advertisement.service_data[ADVERTISEMENT_UUID] = bytes([0x5b, 0xc0, 0])
        for action, expected in (("open", "57 0f 45 01 05 00 00"), ("close", "57 0f 45 01 05 00 64")):
            self.assertEqual(self.send(action)[0], "accepted")
            self.client.write_gatt_char.assert_awaited_with(self.characteristic, bytes.fromhex(expected), response=False)

    def test_never_writes_to_uncalibrated_or_moving_curtain(self):
        for flags, motion in ((0x80, 0), (0xc0, 0x80), (0x40, 0)):
            self.advertisement.service_data[ADVERTISEMENT_UUID] = bytes([0x5b, flags, motion])
            self.assertEqual(self.send("open")[0], "skipped")
        self.client.write_gatt_char.assert_not_awaited()

    def test_busy_reply_is_reported_as_an_error(self):
        self.advertisement.service_data[ADVERTISEMENT_UUID] = bytes([0x5b, 0xc0, 0])
        self.reply = b"\x03"
        with self.assertRaisesRegex(RuntimeError, "0x03"):
            self.send("open")

    def test_status_check_on_uncalibrated_curtain_only_requests_device_info(self):
        self.advertisement.service_data[ADVERTISEMENT_UUID] = bytes([0x5b, 0x80, 0])
        self.reply = b"\x01\x32\x00\x00\x00\x00\x00"
        self.assertFalse(asyncio.run(Curtain3BLE(ADDRESS).check()))
        self.client.write_gatt_char.assert_awaited_once_with(self.characteristic, b"\x57\x02", response=False)
