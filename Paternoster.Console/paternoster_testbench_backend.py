#!/usr/bin/env python3

import argparse
import json
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from bridge_protocol import CommandSession
from homing import Homing, HomingConfig
from reference_inputs import ReferenceInputs
from carousel import Carousel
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
USE_INDEX = False
PPR = 600
COUNTS_PER_REV = PPR * 4
ENCODER_SIGN = +1

# --------------------------------------------------
# Loop-Konfiguration
# --------------------------------------------------
STATUS_INTERVAL_SEC = 0.05
STALE_AFTER_SEC = 2.0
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
    invalid_transitions: int = 0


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

    def __init__(self, gpio_a: int, gpio_b: int, gpio_z: Optional[int] = None, sign: int = ENCODER_SIGN):
        self.gpio_a = gpio_a
        self.gpio_b = gpio_b
        self.gpio_z = gpio_z
        self.sign = sign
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

    def _lgpio_ab_callback(self, chip, gpio, level, tick):
        if level not in (0, 1):
            return
        with self._lock:
            prev_ab = self._last_ab
            # Use the actual queued edge, not the current GPIO levels:
            # several transitions may have arrived before Python runs.
            bit = 2 if gpio == self.gpio_a else 1
            new_ab = (prev_ab & ~bit) | (bit if level else 0)
            delta = self.TRANSITIONS.get((prev_ab << 2) | new_ab, 0)
            if delta:
                delta *= self.sign
                self.state.position_counts += delta
                self.state.last_direction = delta
            else:
                self.state.invalid_transitions += 1
            self._last_ab = new_ab

    def _handle_index(self):
        with self._lock:
            self.state.index_count += 1

    def _lgpio_z_callback(self, chip, gpio, level, tick):
        if level == 1:
            self._handle_index()

    def start(self) -> None:
        self._chip = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_alert(self._chip, self.gpio_a, lgpio.BOTH_EDGES)
        lgpio.gpio_claim_alert(self._chip, self.gpio_b, lgpio.BOTH_EDGES)
        if self.gpio_z is not None:
            lgpio.gpio_claim_alert(self._chip, self.gpio_z, lgpio.RISING_EDGE)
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

    @property
    def invalid_transitions(self):
        with self._lock:
            return self.state.invalid_transitions

    def snapshot(self):
        with self._lock:
            return self.state.position_counts, self.state.last_direction, self.state.index_count


