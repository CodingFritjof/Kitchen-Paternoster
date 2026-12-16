#!/usr/bin/env python3
"""Hardware-free JSON testbench. Never imports the real motor or GPIO driver."""
import argparse
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from bridge_protocol import CommandSession
from homing import Homing, HomingConfig
from carousel import Carousel, COUNTS_PER_OUTPUT_REV, SETTINGS_FILENAME

# Measured low-range CSV, raw 0..20, out_rpm_sw.
LOW = (0,1.2,2.40375,3.60375,4.825,6,7.20875,8.44625,9.70875,10.8725,12.09875,13.32375,14.565,15.61375,16.84875,18.25,19.305,20.285,21.0225,21.04,20.165)
MAX_RPM = max(LOW)

def rpm_for_raw(raw):
    if 0 <= raw <= 20:
        return LOW[raw]
    raise ValueError("Raw außerhalb des kalibrierten Simulationsbereichs 0..20")

def raw_for_rpm(rpm):
    if not math.isfinite(rpm) or not 0 <= rpm <= MAX_RPM:
        raise ValueError("RPM außerhalb des kalibrierten Bereichs")
    return min(range(20), key=lambda i: abs(LOW[i]-rpm))

def utc():
    return datetime.now(timezone.utc).isoformat()

class Simulator:
    def __init__(self, carousel=None, unreferenced=False, missing_reference=False):
        self.carousel = carousel if carousel is not None else Carousel()
        self.target_slot = None
        self.target_counts = None
        self.raw = 2
        self.direction = 1
        self.enabled = False
        self.braked = False
        self.rpm = 0.0
        self.counts = 0.0
        self.accel = self.decel = 1.5
        self.info = "Simulation bereit"
        self.fault = 0
        self.config_error = ""
        self.clock = 0.0
        self.doors_closed = True
        self.missing_reference = missing_reference
        self.homing = self.make_homing()
        if unreferenced:
            self.counts = self.carousel.counts_per_loop * .8
            self.raw = 0
        else:
            # Preserve the existing ready-to-use demonstration on ordinary starts.
            self.homing.origin = 0
            self.homing.state = "referenced"
            self.homing.detail = "Simulierter Nullpunkt (Startmodell)"

    def make_homing(self):
        return Homing(HomingConfig(math.ceil(self.carousel.counts_per_loop * 1.2),
                                   timeout=max(30, self.carousel.revs_per_loop * 12)),
                      self.start_reference_drive, self.stop_reference_drive)

    def start_reference_drive(self, direction):
        self.direction, self.raw, self.enabled = direction, min(5, max(1, int(5 * self.carousel.revs_per_loop / 2))), True

    def stop_reference_drive(self):
        self.enabled, self.raw = False, 0

    @property
    def sensor(self):
        return not self.missing_reference and (self.counts % self.carousel.counts_per_loop) <= .045 * self.carousel.counts_per_loop

    @property
    def stationary(self):
        return not self.enabled and not self.homing.active and abs(self.rpm) < 1e-6 and self.target_slot is None

    @property
    def can_home(self):
        return self.stationary and self.doors_closed and not self.braked and not self.fault

    @property
    def can_select(self):
        return self.can_home and self.homing.origin is not None

    def reconfigure(self, carousel):
        if not self.stationary:
            raise ValueError("Konfiguration nur im Stillstand übernehmen")
        # Changed geometry or ratio requires a new simulated origin.
        # Merely renaming slots or changing the number of openings preserves position.
        if len(self.carousel.names) != len(carousel.names) or self.carousel.revs_per_loop != carousel.revs_per_loop:
            known = self.homing.origin is not None
            self.counts = 0.0
            self.raw = 0
            self.carousel = carousel
            self.homing = self.make_homing()
            if known:
                self.homing.origin = 0
                self.homing.state = "referenced"
                self.homing.detail = "Simulierter Nullpunkt nach Modelländerung"
        self.carousel = carousel
        self.config_error = ""

    def cancel_target(self):
        self.target_slot = None
        self.target_counts = None

    def finish_target(self):
        self.counts = self.target_counts
        self.rpm = 0.0
        self.raw = 0
        self.enabled = False
        # LastCommandInfo is also the command ACK; leave it unchanged on arrival.
        self.cancel_target()

    def move_to_slot(self, slot):
        if not self.can_select:
            raise ValueError("Fachwahl nur bei stillstehender Simulation möglich")
        target = self.carousel.target_counts(self.counts - self.homing.origin, slot) + self.homing.origin
        self.target_counts = target
        self.target_slot = slot
        if abs(target - self.counts) < 1e-8:
            self.finish_target()
            return
        self.direction = 1 if target > self.counts else -1
        self.raw = 5  # 6 output RPM, demonstration speed from the measured curve.
        self.enabled = True

    def command(self, cmd):
        action = cmd.get("Action", "")
        if self.homing.active and action not in ("stop", "brake", "simulate_fault", "simulate_open_door"):
            raise ValueError("Referenzfahrt läuft – zuerst STOP")
        if action == "home":
            if not self.can_home:
                raise ValueError("Referenzfahrt nur bei Stillstand und geschlossenen Türen")
            self.homing.start(self.clock, self.counts, self.sensor, self.doors_closed, True)
        elif action == "simulate_open_door":
            self.doors_closed = False
            if self.homing.active:
                self.homing.abort("Simulierte Tür geöffnet")
            self.cancel_target()
            self.stop_reference_drive()
        elif action == "simulate_close_door":
            self.doors_closed = True
        elif action == "move_to_slot":
            self.move_to_slot(cmd.get("SlotNumber"))
        elif action in ("start_forward", "start_reverse", "set_raw", "set_target_rpm"):
            if self.target_slot is not None:
                raise ValueError("Zuerst automatische Fachfahrt stoppen")
            if self.fault or self.braked or not self.doors_closed:
                raise ValueError("Simulation gesperrt")
            if action == "set_raw":
                raw = int(cmd["Wr8005"])
                rpm_for_raw(raw)
            else:
                target = float(cmd["TargetOutputRpm"])
                raw = raw_for_rpm(target) if target > 0 or action == "set_target_rpm" else int(cmd["Wr8005"])
                rpm_for_raw(raw)
            self.raw = raw
            if action.startswith("start_"):
                self.direction = 1 if action == "start_forward" else -1
                self.enabled = True
        elif action in ("stop", "brake"):
            if self.homing.active:
                self.homing.abort("Referenzfahrt abgebrochen", cancelled=True)
            self.cancel_target()
            self.enabled = False
            self.raw = 0
            if action == "brake":
                self.braked = True
                self.rpm = 0.0
        elif action == "release_brake":
            self.braked = False
        elif action == "set_ramp":
            a, d = float(cmd.get("AccelSec", 1.5)), float(cmd.get("DecelSec", 1.5))
            if not all(math.isfinite(x) and 0.1 <= x <= 60 for x in (a,d)):
                raise ValueError("Ungültige Rampe")
            self.accel, self.decel = a,d
        elif action == "init_driver":
            self.homing.invalidate("Treiber neu initialisiert")
            self.cancel_target()
            self.enabled = False
            self.fault = 0
        elif action == "simulate_fault":
            if self.homing.active:
                self.homing.abort("Simulierter Treiberfehler")
            else:
                self.homing.invalidate("Simulierter Treiberfehler")
            self.cancel_target()
            self.fault = 1
            self.enabled = False
        else:
            raise ValueError("Unbekannter Befehl")
        self.info = action

    def step(self, dt):
        # Substeps prevent crossing the virtual marker in one large update.
        if self.homing.active and dt > .05:
            while dt > 1e-9:
                part = min(dt, .05)
                self.step(part)
                dt -= part
            return
        self.clock += dt
        target = self.direction * rpm_for_raw(self.raw) if self.enabled else 0.0
        if self.target_counts is not None:
            distance = abs(self.target_counts - self.counts) / COUNTS_PER_OUTPUT_REV
            # Braking speed from the idealised constant-deceleration model.
            # The final integration step is clamped at the target, not a hardware claim.
            brake_limit = math.sqrt(120 * (MAX_RPM / self.decel) * distance)
            target = self.direction * min(abs(target), brake_limit)
        # Reverse through zero; linear full-scale ramp, not measured dynamics.
        if self.rpm * target < 0:
            target = 0.0
        rate = MAX_RPM / (self.accel if abs(target) > abs(self.rpm) else self.decel)
        old = self.rpm
        self.rpm += max(-rate*dt, min(rate*dt, target-self.rpm))
        self.counts += (old+self.rpm)/2 * dt * COUNTS_PER_OUTPUT_REV/60
        if self.target_counts is not None and (self.target_counts - self.counts) * self.direction <= 0:
            self.finish_target()
        if self.homing.active:
            self.homing.tick(self.clock, self.counts, self.sensor, self.doors_closed,
                             not self.fault, abs(self.rpm) < 1e-6 and not self.enabled)

    def snapshot(self, state="online"):
        referenced = self.homing.origin is not None
        position = self.carousel.snapshot(
            self.counts - (self.homing.origin or 0), self.target_slot,
            self.enabled or abs(self.rpm) > 1e-6 or self.homing.active,
            self.can_select and state == "online")
        if not referenced:
            position.update(DoorSlots=[None] * self.carousel.door_count, DoorSlot=None, ReadyAtDoor=False)
        return dict(TimestampUtc=utc(), BackendState=state,
                    ConnectionText="SIMULATION – keine Hardware",
                    Wr8005=self.raw, TargetOutputRpm=rpm_for_raw(self.raw),
                    DriverOutputRpm=abs(self.rpm), EncoderRpm=self.rpm,
                    EncoderCounts=round(self.counts), IndexCount=0,
                    Direction="FWD" if self.rpm>0 else "REV" if self.rpm<0 else "UNK",
                    FaultHex=f"0x{self.fault:04X}",
                    FaultText="simulierter Fehler" if self.fault else "none",
                    LastCommandInfo=self.info, Warnings=[self.config_error] if self.config_error else [],
                    ConfigurationError=self.config_error, Simulation=True,
                    ManualAllowed=self.doors_closed,
                    Homing=self.homing.snapshot(round(self.counts), self.sensor, self.doors_closed,
                                                self.can_home and state == "online"),
                    DoorInputs=[self.doors_closed] * self.carousel.door_count,
                    Carousel=position)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tmp-root", type=Path, default=Path(__file__).resolve().parents[1]/"tmp"/"simulation")
    parser.add_argument("--revs-per-loop", type=float, default=None,
                        help="Demo-Übersetzung: Motorabtriebsumdrehungen pro vollständigem Fachumlauf")
    parser.add_argument("--unreferenced", action="store_true", help="Ohne gültigen Nullpunkt starten")
    parser.add_argument("--missing-reference", action="store_true", help="Defekten Referenzsensor simulieren")
    args = parser.parse_args()
    status = args.tmp_root/"Console"/"paternoster_status.json"
    command = args.tmp_root/"Ui"/"paternoster_command.json"
    for path in (status,command):
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        carousel = Carousel.from_settings(args.tmp_root/"Ui", args.revs_per_loop)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    sim = Simulator(carousel, args.unreferenced or args.missing_reference, args.missing_reference)
    session = CommandSession()
    settings_file = args.tmp_root/"Ui"/SETTINGS_FILENAME

    def settings_stamp():
        try:
            stat = settings_file.stat()
            return (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except FileNotFoundError:
            return None

    config_seen = settings_stamp()

    # Ignore commands left behind by a previous session.
    seen = command.stat().st_mtime_ns if command.exists() else None
    def publish(state="online"):
        tmp = status.with_suffix(".json.sim.tmp")
        tmp.write_text(json.dumps(sim.snapshot(state) | session.snapshot()), encoding="utf-8")
        os.replace(tmp,status)
    print("SIMULATION:", status, flush=True)
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            sim.step(min(now-last, 0.5))
            last = now
            try:
                stamp = command.stat().st_mtime_ns
                if stamp != seen:
                    cmd = json.loads(command.read_text(encoding="utf-8"))
                    seen = stamp
                    if not isinstance(cmd, dict):
                        raise ValueError("JSON-Objekt erwartet")
                    session.begin(cmd)
                    sim.command(cmd)
                    session.result = "ok"
            except FileNotFoundError:
                pass
            except (ValueError, KeyError, TypeError, OSError) as exc:
                session.result = "error"
                sim.info = f"Befehlsfehler: {exc}"
            # Settings are data, not a motor command. The simulator applies them
            # only while stationary. Malformed files never replace the active model.
            if sim.stationary:
                try:
                    config_stamp = settings_stamp()
                    if config_stamp != config_seen:
                        config_seen = config_stamp
                        sim.reconfigure(Carousel.from_settings(args.tmp_root/"Ui"))
                except (ValueError, OSError) as exc:
                    sim.config_error = f"Einstellungen nicht übernommen: {exc}"
            publish()
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        if sim.homing.active:
            sim.homing.abort("Simulator beendet", cancelled=True)
        sim.cancel_target()
        sim.enabled = False
        sim.rpm = 0
        publish("offline")

if __name__ == "__main__":
    main()

