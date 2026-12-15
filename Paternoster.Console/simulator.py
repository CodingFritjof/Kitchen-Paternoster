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
    def __init__(self):
        self.raw = 2
        self.direction = 1
        self.enabled = False
        self.braked = False
        self.rpm = 0.0
        self.counts = 0.0
        self.accel = self.decel = 1.5
        self.info = "Simulation bereit"
        self.fault = 0

    def command(self, cmd):
        action = cmd.get("Action", "")
        if action in ("start_forward", "start_reverse", "set_raw", "set_target_rpm"):
            if self.fault or self.braked:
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
            self.enabled = False
            self.fault = 0
        elif action == "simulate_fault":
            self.fault = 1
            self.enabled = False
        else:
            raise ValueError("Unbekannter Befehl")
        self.info = action

    def step(self, dt):
        target = self.direction * rpm_for_raw(self.raw) if self.enabled else 0.0
        # Reverse through zero; linear full-scale ramp, not measured dynamics.
        if self.rpm * target < 0:
            target = 0.0
        rate = MAX_RPM / (self.accel if abs(target) > abs(self.rpm) else self.decel)
        old = self.rpm
        self.rpm += max(-rate*dt, min(rate*dt, target-self.rpm))
        self.counts += (old+self.rpm)/2 * dt * 2400/60

    def snapshot(self, state="online"):
        return dict(TimestampUtc=utc(), BackendState=state,
                    ConnectionText="SIMULATION – keine Hardware",
                    Wr8005=self.raw, TargetOutputRpm=rpm_for_raw(self.raw),
                    DriverOutputRpm=abs(self.rpm), EncoderRpm=self.rpm,
                    EncoderCounts=round(self.counts), IndexCount=0,
                    Direction="FWD" if self.rpm>0 else "REV" if self.rpm<0 else "UNK",
                    FaultHex=f"0x{self.fault:04X}",
                    FaultText="simulierter Fehler" if self.fault else "none",
                    LastCommandInfo=self.info, Warnings=[], Simulation=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tmp-root", type=Path, default=Path(__file__).resolve().parents[1]/"tmp"/"simulation")
    args = parser.parse_args()
    status = args.tmp_root/"Console"/"paternoster_status.json"
    command = args.tmp_root/"Ui"/"paternoster_command.json"
    for path in (status,command):
        path.parent.mkdir(parents=True, exist_ok=True)
    sim = Simulator()
    session = CommandSession()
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
            publish()
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        sim.enabled = False
        sim.rpm = 0
        publish("offline")

if __name__ == "__main__":
    main()

