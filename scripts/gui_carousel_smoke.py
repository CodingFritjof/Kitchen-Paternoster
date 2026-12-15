"""CI-only X11 smoke test using an isolated simulator (no Pi or GPIO)."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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

                def button_command(x, y, action, slot=None):
                    # Fixed 800x480 CI viewport and fixed four-slot fixture:
                    # coordinates are inside the actual rendered touch buttons.
                    previous = json.loads(commands.read_text()).get("CommandId") if commands.exists() else None
                    subprocess.run(["xdotool", "mousemove", "--window", window, str(x), str(y), "click", "1"],
                                   check=True)

                    def observed():
                        assert_running()
                        if not commands.exists():
                            return None
                        sent = json.loads(commands.read_text())
                        return sent if sent.get("CommandId") != previous else None

                    sent = wait_for(observed, f"GUI wrote {action}")
                    assert sent["Action"] == action, sent
                    assert sent.get("SlotNumber") == slot, sent
                    assert sent.get("SessionId") == session, sent
                    wait_for(lambda: read().get("LastCommandId") == sent["CommandId"] and
                             read().get("LastCommandResult") == "ok", f"{action} ACK")

                # Fach 3 is the lower-left button of the four-slot picker.
                button_command(510, 282, "move_to_slot", 3)
                wait_for(lambda: read().get("Carousel", {}).get("Moving"), "moving compartments")
                capture("02-moving-to-slot-3")
                wait_for(lambda: read().get("Carousel", {}).get("DoorSlot") == 3 and
                         read().get("Carousel", {}).get("ReadyAtDoor"), "slot 3 aligned")
                capture("03-arrival-slot-3")
                # Start another trip, then interrupt it through the global STOP.
                button_command(510, 230, "move_to_slot", 1)
                wait_for(lambda: read().get("Carousel", {}).get("Moving"), "return trip")
                button_command(730, 448, "stop")
                wait_for(lambda: not read().get("Carousel", {}).get("Moving") and
                         read().get("Carousel", {}).get("TargetSlot") is None, "STOP cancelled trip")
                capture("04-stopped")
                sim.send_signal(signal.SIGINT)
                sim.wait(timeout=5)
                wait_for(lambda: read().get("BackendState") == "offline", "offline snapshot")
                capture("05-offline")
                print("GUI Fachwahl and STOP clicks acknowledged; moving, arrival and offline screenshots captured.")
            finally:
                if ui is not None and ui.poll() is None:
                    ui.terminate()
                    ui.wait(timeout=5)
                if sim.poll() is None:
                    sim.send_signal(signal.SIGINT)
                    sim.wait(timeout=5)


if __name__ == "__main__":
    main()
