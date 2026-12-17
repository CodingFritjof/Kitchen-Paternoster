#!/usr/bin/env python3

# Wichtige bekannte gute Werte für diesen BLD-510B:
# 0x8002 = 0x1804
# 0x8004 = 0xAA0F
# 0x8003 = Rampenwert, z.B. 0x0A0A für 1.0s / 1.0s
#
# Aktueller Stand aus den Tests:
# - 0x8000 wirkt normal: High-Byte = Control-Flags, Low-Byte = Polpaare
# - 0x8005 soll für die Praxis im kleinen geschriebenen Bereich genutzt werden
# - 0x8018 wird primär byte-swapped interpretiert
# - oberer Bereich von 0x8005 zeigt praktisch nur ein Plateau

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from pymodbus.client import ModbusSerialClient


# --------------------------------------------------
# Auto-Port-Erkennung
# --------------------------------------------------
def detect_port() -> str:
    by_id = Path("/dev/serial/by-id")
    if by_id.exists():
        entries = sorted(by_id.iterdir())
        if entries:
            return str(entries[0])

    for candidate in [
        "/dev/ttyACM0",
        "/dev/ttyACM1",
        "/dev/ttyUSB0",
        "/dev/ttyUSB1",
    ]:
        if Path(candidate).exists():
            return candidate

    raise RuntimeError("Kein serieller Port gefunden.")


def parse_int(s: str) -> int:
    s = s.strip().lower()
    if s.startswith("0x"):
        return int(s, 16)
    return int(s)


def swap_u16(value: int) -> int:
    value = max(0, min(65535, int(value)))
    return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)


PORT = detect_port()
BAUDRATE = 9600
DEVICE_ID = 1

GEAR_RATIO = 200.0
POLE_PAIRS = 4

# Register
REG_CONTROL = 0x8000
REG_RESERVED_8001 = 0x8001
REG_START_PARAMS = 0x8002
REG_RAMP = 0x8003
REG_MODE_RAW = 0x8004          # nur lesen, außer bewusstes Fixen
REG_SPEED_SET = 0x8005
REG_RESERVED_8006 = 0x8006
REG_SITE_ADDR = 0x8007

REG_ACTUAL_SPEED = 0x8018
REG_RESERVED_8019 = 0x8019
REG_RESERVED_801A = 0x801A
REG_FAULT = 0x801B

# Control bits (High-Byte von 0x8000)
BIT_EN = 0x01
BIT_FR = 0x02
BIT_BK = 0x04
BIT_NW = 0x08

DEFAULT_OUTPUT_RPM = 2.0
DEFAULT_RAMP_SEC = 1.0

KNOWN_GOOD_8002 = 0x1804
KNOWN_GOOD_8004 = 0xAA0F

# Kennlinie aus dem aktuellen Teststand:
# geschriebenes wr_8005 -> beobachtete, byte-swapped interpretierte Ausgangsdrehzahl
# Achtung: aktuell Leerlauf / testnaher Zustand. Unter Last später ggf. nachkalibrieren.
WR_TO_OUTPUT_RPM_CURVE: List[Tuple[int, float]] = [
    (0, 0.000),
    (2, 2.402),
    (4, 4.828),
    (6, 7.218),
    (8, 9.729),
    (10, 12.110),
    (12, 14.579),
    (14, 16.871),
    (16, 19.335),
    (18, 20.850),
    (20, 20.869),
]

FAULT_FLAGS: Dict[int, str] = {
    0x01: "Blockierter Rotor",
    0x02: "Überstrom",
    0x04: "Hallwert abnormal",
    0x08: "Busspannung zu niedrig",
    0x10: "Busspannung zu hoch",
    0x20: "Stromspitzenalarm",
}


def interpolate_piecewise(x: float, points: List[Tuple[float, float]]) -> float:
    if not points:
        raise ValueError("Keine Kennlinienpunkte vorhanden.")

    pts = sorted(points, key=lambda p: p[0])

    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]

    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        if x0 <= x <= x1:
            if x1 == x0:
                return y0
            t = (x - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)

    return pts[-1][1]


def output_rpm_to_wr_8005(output_rpm: float) -> int:
    # Inverse Interpolation über die gemessene Kennlinie
    rpm_curve = [(rpm, wr) for wr, rpm in WR_TO_OUTPUT_RPM_CURVE]
    wr = interpolate_piecewise(output_rpm, rpm_curve)
    return max(0, min(65535, int(round(wr))))