class UiBridgeBackend:
    def __init__(self, args):
        self.args = args
        self.encoder = QuadratureEncoder(GPIO_A, GPIO_B, GPIO_Z if USE_INDEX else None, args.encoder_sign)
        self.driver_state = DriverState()
        self.driver = BLD510B(PORT, BAUDRATE, DEVICE_ID, self.driver_state)
        self.running = True
        self.last_command_mtime = None
        self.session = CommandSession()
        self.last_counts = 0
        self.last_sample_time = time.monotonic()
        self.encoder_rpm = 0.0
        self.last_encoder_update_utc = utc_now_iso()
        self.last_command_info = "Noch kein Befehl"
        self.backend_state = "starting"
        self.connection_text = "Initialisierung läuft"
        self.inputs = None
        self.status = None
        self.homing = Homing(HomingConfig(args.home_max_counts or 1, args.home_timeout,
                                          1 if args.home_direction == "forward" else -1),
                             self.start_reference_drive, self.safe_stop)
        self.reference = self.doors_closed = None
        self.last_invalid = 0
        self.still_since = None
        self.last_still_counts = None
        self.stop_failed = False
        self.door_count = None
        self.started = False

    def safe_stop(self):
        # Try both writes independently, even if the first fails.
        errors = []
        for operation in (self.driver.stop_natural, lambda: self.driver.set_speed_raw(0)):
            try:
                operation()
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            self.stop_failed = True
            raise RuntimeError("; ".join(errors))
        self.stop_failed = False
        self.still_since = None

    def start_reference_drive(self, direction):
        self.driver.set_ramp(DEFAULT_RAMP_SEC, DEFAULT_RAMP_SEC)
        (self.driver.set_forward if direction > 0 else self.driver.set_reverse)()
        self.driver.set_speed_raw(1)
        self.driver.start()

    def healthy(self):
        return self.status is not None and not self.status["faults"] and not self.stop_failed

    def measured_still(self):
        return (self.status is not None and not self.status["enabled"] and
                self.status["wr_8005"] == 0 and abs(self.status["actual_output_rpm_swapped"]) <= .1
                and abs(self.encoder_rpm) <= .1)

    def confirmed_still(self):
        return self.still_since is not None and time.monotonic() - self.still_since >= .5

    def can_home(self):
        return (self.args.enable_homing and self.healthy() and self.doors_closed is True
                and self.reference is not None and self.confirmed_still()
                and not self.homing.active)

    def sample_inputs(self, now):
        self.reference, self.doors_closed = self.inputs.read(now)
        if self.args.enable_homing:
            # Settings may be edited externally. Fail closed if door configuration changes.
            config = Carousel.from_settings(TMP_ROOT / "Ui")
            if config.door_count != self.door_count:
                self.doors_closed = False

    def update_motion(self, now, counts):
        invalid = self.encoder.invalid_transitions
        encoder_ok = invalid == self.last_invalid
        self.last_invalid = invalid
        still = self.measured_still()
        if not still or self.last_still_counts != counts:
            self.still_since = None
        elif self.still_since is None:
            self.still_since = now
        self.last_still_counts = counts
        if self.homing.active:
            speed_ok = abs(self.status["actual_output_rpm_swapped"]) <= 2.5
            drive_ok = self.homing.state == "settling" or (
                self.status["enabled"] and self.status["wr_8005"] == 1)
            self.homing.tick(now, counts, self.reference, self.doors_closed,
                             self.healthy() and encoder_ok and speed_ok and drive_ok, still)
        elif self.args.enable_homing and (not self.healthy() or self.doors_closed is not True):
            if self.status["enabled"] or self.status["wr_8005"] != 0:
                self.safe_stop()
        if not encoder_ok or not self.healthy():
            if self.homing.origin is not None:
                self.homing.invalidate("Encoder- oder Treiberfehler: Referenz verloren")


    def initialize(self) -> None:
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        COMMAND_FILE.parent.mkdir(parents=True, exist_ok=True)

        # Do not execute a movement request left behind by a previous process.
        try:
            self.last_command_mtime = COMMAND_FILE.stat().st_mtime_ns
        except FileNotFoundError:
            self.last_command_mtime = None
        self.driver.connect()
        self.started = True
        self.safe_stop()
        self.encoder.start()
        self.inputs = ReferenceInputs(lgpio, self.encoder._chip, self.args.reference_gpio,
                                      self.args.reference_active_high, tuple(self.args.door_gpios))
        self.inputs.start()
        if self.args.enable_homing:
            self.door_count = Carousel.from_settings(TMP_ROOT / "Ui").door_count
            if len(self.args.door_gpios) != self.door_count:
                raise ValueError("Anzahl Tür-GPIOs muss der Schrankkonfiguration entsprechen")

        if AUTO_INIT_DRIVER:
            self.driver.fix_8002()
            time.sleep(0.05)
            self.driver.fix_8004()
            time.sleep(0.05)
            self.driver.set_mode_communication()
            time.sleep(0.05)
            self.driver.set_ramp(DEFAULT_RAMP_SEC, DEFAULT_RAMP_SEC)
            time.sleep(0.05)
            self.safe_stop()

        self.backend_state = "online"
        self.connection_text = f"Backend verbunden, Port {PORT}"

    def shutdown(self) -> None:
        if self.started:
            try:
                self.safe_stop()
            except Exception as exc:
                print(f"STOP nicht bestätigt: {exc}", file=sys.stderr)
        try:
            self.driver.close()
        except Exception:
            pass
        try:
            self.encoder.stop()
        except Exception:
            pass

    def compute_encoder_metrics(self) -> tuple[int, str, int, float]:
        now = time.monotonic()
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

    def write_status(self, counts, direction, index_count, encoder_rpm):
        s = self.status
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
            "EncoderInvalidTransitions": self.encoder.invalid_transitions,
            "Direction": direction,
            "FaultHex": f"0x{int(s['fault_raw']):04X}",
            "FaultText": ", ".join(s["faults"]) if s["faults"] else "none",
            "LastCommandInfo": self.last_command_info,
            "Warnings": s.get("warnings", []),
            "Homing": self.homing.snapshot(counts, self.reference, self.doors_closed,
                                           self.can_home(), self.args.enable_homing),
            "DoorInputs": self.inputs.door_levels,
            "ManualAllowed": self.args.bench,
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
            if self.homing.active and action not in ("stop", "brake"):
                raise ValueError("Referenzfahrt läuft – zuerst STOP")
            if action == "home":
                if not self.can_home():
                    raise ValueError("Referenzfahrt gesperrt: Freigabe, Türen, Sensor und Stillstand prüfen")
                self.homing.start(time.monotonic(), self.encoder.snapshot()[0],
                                  self.reference, self.doors_closed, self.confirmed_still())
                self.last_command_info = "Referenzfahrt gestartet"
                self.session.result = "ok"
                return
            if action not in ("stop", "brake"):
                if not self.args.bench:
                    raise ValueError("Manuelle Motorbefehle nur im getrennten Prüfstand-Modus (--bench)")
                if not self.healthy():
                    raise ValueError("Treiberfehler – STOP und Diagnose erforderlich")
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
                if self.homing.active:
                    self.homing.abort("Referenzfahrt per STOP abgebrochen", cancelled=True)
                else:
                    self.safe_stop()
                self.last_command_info = "stop"
            elif action == "set_raw":
                self.driver.set_speed_raw(wr_8005)
                self.last_command_info = f"set_raw {wr_8005}"
            elif action == "set_target_rpm":
                self.driver.set_speed_output_rpm(target_rpm)
                self.last_command_info = f"set_target_rpm {target_rpm:.2f}"
            elif action == "brake":
                if self.homing.active:
                    self.homing.abort("Referenzfahrt abgebrochen", cancelled=True)
                elif self.args.bench:
                    self.driver.stop_brake()
                else:
                    self.safe_stop()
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
            if self.stop_failed:
                raise
            if not isinstance(ex, (ValueError, KeyError, TypeError)):
                if self.homing.active:
                    self.homing.abort(str(ex))
                else:
                    self.safe_stop()

    def loop(self) -> None:
        print("Paternoster Testbench Backend")
        print(f"Motor port   : {PORT}")
        print(f"Status file  : {STATUS_FILE}")
        print(f"Command file : {COMMAND_FILE}")
        print(f"Encoder GPIO : A={GPIO_A}, B={GPIO_B}, Z={GPIO_Z if USE_INDEX else 'disabled'}")
        print("Beenden mit Ctrl+C")

        self.initialize()

        while self.running:
            # One Modbus status read per cycle. Any read/GPIO exception exits
            # to shutdown; never continue a blind homing movement.
            self.status = self.driver.read_status()
            now = time.monotonic()
            self.sample_inputs(now)
            metrics = self.compute_encoder_metrics()
            self.update_motion(now, metrics[0])
            self.handle_command()
            self.write_status(*metrics)
            time.sleep(STATUS_INTERVAL_SEC)


