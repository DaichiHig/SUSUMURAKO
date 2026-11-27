from contextlib import ExitStack
from dataclasses import replace
import json
import socket
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import OpenRTM_aist
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from scripts.demo import motion, push, run, sample
from watchrtm.devices import DeviceWorker, SerialAlarm
from watchrtm.network import dashboard_server, ingest_server
from watchrtm.rtc import build
from watchrtm.rules import watch_alarm_demo
from watchrtm.settings import Settings
from watchrtm.store import Store


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class RealRTMTest(unittest.TestCase):
    def test_sensor_to_device_commands(self):
        with ExitStack() as stack:
            work = stack.enter_context(TemporaryDirectory())
            settings = Settings(port=free_port(), dashboard_port=free_port(), database=work + "/test.sqlite3")
            settings = replace(settings, rules=replace(settings.rules, light_enabled=True),
                               output=replace(settings.output, dry_run=False, watch_alarm=True))
            store = Store(settings.database)
            stack.callback(store.close)
            secret = "integration-test-local-token"
            stack.enter_context(ingest_server(settings, store, secret))
            workers = [DeviceWorker("Send", None, store, True).start(),
                       DeviceWorker("ExternalAlarmRTC", SerialAlarm(settings.output), store, False).start()]
            stack.enter_context(dashboard_server(settings, store,
                                                lambda: workers[1].submit(watch_alarm_demo(settings.rules))))
            for worker in workers:
                stack.callback(worker.close)
            manager = OpenRTM_aist.Manager.init(["test", "-o", "naming.enable:NO", "-o", "logger.enable:NO",
                                                "-o", "corba.endpoints:127.0.0.1:0",
                                                "-o", "manager.shutdown_auto:NO", "-o", "manager.corba_servant:NO"])
            stack.callback(manager.shutdown)
            self.assertTrue(manager.activateManager())
            manager.runManager(True)
            build(manager, store, settings.rules, *workers, False)
            self.assertEqual(len(manager.getComponents()), 4)
            for component in manager.getComponents():
                self.assertEqual(component.getObjRef().get_owned_contexts()[0].get_rate(), 50.0)

            address = f"ws://127.0.0.1:{settings.port}/watch"
            with self.assertRaises(InvalidStatus) as unauthorized:
                connect(address, open_timeout=3)
            self.assertEqual(unauthorized.exception.response.status_code, 401)
            with connect(address, additional_headers={"Authorization": f"Bearer {secret}"}) as client:
                client.send('{"v":1,"samples":[]}')
                self.assertEqual(json.loads(client.recv(timeout=3))["error"], "invalid_batch")
                old = sample("heart", time.time() - 60, bpm=40)
                self.assertEqual(push(client, [old]), 1)
                self.assertEqual(push(client, [old]), 0)
                push(client, [motion(0, yaw=90), motion(.95, yaw=90)])
                run(client)

            origin = f"http://127.0.0.1:{settings.dashboard_port}"
            api = f"{origin}/api/v1/status"
            for _ in range(40):
                with urlopen(api, timeout=2) as response:
                    data = json.load(response)
                if len(data["actions"]) >= 4:
                    break
                time.sleep(.05)
            self.assertEqual({(row["target"], row["action"]) for row in data["actions"]}, {
                ("curtain", "open"), ("curtain", "close"), ("alarm", "ring"), ("light", "bright"),
            })
            self.assertEqual(len(data["actions"]), 4)
            alarm_id = next(row["id"] for row in data["actions"] if row["status"] == "watch_pending")
            self.assertTrue(all(row["status"] == "simulated" for row in data["actions"] if row["target"] != "alarm"))
            self.assertEqual(data["latest"]["heart"]["bpm"], 51)
            self.assertEqual(data["sleep"], {"hours": 7.25, "priority": "light", "goal_hours": 8})

            endpoint = f"{origin}/api/v1/watch-alarm-demo"
            with self.assertRaises(HTTPError) as rejected:
                urlopen(Request(endpoint, method="POST", headers={"Origin": "http://example.com"}), timeout=2)
            self.assertEqual(rejected.exception.code, 403)
            with connect(address, additional_headers={"Authorization": f"Bearer {secret}"}) as client:
                def poll(confirmed=None):
                    client.send(json.dumps({"v": 1, "control": "watch_alarm", "confirmed_alarm": confirmed}))
                    return json.loads(client.recv(timeout=3))["alarm"]

                alarm = poll()
                self.assertEqual(alarm["id"], alarm_id)
                self.assertFalse(alarm["test"])
                self.assertIsNone(poll(alarm_id))
                with urlopen(Request(endpoint, method="POST", headers={"Origin": origin}), timeout=2) as response:
                    self.assertEqual(response.status, 202)
                for _ in range(20):
                    test_alarm = poll()
                    if test_alarm:
                        break
                    time.sleep(.05)
                self.assertTrue(test_alarm["test"])
                self.assertIsNone(poll(test_alarm["id"]))

            with urlopen(api, timeout=2) as response:
                tested = json.load(response)
            self.assertEqual(tested["latest"]["heart"]["id"], data["latest"]["heart"]["id"])
            self.assertEqual(sum(row["status"] == "watch_scheduled" for row in tested["actions"]), 2)


if __name__ == "__main__":
    unittest.main()