def wr_8005_to_estimated_output_rpm(wr_8005: int) -> float:
    return interpolate_piecewise(float(wr_8005), [(float(wr), rpm) for wr, rpm in WR_TO_OUTPUT_RPM_CURVE])


@dataclass
class DriverState:
    communication_mode: bool = True
    forward: bool = True
    enabled: bool = False
    brake: bool = False
    output_rpm_target: float = DEFAULT_OUTPUT_RPM
    accel_sec: float = DEFAULT_RAMP_SEC
    decel_sec: float = DEFAULT_RAMP_SEC
    pole_pairs: int = POLE_PAIRS
    target_wr_8005: int = 0


class BLD510B:
    def __init__(self, port: str, baudrate: int, device_id: int, state: DriverState):
        self.device_id = device_id
        self.state = state
        self.port = port
        self.client = ModbusSerialClient(
            port=port,
            baudrate=baudrate,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=1,
        )

    def connect(self) -> None:
        print(f"Using serial port: {self.port}")
        print(f"Connecting to {self.port} @ {BAUDRATE} baud")
        if not self.client.connect():
            raise RuntimeError("Verbindung zum Controller fehlgeschlagen.")
        print("Connection OK")

    def close(self) -> None:
        self.client.close()

    @staticmethod
    def _u16_to_bytes(value: int) -> Tuple[int, int]:
        hi = (value >> 8) & 0xFF
        lo = value & 0xFF
        return hi, lo

    @staticmethod
    def _bytes_to_u16(hi: int, lo: int) -> int:
        return ((hi & 0xFF) << 8) | (lo & 0xFF)

    def write_u16(self, address: int, value: int) -> None:
        try:
            result = self.client.write_register(
                address=address,
                value=value,
                device_id=self.device_id,
            )
        except TypeError:
            result = self.client.write_register(
                address=address,
                value=value,
                slave=self.device_id,
            )

        if result.isError():
            raise RuntimeError(f"Fehler beim Schreiben 0x{address:04X}: {result}")

    def read_u16(self, address: int) -> int:
        try:
            result = self.client.read_holding_registers(
                address=address,
                count=1,
                device_id=self.device_id,
            )
        except TypeError:
            result = self.client.read_holding_registers(
                address=address,
                count=1,
                slave=self.device_id,
            )

        if result.isError():
            raise RuntimeError(f"Fehler beim Lesen 0x{address:04X}: {result}")

        return result.registers[0]

    def build_control_value(self) -> int:
        flags = 0

        if self.state.enabled:
            flags |= BIT_EN
        if self.state.forward:
            flags |= BIT_FR
        if self.state.brake:
            flags |= BIT_BK
        if self.state.communication_mode:
            flags |= BIT_NW

        return self._bytes_to_u16(flags, self.state.pole_pairs)

    def write_control(self) -> int:
        value = self.build_control_value()
        self.write_u16(REG_CONTROL, value)
        return value

    def set_mode_communication(self) -> None:
        self.state.communication_mode = True
        value = self.write_control()
        print(f"COMM mode set, CTRL=0x{value:04X}")

    def set_mode_analog(self) -> None:
        self.state.communication_mode = False
        value = self.write_control()
        print(f"ANALOG mode set, CTRL=0x{value:04X}")

    def set_forward(self) -> None:
        self.state.forward = True
        value = self.write_control()
        print(f"FORWARD sent, CTRL=0x{value:04X}")

    def set_reverse(self) -> None:
        self.state.forward = False
        value = self.write_control()
        print(f"REVERSE sent, CTRL=0x{value:04X}")

    def start(self) -> None:
        self.state.enabled = True
        self.state.brake = False
        value = self.write_control()

        time.sleep(0.05)
        self.write_control()

        # geschriebenen Sollwert nach Enable nochmal setzen
        self.set_speed_raw(self.state.target_wr_8005)
        print(f"START sent, CTRL=0x{value:04X}")

    def stop_natural(self) -> None:
        self.state.enabled = False
        self.state.brake = False
        value = self.write_control()
        print(f"STOP sent, CTRL=0x{value:04X}")

    def stop_brake(self) -> None:
        self.state.enabled = True
        self.state.brake = True
        value = self.write_control()
        print(f"BRAKE sent, CTRL=0x{value:04X}")

    def release_brake(self) -> None:
        self.state.brake = False
        value = self.write_control()
        print(f"RELEASE BRAKE, CTRL=0x{value:04X}")

    def set_speed_raw(self, wr_8005: int) -> None:
        wr_8005 = max(0, min(65535, int(wr_8005)))
        self.state.target_wr_8005 = wr_8005
        self.write_u16(REG_SPEED_SET, wr_8005)
        est_rpm = wr_8005_to_estimated_output_rpm(wr_8005)
        print(f"SPEED raw set: wr_8005={wr_8005} (estimated output ~{est_rpm:.2f} rpm)")

    def set_speed_output_rpm(self, output_rpm: float) -> None:
        output_rpm = max(0.0, output_rpm)
        self.state.output_rpm_target = output_rpm

        wr_8005 = output_rpm_to_wr_8005(output_rpm)
        self.state.target_wr_8005 = wr_8005
        self.write_u16(REG_SPEED_SET, wr_8005)

        est_rpm = wr_8005_to_estimated_output_rpm(wr_8005)
        print(
            f"SPEED set: target_output={output_rpm:.2f} rpm -> "
            f"wr_8005={wr_8005} (estimated output ~{est_rpm:.2f} rpm)"
        )

    def get_speed_output_rpm_target(self) -> float:
        return self.state.output_rpm_target

    def set_ramp(self, accel_sec: float, decel_sec: float) -> None:
        accel = max(1, min(255, int(round(accel_sec * 10))))
        decel = max(1, min(255, int(round(decel_sec * 10))))

        self.state.accel_sec = accel / 10.0
        self.state.decel_sec = decel / 10.0

        value = self._bytes_to_u16(accel, decel)
        self.write_u16(REG_RAMP, value)
        print(f"RAMP set: accel={self.state.accel_sec:.1f}s decel={self.state.decel_sec:.1f}s (0x{value:04X})")

    def fix_8002(self) -> None:
        self.write_u16(REG_START_PARAMS, KNOWN_GOOD_8002)
        print(f"0x8002 auf 0x{KNOWN_GOOD_8002:04X} gesetzt")

    def fix_8004(self) -> None:
        self.write_u16(REG_MODE_RAW, KNOWN_GOOD_8004)
        print(f"0x8004 auf 0x{KNOWN_GOOD_8004:04X} gesetzt")

    def restore_defaults(self) -> None:
        self.write_u16(REG_START_PARAMS, KNOWN_GOOD_8002)
        self.write_u16(REG_MODE_RAW, KNOWN_GOOD_8004)
        print(f"0x8002 = 0x{KNOWN_GOOD_8002:04X} und 0x8004 = 0x{KNOWN_GOOD_8004:04X} zurückgesetzt")

    def decode_faults(self, fault_raw: int) -> List[str]:
        hi, _lo = self._u16_to_bytes(fault_raw)
        active = []
        for mask, text in FAULT_FLAGS.items():
            if hi & mask:
                active.append(text)
        return active

    def read_status(self) -> Dict[str, object]:
        control_raw = self.read_u16(REG_CONTROL)
        start_params_raw = self.read_u16(REG_START_PARAMS)
        speed_set_raw = self.read_u16(REG_SPEED_SET)
        actual_speed_raw = self.read_u16(REG_ACTUAL_SPEED)
        actual_speed_raw_swapped = swap_u16(actual_speed_raw)
        fault_raw = self.read_u16(REG_FAULT)
        ramp_raw = self.read_u16(REG_RAMP)
        mode_raw = self.read_u16(REG_MODE_RAW)

        control_hi, control_lo = self._u16_to_bytes(control_raw)
        start_hi, start_lo = self._u16_to_bytes(start_params_raw)
        mode_hi, mode_lo = self._u16_to_bytes(mode_raw)
        fault_hi, fault_lo = self._u16_to_bytes(fault_raw)
        ramp_hi, ramp_lo = self._u16_to_bytes(ramp_raw)

        motor_poles = max(1, control_lo * 2)

        # normale Interpretation
        actual_motor_rpm = actual_speed_raw * 20.0 / motor_poles
        actual_output_rpm = actual_motor_rpm / GEAR_RATIO

        # geswappte Interpretation - das ist aktuell der Primärwert
        actual_motor_rpm_swapped = actual_speed_raw_swapped * 20.0 / motor_poles
        actual_output_rpm_swapped = actual_motor_rpm_swapped / GEAR_RATIO

        sensor_mode = "unbekannt"
        if mode_lo == 0x0F:
            sensor_mode = "sensored"
        elif mode_lo == 0x10:
            sensor_mode = "sensorless"

        warnings = []
        if start_params_raw != KNOWN_GOOD_8002:
            warnings.append(f"0x8002 ist 0x{start_params_raw:04X}, erwartet 0x{KNOWN_GOOD_8002:04X}")
        if mode_raw != KNOWN_GOOD_8004:
            warnings.append(f"0x8004 ist 0x{mode_raw:04X}, erwartet 0x{KNOWN_GOOD_8004:04X}")
        if speed_set_raw > 20:
            warnings.append(f"wr_8005 liegt bei {speed_set_raw} und damit außerhalb des aktuell bevorzugten kleinen Arbeitsbereichs")

        return {
            "control_raw": control_raw,
            "control_hi": control_hi,
            "pole_pairs": control_lo,
            "motor_poles": motor_poles,
            "mode_comm": bool(control_hi & BIT_NW),
            "enabled": bool(control_hi & BIT_EN),
            "forward": bool(control_hi & BIT_FR),
            "brake": bool(control_hi & BIT_BK),

            "start_params_raw": start_params_raw,
            "start_params_hi": start_hi,
            "start_params_lo": start_lo,

            "wr_8005": speed_set_raw,
            "estimated_target_output_rpm": wr_8005_to_estimated_output_rpm(speed_set_raw),

            "actual_raw": actual_speed_raw,
            "actual_raw_swapped": actual_speed_raw_swapped,

            "actual_motor_rpm": actual_motor_rpm,
            "actual_output_rpm": actual_output_rpm,

            "actual_motor_rpm_swapped": actual_motor_rpm_swapped,
            "actual_output_rpm_swapped": actual_output_rpm_swapped,

            "ramp_accel_sec": ramp_hi / 10.0,
            "ramp_decel_sec": ramp_lo / 10.0,

            "mode_reg_8004": mode_raw,
            "mode_reg_8004_hi": mode_hi,
            "mode_reg_8004_lo": mode_lo,
            "sensor_mode": sensor_mode,

            "fault_raw": fault_raw,
            "fault_hi": fault_hi,
            "fault_lo": fault_lo,
            "faults": self.decode_faults(fault_raw),

            "warnings": warnings,
        }

    def print_status(self) -> None:
        s = self.read_status()

        print("\n--- STATUS ---")
        print(f"Control register     : 0x{s['control_raw']:04X}")
        print(f"Control byte         : 0x{s['control_hi']:02X}")
        print(f"Pole pairs           : {s['pole_pairs']}")
        print(f"Motor poles          : {s['motor_poles']}")
        print(f"Mode via NW bit      : {'COMMUNICATION' if s['mode_comm'] else 'ANALOG / SV'}")
        print(f"Enabled              : {s['enabled']}")
        print(f"Direction            : {'FORWARD' if s['forward'] else 'REVERSE'}")
        print(f"Brake                : {s['brake']}")

        print(f"Reg 0x8002 raw       : 0x{s['start_params_raw']:04X}")
        print(f"Reg 0x8002 hi/lo     : 0x{s['start_params_hi']:02X} / 0x{s['start_params_lo']:02X}")

        print(f"wr_8005              : {s['wr_8005']}")
        print(f"Target est. output   : {s['estimated_target_output_rpm']:.2f} rpm")

        print(f"Actual raw 0x8018    : {s['actual_raw']}")
        print(f"Actual raw swapped   : {s['actual_raw_swapped']}")
        print(f"Actual output rpm    : {s['actual_output_rpm']:.3f}   (normal)")
        print(f"Actual output rpm    : {s['actual_output_rpm_swapped']:.3f}   (swapped, primär)")

        print(f"Ramp accel           : {s['ramp_accel_sec']:.1f} s")
        print(f"Ramp decel           : {s['ramp_decel_sec']:.1f} s")

        print(f"Reg 0x8004 raw       : 0x{s['mode_reg_8004']:04X}")
        print(f"Reg 0x8004 hi/lo     : 0x{s['mode_reg_8004_hi']:02X} / 0x{s['mode_reg_8004_lo']:02X}")
        print(f"Sensor mode          : {s['sensor_mode']}")

        print(f"Fault register       : 0x{s['fault_raw']:04X}")
        print(f"Fault high byte      : 0x{s['fault_hi']:02X}")
        print(f"Fault low byte       : 0x{s['fault_lo']:02X}")
        if s["faults"]:
            print("Decoded faults       : " + ", ".join(s["faults"]))
        else:
            print("Decoded faults       : none")

        if s["warnings"]:
            print("Warnings             :")
            for w in s["warnings"]:
                print(f"  - {w}")

        print("--------------\n")

    def status_line(self) -> str:
        s = self.read_status()
        faults = ",".join(s["faults"]) if s["faults"] else "none"
        warn = " !WARN!" if s["warnings"] else ""
        return (
            f"mode={'COMM' if s['mode_comm'] else 'ANALOG'} | "
            f"en={int(s['enabled'])} dir={'FWD' if s['forward'] else 'REV'} brk={int(s['brake'])} | "
            f"wr_8005={s['wr_8005']} | "
            f"actual_sw={s['actual_output_rpm_swapped']:.3f} rpm | "
            f"raw=0x{s['actual_raw']:04X} sw=0x{s['actual_raw_swapped']:04X} | "
            f"fault=0x{s['fault_raw']:04X} [{faults}]{warn}"
        )

    def dump_registers(self) -> None:
        print("\n--- REGISTER DUMP ---")
        regs = list(range(0x8000, 0x8008)) + list(range(0x8018, 0x801C))
        for reg in regs:
            try:
                val = self.read_u16(reg)
                hi, lo = self._u16_to_bytes(val)
                print(f"0x{reg:04X} = 0x{val:04X}   hi=0x{hi:02X} lo=0x{lo:02X}   dec={val}")
            except Exception as e:
                print(f"0x{reg:04X} = ERROR: {e}")
        print("---------------------\n")


