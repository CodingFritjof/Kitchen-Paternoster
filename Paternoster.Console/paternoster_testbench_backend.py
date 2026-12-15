#!/usr/bin/env python3

import json
import os
import sys
import threading
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from bridge_protocol import CommandSession
from typing import Optional

try:
    import lgpio  # type: ignore
except Exception:
    print("Fehler: lgpio fehlt im aktuellen Python.")
    print("Teste mit: python3 -c \"import lgpio; print('lgpio ok')\"")
    sys.exit(1)

from motor_console import (
    BLD510B,
    DriverState,
    PORT,
    BAUDRATE,
    DEVICE_ID,
)

# --------------------------------------------------
# Pfade für UI-Bridge
# --------------------------------------------------
HOME = Path.home()
TMP_ROOT = Path(os.environ["PATERNOSTER_TMP_ROOT"]).expanduser().resolve() if os.environ.get("PATERNOSTER_TMP_ROOT") else HOME / "paternoster" / "tmp"
STATUS_FILE = TMP_ROOT / "Console" / "paternoster_status.json"
COMMAND_FILE = TMP_ROOT / "Ui" / "paternoster_command.json"

# --------------------------------------------------
# Encoder-Konfiguration
# --------------------------------------------------
GPIO_A = 17
GPIO_B = 27
GPIO_Z = 22
USE_INDEX = True
PPR = 600
COUNTS_PER_REV = PPR * 4
ENCODER_SIGN = +1

# --------------------------------------------------
# Loop-Konfiguration
# --------------------------------------------------
STATUS_INTERVAL_SEC = 0.20
STALE_AFTER_SEC = 2.0
DEFAULT_TARGET_RPM = 2.0
DEFAULT_RAMP_SEC = 1.5
AUTO_INIT_DRIVER = True


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class EncoderState:
    position_counts: int = 0
    last_direction: int = 0
    index_count: int = 0


class QuadratureEncoder:
    TRANSITIONS = {
        0b0001: +1,
        0b0010: -1,
        0b0100: -1,
        0b0111: +1,
        0b1000: +1,
        0b1011: -1,
        0b1101: -1,
        0b1110: +1,
    }

    def __init__(self, gpio_a: int, gpio_b: int, gpio_z: Optional[int] = None):
        self.gpio_a = gpio_a
        self.gpio_b = gpio_b
        self.gpio_z = gpio_z
        self.state = EncoderState()
        self._lock = threading.Lock()
        self._chip = None
        self._cb_a = None
        self._cb_b = None
        self._cb_z = None
        self._last_ab = 0

    def _read_ab(self) -> int:
        a = lgpio.gpio_read(self._chip, self.gpio_a)
        b = lgpio.gpio_read(self._chip, self.gpio_b)
        return ((a & 1) << 1) | (b & 1)

    def _handle_ab_change(self) -> None:
        new_ab = self._read_ab()
        with self._lock:
            prev_ab = self._last_ab
            key = (prev_ab << 2) | new_ab
            delta = self.TRANSITIONS.get(key, 0)
            if delta != 0:
                delta *= ENCODER_SIGN
                self.state.position_counts += delta
                self.state.last_direction = delta
            self._last_ab = new_ab

    def _handle_index(self) -> None:
        with self._lock:
            self.state.index_count += 1

    def _lgpio_ab_callback(self, chip, gpio, level, tick):
        if level in (0, 1):
            self._handle_ab_change()

    def _lgpio_z_callback(self, chip, gpio, level, tick):
        if level == 1:
            self._handle_index()

    def start(self) -> None:
        self._chip = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_input(self._chip, self.gpio_a)
        lgpio.gpio_claim_input(self._chip, self.gpio_b)
        if self.gpio_z is not None:
            lgpio.gpio_claim_input(self._chip, self.gpio_z)
        self._last_ab = self._read_ab()
        self._cb_a = lgpio.callback(self._chip, self.gpio_a, lgpio.BOTH_EDGES, self._lgpio_ab_callback)
        self._cb_b = lgpio.callback(self._chip, self.gpio_b, lgpio.BOTH_EDGES, self._lgpio_ab_callback)
        if self.gpio_z is not None:
            self._cb_z = lgpio.callback(self._chip, self.gpio_z, lgpio.RISING_EDGE, self._lgpio_z_callback)

    def stop(self) -> None:
        for cb in (self._cb_a, self._cb_b, self._cb_z):
            try:
                if cb is not None:
                    cb.cancel()
            except Exception:
                pass
        try:
            if self._chip is not None:
                lgpio.gpiochip_close(self._chip)
                self._chip = None
        except Exception:
            pass

    def snapshot(self):
        with self._lock:
            return self.state.position_counts, self.state.last_direction, self.state.index_count


