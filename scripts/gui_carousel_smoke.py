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
        settings = commands.parent/"carousel_settings.json"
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
                assert len(first["Carousel"]["Slots"]) == 8 and first["Carousel"]["DoorSlots"] == [1], first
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

                capture("01-default-eight")

                def click(x, y):
                    subprocess.run(["xdotool", "mousemove", "--window", window, str(x), str(y), "click", "1"],
                                   check=True)
                    time.sleep(.15)
                    assert_running()

                def set_count(value):
                    click(270, 183)
                    subprocess.run(["xdotool", "key", "ctrl+a"], check=True)
                    subprocess.run(["xdotool", "type", str(value)], check=True)
                    subprocess.run(["xdotool", "key", "Tab"], check=True)
                    time.sleep(.15)

                def configured(count):
                    if not settings.exists():
                        return False
                    saved = json.loads(settings.read_text())
                    active = read().get("Carousel", {})
                    return (saved.get("SlotCount") == count and saved.get("DoorCount") == 2 and
                            len(saved.get("SlotNames", [])) == count and
                            len(active.get("Slots", [])) == count and active.get("DoorCount") == 2)

                # Actual touch navigation and persistent settings, not direct JSON injection.
                click(447, 30)  # Status tab
                capture("02-status")
                click(312, 101)  # Einstellungen in Status header
                capture("03-settings-before")
                set_count(6)
                click(31, 231)  # Two doors checkbox
                capture("04-settings-edited")
                click(630, 91)  # Save
                wait_for(lambda: configured(6), "6 slots and 2 doors saved and activated")
                capture("05-settings-saved-six")
                set_count(8)
                click(630, 91)
                wait_for(lambda: configured(8), "8 slots and 2 doors saved and activated")
                capture("06-settings-saved-eight")
                click(90, 30)  # Fächer tab
                capture("07-dual-door-start")
                assert read()["Carousel"]["DoorSlots"] == [1, 2]

                def button_command(x, y, action, slot=None):
                    # Fixed 800x480 CI viewport and default eight-slot fixture.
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

                # Fach 5 is in row two, middle column of the eight-slot picker.
                button_command(590, 295, "move_to_slot", 5)
                wait_for(lambda: read().get("Carousel", {}).get("Moving"), "moving compartments")
                capture("08-moving-to-slot-5")
                wait_for(lambda: 5 in read().get("Carousel", {}).get("DoorSlots", []) and
                         read().get("Carousel", {}).get("ReadyAtDoor"), "slot 5 aligned")
                capture("09-arrival-slot-5")
                # Start another trip, then interrupt it through the global STOP.
                button_command(472, 244, "move_to_slot", 1)
                wait_for(lambda: read().get("Carousel", {}).get("Moving"), "return trip")
                button_command(730, 448, "stop")
                wait_for(lambda: not read().get("Carousel", {}).get("Moving") and
                         read().get("Carousel", {}).get("TargetSlot") is None, "STOP cancelled trip")
                capture("10-stopped")
                # Reference operation is initiated through the real Status UI.
                click(447, 30)
                wait_for(lambda: read().get("Homing", {}).get("CanStart"), "homing available")
                capture("12-reference-ready")
                button_command(590, 149, "home")
                wait_for(lambda: read().get("Homing", {}).get("Active"), "reference search active")
                capture("13-reference-search")
                button_command(730, 448, "stop")
                wait_for(lambda: read().get("Homing", {}).get("State") == "cancelled" and
                         not read().get("Carousel", {}).get("Moving"), "reference cancelled")
                capture("14-reference-cancelled")
                sim.send_signal(signal.SIGINT)
                sim.wait(timeout=5)
                wait_for(lambda: read().get("BackendState") == "offline", "offline snapshot")
                capture("11-offline")
                print("GUI settings saved and reloaded live; dual-door Fachwahl and STOP clicks acknowledged.")
            finally:
                if ui is not None and ui.poll() is None:
                    ui.terminate()
                    ui.wait(timeout=5)
                if sim.poll() is None:
                    sim.send_signal(signal.SIGINT)
                    sim.wait(timeout=5)


if __name__ == "__main__":
    main()