class StatusWatcher:
    def __init__(self, driver: BLD510B, interval: float = 0.5):
        self.driver = driver
        self.interval = interval
        self._running = False
        self._thread = None

    def _loop(self):
        while self._running:
            try:
                print("\r" + self.driver.status_line() + " " * 24, end="", flush=True)
            except Exception as e:
                print(f"\n[watch error] {e}")
            time.sleep(self.interval)

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        if not self._running:
            return
        self._running = False
        if self._thread:
            self._thread.join(timeout=1)
        print()


def print_help() -> None:
    print(
        """
Befehle:
  h / help            Hilfe
  p / status          Vollständigen Status anzeigen
  dump                Alle wichtigen Register dumpen

  read <hexaddr>      Einzelnes Register lesen, z.B. read 0x8004
  write <addr> <val>  Einzelnes Register schreiben, z.B. write 0x8002 0x1804

  fix8002             Setzt 0x8002 auf 0x1804
  fix8004             Setzt 0x8004 auf 0xAA0F
  defaults            Setzt 0x8002 und 0x8004 auf bekannte gute Werte

  watch on            Live-Status ein
  watch off           Live-Status aus

  mode comm           Kommunikationsmodus aktivieren (nur NW-Bit)
  mode analog         Analogmodus (SV) aktivieren

  f                   Richtung vorwärts
  r                   Richtung rückwärts

  start               Motor starten
  stop                Natürlich stoppen
  brake               Bremsstopp
  release             Bremse lösen

  speed <rpm>         Ausgangsdrehzahl über Kennlinie setzen
  raw <wert>          wr_8005 direkt setzen
  +                   Ausgangsdrehzahl +0.5 rpm
  -                   Ausgangsdrehzahl -0.5 rpm

  ramp <sec>          Beschl. und Bremsrampe gemeinsam setzen
  accel <sec>         Nur Beschleunigungsrampe setzen
  decel <sec>         Nur Bremsrampe setzen

  q / quit            Beenden

Wichtig:
  - EN muss physisch auf GND liegen
  - BK für Normalbetrieb offen lassen
  - Dieses Script behandelt 0x8018 primär byte-swapped
  - Für 0x8005 wird aktuell der kleine Bereich bevorzugt
"""
    )


