import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from bridge_protocol import CommandSession


def command(action, session, age=0, **extra):
    return dict(Action=action, SessionId=session, CommandId=uuid4().hex,
                TimestampUtc=(datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat(),
                Wr8005=5, TargetOutputRpm=6, **extra)


class ProtocolTests(unittest.TestCase):
    def test_valid_id_and_duplicate(self):
        session = CommandSession()
        cmd = command("start_forward", session.id)
        session.begin(cmd)
        self.assertEqual(session.snapshot()["LastCommandId"], cmd["CommandId"])
        with self.assertRaises(ValueError):
            session.begin(cmd)

    def test_wrong_session_and_stale(self):
        session = CommandSession()
        for cmd in [command("start_forward", "old"), command("start_forward", session.id, 10),
                    {"Action": "start_forward"}]:
            with self.assertRaises(ValueError):
                session.begin(cmd)

    def test_stop_without_session(self):
        session = CommandSession()
        session.begin({"Action": "stop"})


class SimulatorProcessTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            status = root/"Console"/"paternoster_status.json"
            target = root/"Ui"/"paternoster_command.json"
            target.parent.mkdir()
            (target.parent/"slots.json").write_text(json.dumps(["Tassen", "Teller", "Gläser", "Vorräte"]))
            # A movement request already on disk must not be replayed.
            target.write_text(json.dumps(command("start_forward", "old")))
            proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("simulator.py")),
                                     "--tmp-root", str(root), "--revs-per-loop", ".25"], stdout=subprocess.DEVNULL)
            def wait_for(predicate):
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        data = json.loads(status.read_text())
                        if predicate(data):
                            return data
                    except FileNotFoundError:
                        pass
                    time.sleep(.025)
                self.fail("Snapshot not observed")
            def send(action, session, age=0, **extra):
                cmd = command(action, session, age, **extra)
                tmp = target.with_suffix(".tmp")
                tmp.write_text(json.dumps(cmd))
                os.replace(tmp, target)
                return wait_for(lambda data: data.get("LastCommandId") == cmd["CommandId"])
            try:
                first = wait_for(lambda d: d["BackendState"] == "online")
                session = first["SessionId"]
                self.assertEqual(first["DriverOutputRpm"], 0)
                self.assertEqual(first["Carousel"]["DoorSlot"], 1)
                self.assertTrue(first["Carousel"]["ReadyAtDoor"])
                self.assertEqual(first["Carousel"]["Slots"], ["Tassen", "Teller", "Gläser", "Vorräte"])
                bad = send("start_forward", "different-session")
                self.assertEqual(bad["LastCommandResult"], "error")
                self.assertEqual(bad["DriverOutputRpm"], 0)
                stale = send("start_forward", session, 10)
                self.assertEqual(stale["LastCommandResult"], "error")
                self.assertEqual(send("start_forward", session)["LastCommandResult"], "ok")
                wait_for(lambda d: d["EncoderRpm"] > 1)
                # STOP is valid even if the UI no longer knows the current session.
                self.assertEqual(send("stop", "different-session")["LastCommandResult"], "ok")
                wait_for(lambda d: d["DriverOutputRpm"] == 0 and d["Wr8005"] == 0)
                self.assertEqual(send("start_reverse", session)["LastCommandResult"], "ok")
                wait_for(lambda d: d["EncoderRpm"] < -1)
                self.assertEqual(send("stop", session)["LastCommandResult"], "ok")
                wait_for(lambda d: d["DriverOutputRpm"] == 0)
                # Full JSON request/ACK and actual motion to the target, not a local UI guess.
                self.assertEqual(send("move_to_slot", session, SlotNumber=0)["LastCommandResult"], "error")
                self.assertEqual(send("move_to_slot", session, SlotNumber=3)["LastCommandResult"], "ok")
                arrived = wait_for(lambda d: d["Carousel"]["DoorSlot"] == 3 and
                                   d["Carousel"]["ReadyAtDoor"])
                self.assertIsNone(arrived["Carousel"]["TargetSlot"])
                self.assertEqual(arrived["DriverOutputRpm"], 0)
                self.assertEqual(send("move_to_slot", session, SlotNumber=1)["LastCommandResult"], "ok")
                during = wait_for(lambda d: d["Carousel"]["Moving"])
                self.assertFalse(during["Carousel"]["ReadyAtDoor"])
                self.assertEqual(send("stop", session)["LastCommandResult"], "ok")
                stopped = wait_for(lambda d: not d["Carousel"]["Moving"])
                self.assertIsNone(stopped["Carousel"]["TargetSlot"])
                config_file = target.parent/"carousel_settings.json"
                def settings(count=8, doors=2):
                    data = dict(SlotCount=count, DoorCount=doors,
                                SlotNames=[f"Fach {i}" for i in range(1, count+1)], RevsPerLoop=.25)
                    tmp = config_file.with_suffix(".tmp")
                    tmp.write_text(json.dumps(data))
                    os.replace(tmp, config_file)

                # Updating the model during a running motor command is deferred.
                self.assertEqual(send("start_forward", session)["LastCommandResult"], "ok")
                wait_for(lambda d: d["Carousel"]["Moving"])
                settings()
                time.sleep(.25)
                self.assertEqual(len(json.loads(status.read_text())["Carousel"]["Slots"]), 4)
                self.assertEqual(send("stop", session)["LastCommandResult"], "ok")
                applied = wait_for(lambda d: d["Carousel"]["DoorCount"] == 2)
                self.assertEqual(len(applied["Carousel"]["Slots"]), 8)
                self.assertEqual(applied["Carousel"]["DoorSlots"], [1, 2])
                self.assertTrue(applied["Carousel"]["ReadyAtDoor"])
                self.assertEqual(send("move_to_slot", session, SlotNumber=2)["LastCommandResult"], "ok")
                self.assertFalse(json.loads(status.read_text())["Carousel"]["Moving"])
                self.assertEqual(send("move_to_slot", session, SlotNumber=3)["LastCommandResult"], "ok")
                wait_for(lambda d: d["Carousel"]["ReadyAtDoor"] and 3 in d["Carousel"]["DoorSlots"])
                settings(1, 2)
                invalid = wait_for(lambda d: d.get("ConfigurationError"))
                self.assertEqual(len(invalid["Carousel"]["Slots"]), 8)
                settings(6, 2)
                applied = wait_for(lambda d: len(d["Carousel"]["Slots"]) == 6 and not d.get("ConfigurationError"))
                self.assertEqual(applied["Carousel"]["DoorSlots"], [1, 2])
            finally:
                proc.send_signal(signal.SIGINT)
                proc.wait(timeout=5)
            last = json.loads(status.read_text())
            self.assertEqual(last["BackendState"], "offline")
            self.assertFalse(last["Carousel"]["ReadyAtDoor"])
            restarted = subprocess.Popen([sys.executable, str(Path(__file__).with_name("simulator.py")),
                                          "--tmp-root", str(root)], stdout=subprocess.DEVNULL)
            try:
                fresh = wait_for(lambda d: d["BackendState"] == "online" and d["SessionId"] != session)
                self.assertEqual(len(fresh["Carousel"]["Slots"]), 6)
                self.assertEqual(fresh["Carousel"]["DoorSlots"], [1, 2])
                self.assertTrue(fresh["Carousel"]["ReadyAtDoor"])
            finally:
                restarted.send_signal(signal.SIGINT)
                restarted.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
