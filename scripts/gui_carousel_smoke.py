"""CI-only X11 smoke test using an isolated simulator (no Pi or GPIO)."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

REPO = Path(__file__).resolve().parents[1]
OUT = REPO/"tmp"/"gui-smoke-artifacts"
DLL = REPO/"Paternoster.UI"/"bin"/"Release"/"net10.0"/"Paternoster.UI.dll"


def wait_for(predicate, description, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.05)
    raise RuntimeError(f"Timeout: {description}")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        status = root/"Console"/"paternoster_status.json"
        commands = root/"Ui"/"paternoster_command.json"
        commands.parent.mkdir()
        (commands.parent/"slots.json").write_text(json.dumps(["Tassen", "Teller", "Gläser", "Vorräte"]))
        sim = subprocess.Popen([sys.executable, str(REPO/"Paternoster.Console"/"simulator.py"),
                                "--tmp-root", str(root), "--revs-per-loop", ".5"],
                               stdout=subprocess.DEVNULL)
        ui = None
        with (OUT/"ui.log").open("w") as log:
            try:
                def read():
                    return json.loads(status.read_text()) if status.exists() else {}

                def assert_running():
                    if ui is not None and ui.poll() is not None:
                        raise RuntimeError(f"GUI exited unexpectedly: {ui.returncode}")

                def current_window():
                    assert_running()
                    proc = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "^Paternoster$"],
                                          text=True, capture_output=True)
                    return proc.stdout.strip().splitlines()[-1] if proc.returncode == 0 and proc.stdout.strip() else None

                first = wait_for(lambda: read() if read().get("BackendState") == "online" else None,
                                 "simulator online")
                session = first["SessionId"]
                env = os.environ | {"PATERNOSTER_MODE": "simulation", "PATERNOSTER_TMP_ROOT": str(root)}
                ui = subprocess.Popen(["dotnet", str(DLL)], cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
                window = wait_for(current_window, "visible GUI window", timeout=20)
                subprocess.run(["xdotool", "windowsize", window, "800", "480"], check=True)

                def capture(name):
                    # Allow two UI polling intervals before capturing a live frame.
                    time.sleep(.6)
                    assert_running()
                    file = OUT/f"{name}.png"
                    subprocess.run(["import", "-window", window, str(file)], check=True, timeout=10)
                    if file.stat().st_size < 1000:
                        raise RuntimeError(f"Unexpectedly small screenshot: {file}")

                capture("01-start-door-slot-1")

                # Exercise the actual JSON protocol while the GUI consumes the live
                # snapshots and renders the animation. No X11 click-coordinate assumptions.
                cmd = dict(Action="move_to_slot", CommandId=uuid4().hex, SessionId=session,
                           TimestampUtc=datetime.now(timezone.utc).isoformat(), SlotNumber=3)
                temp = commands.with_suffix(".tmp")
                temp.write_text(json.dumps(cmd))
                temp.replace(commands)
                wait_for(lambda: read().get("LastCommandId") == cmd["CommandId"] and
                         read().get("LastCommandResult") == "ok", "slot request ACK")
                wait_for(lambda: read().get("Carousel", {}).get("Moving"), "moving compartments")
                capture("02-moving-to-slot-3")
                wait_for(lambda: read().get("Carousel", {}).get("DoorSlot") == 3 and
                         read().get("Carousel", {}).get("ReadyAtDoor"), "slot 3 aligned")
                capture("03-arrival-slot-3")
                sim.send_signal(signal.SIGINT)
                sim.wait(timeout=5)
                wait_for(lambda: read().get("BackendState") == "offline", "offline snapshot")
                capture("04-offline")
                print("GUI remained open through live movement, arrival and offline snapshots.")
            finally:
                if ui is not None and ui.poll() is None:
                    ui.terminate()
                    ui.wait(timeout=5)
                if sim.poll() is None:
                    sim.send_signal(signal.SIGINT)
                    sim.wait(timeout=5)


if __name__ == "__main__":
    main()