def main() -> None:
    state = DriverState()
    driver = BLD510B(
        port=PORT,
        baudrate=BAUDRATE,
        device_id=DEVICE_ID,
        state=state,
    )
    watcher = None

    driver.connect()

    try:
        watcher = StatusWatcher(driver, interval=0.5)

        print("BLD-510B Motor Console")
        print_help()

        driver.set_mode_communication()
        driver.set_ramp(DEFAULT_RAMP_SEC, DEFAULT_RAMP_SEC)
        driver.set_speed_output_rpm(DEFAULT_OUTPUT_RPM)
        driver.stop_natural()
        driver.print_status()

        while True:
            cmd = input("> ").strip()
            if not cmd:
                continue

            parts = cmd.split()
            op = parts[0].lower()

            try:
                if op in ("h", "help"):
                    print_help()

                elif op in ("p", "status"):
                    driver.print_status()

                elif op == "dump":
                    driver.dump_registers()

                elif op == "read":
                    if len(parts) != 2:
                        print("Benutzung: read <addr>")
                        continue
                    addr = parse_int(parts[1])
                    val = driver.read_u16(addr)
                    hi, lo = driver._u16_to_bytes(val)
                    print(f"0x{addr:04X} = 0x{val:04X} (hi=0x{hi:02X}, lo=0x{lo:02X}, dec={val})")

                elif op == "write":
                    if len(parts) != 3:
                        print("Benutzung: write <addr> <value>")
                        continue
                    addr = parse_int(parts[1])
                    value = parse_int(parts[2])
                    driver.write_u16(addr, value)
                    print(f"Wrote 0x{value:04X} to 0x{addr:04X}")

                elif op == "fix8002":
                    driver.fix_8002()
                    driver.print_status()

                elif op == "fix8004":
                    driver.fix_8004()
                    driver.print_status()

                elif op == "defaults":
                    driver.restore_defaults()
                    driver.print_status()

                elif op == "watch":
                    if len(parts) != 2:
                        print("Benutzung: watch on | watch off")
                        continue
                    if parts[1].lower() == "on":
                        watcher.start()
                        print("Status-Watch aktiv.")
                    elif parts[1].lower() == "off":
                        watcher.stop()
                        print("Status-Watch aus.")
                    else:
                        print("Benutzung: watch on | watch off")

                elif op == "mode":
                    if len(parts) != 2:
                        print("Benutzung: mode comm | mode analog")
                        continue

                    mode = parts[1].lower()
                    if mode == "comm":
                        driver.set_mode_communication()
                        print("Kommunikationsmodus aktiv.")
                    elif mode == "analog":
                        driver.set_mode_analog()
                        print("Analogmodus aktiv.")
                    else:
                        print("Unbekannter Modus.")
                    driver.print_status()

                elif op == "f":
                    driver.set_forward()
                    print("Richtung: vorwärts")
                    driver.print_status()

                elif op == "r":
                    driver.set_reverse()
                    print("Richtung: rückwärts")
                    driver.print_status()

                elif op == "start":
                    driver.start()
                    print("Motor gestartet.")
                    driver.print_status()

                elif op == "stop":
                    driver.stop_natural()
                    print("Motor natürlich gestoppt.")
                    driver.print_status()

                elif op == "brake":
                    driver.stop_brake()
                    print("Bremsstopp aktiv.")
                    driver.print_status()

                elif op == "release":
                    driver.release_brake()
                    print("Bremse gelöst.")
                    driver.print_status()

                elif op == "speed":
                    if len(parts) != 2:
                        print("Benutzung: speed <ausgangsrpm>")
                        continue
                    rpm = float(parts[1])
                    driver.set_speed_output_rpm(rpm)
                    driver.print_status()

                elif op == "raw":
                    if len(parts) != 2:
                        print("Benutzung: raw <wr_8005>")
                        continue
                    wr = parse_int(parts[1])
                    driver.set_speed_raw(wr)
                    driver.print_status()

                elif op == "+":
                    new_rpm = driver.get_speed_output_rpm_target() + 0.5
                    driver.set_speed_output_rpm(new_rpm)
                    driver.print_status()

                elif op == "-":
                    new_rpm = max(0.0, driver.get_speed_output_rpm_target() - 0.5)
                    driver.set_speed_output_rpm(new_rpm)
                    driver.print_status()

                elif op == "ramp":
                    if len(parts) != 2:
                        print("Benutzung: ramp <sekunden>")
                        continue
                    sec = float(parts[1])
                    driver.set_ramp(sec, sec)
                    driver.print_status()

                elif op == "accel":
                    if len(parts) != 2:
                        print("Benutzung: accel <sekunden>")
                        continue
                    sec = float(parts[1])
                    driver.set_ramp(sec, driver.state.decel_sec)
                    driver.print_status()

                elif op == "decel":
                    if len(parts) != 2:
                        print("Benutzung: decel <sekunden>")
                        continue
                    sec = float(parts[1])
                    driver.set_ramp(driver.state.accel_sec, sec)
                    driver.print_status()

                elif op in ("q", "quit"):
                    driver.stop_natural()
                    print("Beende.")
                    break

                else:
                    print("Unbekannter Befehl. 'help' zeigt die Hilfe.")

            except Exception as e:
                print(f"Fehler: {e}")

    finally:
        if watcher:
            watcher.stop()
        driver.close()


if __name__ == "__main__":
    main()