def main() -> None:
    parser = argparse.ArgumentParser(description="Paternoster Hardware-Backend")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--bench", action="store_true",
                       help="Nur entkoppelter, beaufsichtigter Motorprüfstand; keine Referenzfahrt")
    modes.add_argument("--enable-homing", action="store_true",
                       help="Referenzfahrt bewusst freigeben, Türen und unabhängige Abschaltung vorausgesetzt")
    parser.add_argument("--home-max-counts", type=int, help="Gemessene maximale Suchstrecke in Encoder-Counts")
    parser.add_argument("--home-timeout", type=float, default=120)
    parser.add_argument("--home-direction", choices=("forward", "reverse"), default="forward")
    parser.add_argument("--encoder-sign", type=int, choices=(-1, 1), default=1)
    parser.add_argument("--reference-gpio", type=int, default=23)
    parser.add_argument("--reference-active-high", action="store_true")
    parser.add_argument("--door-gpios", nargs="+", type=int, default=[24])
    args = parser.parse_args()
    pins = (GPIO_A, GPIO_B, args.reference_gpio, *args.door_gpios)
    if len(args.door_gpios) not in (1, 2) or len(set(pins)) != len(pins) or any(p < 2 or p > 27 for p in pins):
        parser.error("Eindeutige BCM-GPIOs 2–27, ein oder zwei Türkontakte")
    if args.enable_homing and (args.home_max_counts is None or args.home_max_counts <= 0):
        parser.error("--enable-homing erfordert eine gemessene positive --home-max-counts Grenze")
    if not 0 < args.home_timeout <= 300:
        parser.error("--home-timeout muss >0 und <=300 Sekunden sein")
    backend = UiBridgeBackend(args)
    def terminate(signum, frame):
        backend.running = False
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    failure = None
    try:
        backend.loop()
    except KeyboardInterrupt:
        print("\nAbbruch per Ctrl+C")
    except Exception as exc:
        failure = str(exc)
        print(f"Backendfehler: {exc}", file=sys.stderr)
        raise
    finally:
        backend.running = False
        backend.shutdown()
        try:
            atomic_write_text(STATUS_FILE, json.dumps({
                "TimestampUtc": utc_now_iso(), "BackendState": "offline",
                "ConnectionText": ("Backendfehler: " + failure if failure else "Backend beendet")
                    + "; Stillstand nicht bestätigt",
                "Simulation": False, **backend.session.snapshot(),
            }))
        except Exception:
            pass
        print("Backend gestoppt.")


if __name__ == "__main__":
    main()