class UiBridgeBackend:
    def __init__(self):
        self.encoder = QuadratureEncoder(GPIO_A, GPIO_B, GPIO_Z if USE_INDEX else None)
        self.driver_state = DriverState()
        self.driver = BLD510B(PORT, BAUDRATE, DEVICE_ID, self.driver_state)
        self.running = True
        self.last_command_mtime = None
        self.session = CommandSession()
        self.last_counts = 0
        self.last_sample_time = time.time()
        self.encoder_rpm = 0.0
        self.last_encoder_update_utc = utc_now_iso()
        self.last_command_info = "Noch kein Befehl"
        self.backend_state = "starting"
        self.connection_text = "Initialisierung läuft"

    def initialize(self) -> None:
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        COMMAND_FILE.parent.mkdir(parents=True, exist_ok=True)

        # Do not execute a movement request left behind by a previous process.
        try:
            self.last_command_mtime = COMMAND_FILE.stat().st_mtime_ns
        except FileNotFoundError:
            self.last_command_mtime = None
        self.encoder.start()
        self.driver.connect()

        if AUTO_INIT_DRIVER:
            self.driver.fix_8002()
            time.sleep(0.05)
            self.driver.fix_8004()
            time.sleep(0.05)
            self.driver.set_mode_communication()
            time.sleep(0.05)
            self.driver.set_ramp(DEFAULT_RAMP_SEC, DEFAULT_RAMP_SEC)
            time.sleep(0.05)
            self.driver.set_speed_output_rpm(DEFAULT_TARGET_RPM)
            time.sleep(0.05)

        self.backend_state = "online"
        self.connection_text = f"Backend verbunden, Port {PORT}"

    def shutdown(self) -> None:
        try:
            self.driver.set_speed_raw(0)
            time.sleep(0.2)
            self.driver.stop_natural()
        except Exception:
            pass
        try:
            self.driver.close()
        except Exception:
            pass
        try:
            self.encoder.stop()
        except Exception:
            pass

    def compute_encoder_metrics(self) -> tuple[int, str, int, float]:
        now = time.time()
        counts, direction_raw, index_count = self.encoder.snapshot()
        dt = max(1e-6, now - self.last_sample_time)
        delta_counts = counts - self.last_counts
        revs_delta = delta_counts / COUNTS_PER_REV
        self.encoder_rpm = (revs_delta / dt) * 60.0
        self.last_counts = counts
        self.last_sample_time = now
        self.last_encoder_update_utc = utc_now_iso()

        direction = "UNK"
        if direction_raw > 0:
            direction = "FWD"
        elif direction_raw < 0:
            direction = "REV"

        return counts, direction, index_count, self.encoder_rpm

    def write_status(self) -> None:
        counts, direction, index_count, encoder_rpm = self.compute_encoder_metrics()

        try:
            s = self.driver.read_status()
            fault_text = ", ".join(s["faults"]) if s["faults"] else "none"
            payload = {
                "TimestampUtc": utc_now_iso(),
                "BackendState": self.backend_state,
                "ConnectionText": self.connection_text,
                "Wr8005": int(s["wr_8005"]),
                "TargetOutputRpm": float(s["estimated_target_output_rpm"]),
                "DriverOutputRpm": float(s["actual_output_rpm_swapped"]),
                "EncoderRpm": float(encoder_rpm),
                "EncoderCounts": int(counts),
                "IndexCount": int(index_count),
                "Direction": direction,
                "FaultHex": f"0x{int(s['fault_raw']):04X}",
                "FaultText": fault_text,
                "LastCommandInfo": self.last_command_info,
                "Warnings": s.get("warnings", []),
            }
        except Exception as ex:
            payload = {
                "TimestampUtc": utc_now_iso(),
                "BackendState": "error",
                "ConnectionText": f"Status lesen fehlgeschlagen: {ex}",
                "Wr8005": 0,
                "TargetOutputRpm": 0.0,
                "DriverOutputRpm": 0.0,
                "EncoderRpm": float(encoder_rpm),
                "EncoderCounts": int(counts),
                "IndexCount": int(index_count),
                "Direction": direction,
                "FaultHex": "0x0000",
                "FaultText": "status read error",
                "LastCommandInfo": self.last_command_info,
                "Warnings": [],
            }

        payload.update(self.session.snapshot(), Simulation=False)
        atomic_write_text(STATUS_FILE, json.dumps(payload, indent=2, ensure_ascii=False))

    def handle_command(self) -> None:
        if not COMMAND_FILE.exists():
            return

        mtime = COMMAND_FILE.stat().st_mtime_ns
        if self.last_command_mtime == mtime:
            return

        self.last_command_mtime = mtime
        raw = COMMAND_FILE.read_text(encoding="utf-8").strip()
        if not raw:
            return

        try:
            cmd = json.loads(raw)
            if not isinstance(cmd, dict):
                raise ValueError("JSON-Objekt erwartet")
        except Exception as ex:
            self.last_command_info = f"Ungültiges JSON: {ex}"
            return

        action = str(cmd.get("Action") or cmd.get("action") or "").strip().lower()
        try:
            self.session.begin(cmd)
            wr_8005 = 0 if action == "stop" else int(cmd.get("Wr8005") or cmd.get("wr8005") or 0)
            target_rpm = 0.0 if action == "stop" else float(cmd.get("TargetOutputRpm") or cmd.get("targetOutputRpm") or 0.0)
            if action == "start_forward":
                self.driver.set_forward()
                if target_rpm > 0:
                    self.driver.set_speed_output_rpm(target_rpm)
                else:
                    self.driver.set_speed_raw(wr_8005)
                self.driver.start()
                self.last_command_info = f"start_forward, rpm={target_rpm:.2f}, raw={wr_8005}"
            elif action == "start_reverse":
                self.driver.set_reverse()
                if target_rpm > 0:
                    self.driver.set_speed_output_rpm(target_rpm)
                else:
                    self.driver.set_speed_raw(wr_8005)
                self.driver.start()
                self.last_command_info = f"start_reverse, rpm={target_rpm:.2f}, raw={wr_8005}"
            elif action == "stop":
                self.driver.set_speed_raw(0)
                time.sleep(0.1)
                self.driver.stop_natural()
                self.last_command_info = "stop"
            elif action == "set_raw":
                self.driver.set_speed_raw(wr_8005)
                self.last_command_info = f"set_raw {wr_8005}"
            elif action == "set_target_rpm":
                self.driver.set_speed_output_rpm(target_rpm)
                self.last_command_info = f"set_target_rpm {target_rpm:.2f}"
            elif action == "brake":
                self.driver.stop_brake()
                self.last_command_info = "brake"
            elif action == "release_brake":
                self.driver.release_brake()
                self.last_command_info = "release_brake"
            elif action == "set_ramp":
                accel = float(cmd.get("AccelSec") or cmd.get("accelSec") or DEFAULT_RAMP_SEC)
                decel = float(cmd.get("DecelSec") or cmd.get("decelSec") or DEFAULT_RAMP_SEC)
                self.driver.set_ramp(accel, decel)
                self.last_command_info = f"set_ramp a={accel:.1f}s d={decel:.1f}s"
            elif action == "init_driver":
                self.driver.fix_8002()
                time.sleep(0.05)
                self.driver.fix_8004()
                time.sleep(0.05)
                self.driver.set_mode_communication()
                self.last_command_info = "init_driver"
            else:
                raise ValueError(f"Unbekannter Befehl: {action or '<leer>'}")
            self.session.result = "ok"
        except Exception as ex:
            self.session.result = "error"
            self.last_command_info = f"Befehlsfehler bei {action}: {ex}"

    def loop(self) -> None:
        print("Paternoster Testbench Backend")
        print(f"Motor port   : {PORT}")
        print(f"Status file  : {STATUS_FILE}")
        print(f"Command file : {COMMAND_FILE}")
        print(f"Encoder GPIO : A={GPIO_A}, B={GPIO_B}, Z={GPIO_Z if USE_INDEX else 'disabled'}")
        print("Beenden mit Ctrl+C")

        self.initialize()

        while self.running:
            self.handle_command()
            self.write_status()

            try:
                status = self.driver.read_status()
                print(
                    f"\rwr={status['wr_8005']:>3} | tgt={status['estimated_target_output_rpm']:>6.2f} | "
                    f"drv={status['actual_output_rpm_swapped']:>7.3f} | enc={self.encoder_rpm:>7.3f} | "
                    f"cnt={self.last_counts:>8} | fault=0x{status['fault_raw']:04X} | cmd={self.last_command_info[:40]:<40}",
                    end="",
                    flush=True,
                )
            except Exception:
                pass

            time.sleep(STATUS_INTERVAL_SEC)


def main() -> None:
    backend = UiBridgeBackend()
    try:
        backend.loop()
    except KeyboardInterrupt:
        print("\nAbbruch per Ctrl+C")
    finally:
        backend.running = False
        backend.shutdown()
        try:
            atomic_write_text(STATUS_FILE, json.dumps({
                "TimestampUtc": utc_now_iso(), "BackendState": "offline",
                "ConnectionText": "Backend beendet; Stillstand nicht bestätigt",
                "Simulation": False, **backend.session.snapshot(),
            }))
        except Exception:
            pass
        print("Backend gestoppt.")


if __name__ == "__main__":
    main()

