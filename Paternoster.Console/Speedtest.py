#!/usr/bin/env python3

import csv
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

from pymodbus.client import ModbusSerialClient

try:
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except Exception:
    HAS_MATPLOTLIB = False


# -----------------------------
# Konfiguration
# -----------------------------
BAUDRATE = 9600
DEVICE_ID = 1

GEAR_RATIO = 200.0
POLE_PAIRS = 4

GOOD_8002 = 0x1804
GOOD_8004 = 0xAA0F

# Zwei interessante Bereiche:
# 1) unten fein
# 2) oberer interessanter Bereich fein
WRITE_RAW_RANGES = [
    (0, 80, 2),
    (24800, 33000, 128),
]

INCLUDE_SPECIAL_VALUES = [65535]

RAMP_SEC = 1.0
SETTLE_TIME_SEC = 3.0
SAMPLES_PER_STEP = 10
SAMPLE_INTERVAL_SEC = 0.2

# Motor nur einmal starten und dann durchlaufen lassen
START_MOTOR_BEFORE_LOOP = True

CSV_FILE = "4/bld510b_speed_test_written_raw_continuous.csv"
PLOT_FILE = "4/bld510b_speed_test_written_raw_continuous.png"

# Register
REG_CONTROL = 0x8000
REG_START_PARAMS = 0x8002
REG_RAMP = 0x8003
REG_MODE_8004 = 0x8004
REG_SPEED_SET = 0x8005
REG_ACTUAL_SPEED = 0x8018
REG_FAULT = 0x801B

# Control bits (High-Byte von 0x8000)
BIT_EN = 0x01
BIT_FR = 0x02
BIT_BK = 0x04
BIT_NW = 0x08


def detect_port() -> str:
    by_id = Path("/dev/serial/by-id")
    if by_id.exists():
        entries = sorted(by_id.iterdir())
        if entries:
            return str(entries[0])

    for candidate in ["/dev/ttyACM0", "/dev/ttyACM1", "/dev/ttyUSB0", "/dev/ttyUSB1"]:
        if Path(candidate).exists():
            return candidate

    raise RuntimeError("Kein serieller Port gefunden.")


def swap_u16(value: int) -> int:
    value = max(0, min(65535, int(value)))
    return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)


def build_written_steps() -> list[int]:
    values = set()

    for start, end, step in WRITE_RAW_RANGES:
        if step <= 0:
            raise ValueError(f"Ungültige Schrittweite: {step}")

        current = start
        while current <= end:
            values.add(min(max(current, 0), 65535))
            current += step

        values.add(min(max(end, 0), 65535))

    for v in INCLUDE_SPECIAL_VALUES:
        values.add(min(max(v, 0), 65535))

    return sorted(values)


PORT = detect_port()


@dataclass
class DriverState:
    communication_mode: bool = True
    forward: bool = True
    enabled: bool = False
    brake: bool = False
    pole_pairs: int = POLE_PAIRS
    target_speed_written_raw: int = 0


class BLD510B:
    def __init__(self, port: str, baudrate: int, device_id: int):
        self.port = port
        self.device_id = device_id
        self.state = DriverState()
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
    def _u16_to_bytes(value: int):
        return (value >> 8) & 0xFF, value & 0xFF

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

    def restore_known_good_defaults(self) -> None:
        self.write_u16(REG_START_PARAMS, GOOD_8002)
        self.write_u16(REG_MODE_8004, GOOD_8004)
        print(f"Set 0x8002 = 0x{GOOD_8002:04X}")
        print(f"Set 0x8004 = 0x{GOOD_8004:04X}")

    def set_ramp(self, sec: float) -> None:
        accel = max(1, min(255, int(round(sec * 10))))
        decel = max(1, min(255, int(round(sec * 10))))
        value = self._bytes_to_u16(accel, decel)
        self.write_u16(REG_RAMP, value)
        print(f"Set ramp 0x8003 = 0x{value:04X} ({sec:.1f}s/{sec:.1f}s)")

    def set_mode_communication(self) -> None:
        self.state.communication_mode = True
        value = self.write_control()
        print(f"Set communication mode via 0x8000 = 0x{value:04X}")

    def set_forward(self) -> None:
        self.state.forward = True
        value = self.write_control()
        print(f"Set forward via 0x8000 = 0x{value:04X}")

    def start(self) -> None:
        self.state.enabled = True
        self.state.brake = False
        value = self.write_control()
        time.sleep(0.05)
        self.write_control()
        print(f"Start via 0x8000 = 0x{value:04X}")

    def stop(self) -> None:
        self.state.enabled = False
        self.state.brake = False
        value = self.write_control()
        print(f"Stop via 0x8000 = 0x{value:04X}")

    def set_speed_written_raw(self, written_raw_value: int) -> int:
        written_raw_value = max(0, min(65535, int(written_raw_value)))
        self.state.target_speed_written_raw = written_raw_value
        self.write_u16(REG_SPEED_SET, written_raw_value)
        return written_raw_value

    def read_status(self) -> dict:
        control_raw = self.read_u16(REG_CONTROL)
        speed_set_raw = self.read_u16(REG_SPEED_SET)
        actual_raw = self.read_u16(REG_ACTUAL_SPEED)
        actual_raw_swapped = swap_u16(actual_raw)
        fault_raw = self.read_u16(REG_FAULT)
        reg8002 = self.read_u16(REG_START_PARAMS)
        reg8004 = self.read_u16(REG_MODE_8004)

        _, pole_pairs = self._u16_to_bytes(control_raw)
        motor_poles = max(1, pole_pairs * 2)

        # normale Interpretation
        actual_motor_rpm = actual_raw * 20.0 / motor_poles
        actual_output_rpm = actual_motor_rpm / GEAR_RATIO

        # geswappte Interpretation
        actual_motor_rpm_swapped = actual_raw_swapped * 20.0 / motor_poles
        actual_output_rpm_swapped = actual_motor_rpm_swapped / GEAR_RATIO

        return {
            "control_raw": control_raw,
            "speed_set_raw": speed_set_raw,
            "actual_raw": actual_raw,
            "actual_raw_swapped": actual_raw_swapped,
            "fault_raw": fault_raw,
            "reg8002": reg8002,
            "reg8004": reg8004,
            "actual_motor_rpm": actual_motor_rpm,
            "actual_output_rpm": actual_output_rpm,
            "actual_motor_rpm_swapped": actual_motor_rpm_swapped,
            "actual_output_rpm_swapped": actual_output_rpm_swapped,
        }


def main():
    driver = BLD510B(PORT, BAUDRATE, DEVICE_ID)
    driver.connect()

    rows = []
    speed_steps = build_written_steps()

    try:
        driver.restore_known_good_defaults()
        driver.set_ramp(RAMP_SEC)
        driver.set_mode_communication()
        driver.set_forward()
        driver.stop()

        print("\nStarte verfeinerte Messreihe auf DIREKT geschriebenen 0x8005-Werten ...\n")
        print(f"Start motor before loop: {START_MOTOR_BEFORE_LOOP}")
        print(f"Anzahl Schritte: {len(speed_steps)}")
        print(f"Written raw steps: {speed_steps}\n")

        if START_MOTOR_BEFORE_LOOP and speed_steps:
            first_step = speed_steps[0]
            print(f"Vorstart mit erstem Step: 0x8005 = {first_step}")
            driver.set_speed_written_raw(first_step)
            driver.start()
            time.sleep(SETTLE_TIME_SEC)

        for index, written_step in enumerate(speed_steps):
            print(f"--- Step written raw 0x8005 = {written_step} ---")

            # Falls wir nicht schon vor der Schleife gestartet haben
            if not START_MOTOR_BEFORE_LOOP and index == 0:
                driver.set_speed_written_raw(written_step)
                driver.start()
            else:
                driver.set_speed_written_raw(written_step)

            time.sleep(SETTLE_TIME_SEC)

            speed_set_raw_samples = []
            actual_raw_samples = []
            actual_raw_swapped_samples = []
            actual_output_rpm_samples = []
            actual_output_rpm_swapped_samples = []
            fault_samples = []

            for _ in range(SAMPLES_PER_STEP):
                s = driver.read_status()
                speed_set_raw_samples.append(s["speed_set_raw"])
                actual_raw_samples.append(s["actual_raw"])
                actual_raw_swapped_samples.append(s["actual_raw_swapped"])
                actual_output_rpm_samples.append(s["actual_output_rpm"])
                actual_output_rpm_swapped_samples.append(s["actual_output_rpm_swapped"])
                fault_samples.append(s["fault_raw"])
                time.sleep(SAMPLE_INTERVAL_SEC)

            avg_speed_set_raw = statistics.mean(speed_set_raw_samples)
            avg_actual_raw = statistics.mean(actual_raw_samples)
            avg_actual_raw_swapped = statistics.mean(actual_raw_swapped_samples)
            avg_actual_output_rpm = statistics.mean(actual_output_rpm_samples)
            avg_actual_output_rpm_swapped = statistics.mean(actual_output_rpm_swapped_samples)
            last_fault = fault_samples[-1]

            row = {
                "speed_set_written_0x8005": written_step,
                "speed_set_readback_avg_0x8005": avg_speed_set_raw,
                "avg_actual_raw_0x8018": avg_actual_raw,
                "avg_actual_raw_0x8018_swapped": avg_actual_raw_swapped,
                "avg_actual_output_rpm": avg_actual_output_rpm,
                "avg_actual_output_rpm_swapped": avg_actual_output_rpm_swapped,
                "last_fault_0x801B": last_fault,
                "reg8002": s["reg8002"],
                "reg8004": s["reg8004"],
                "control_raw": s["control_raw"],
            }
            rows.append(row)

            print(
                f"wr_8005={written_step:>6} | "
                f"rd_8005={avg_speed_set_raw:>10.2f} | "
                f"8018={avg_actual_raw:>10.2f} | "
                f"8018_sw={avg_actual_raw_swapped:>10.2f} | "
                f"out={avg_actual_output_rpm:>8.3f} | "
                f"out_sw={avg_actual_output_rpm_swapped:>8.3f} | "
                f"fault=0x{last_fault:04X}"
            )

        print("\nCSV schreiben ...")
        with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "speed_set_written_0x8005",
                    "speed_set_readback_avg_0x8005",
                    "avg_actual_raw_0x8018",
                    "avg_actual_raw_0x8018_swapped",
                    "avg_actual_output_rpm",
                    "avg_actual_output_rpm_swapped",
                    "last_fault_0x801B",
                    "reg8002",
                    "reg8004",
                    "control_raw",
                ],
            )
            writer.writeheader()
            writer.writerows(rows)

        print(f"CSV gespeichert: {CSV_FILE}")

        print("\nTabelle:")
        print(
            f"{'wr_8005':>8} | {'rd_8005':>10} | {'avg_8018':>12} | {'avg_8018sw':>12} | "
            f"{'out_rpm':>10} | {'out_rpm_sw':>12} | {'fault':>8}"
        )
        print("-" * 96)
        for r in rows:
            print(
                f"{r['speed_set_written_0x8005']:>8} | "
                f"{r['speed_set_readback_avg_0x8005']:>10.2f} | "
                f"{r['avg_actual_raw_0x8018']:>12.2f} | "
                f"{r['avg_actual_raw_0x8018_swapped']:>12.2f} | "
                f"{r['avg_actual_output_rpm']:>10.3f} | "
                f"{r['avg_actual_output_rpm_swapped']:>12.3f} | "
                f"0x{r['last_fault_0x801B']:04X}"
            )

        if HAS_MATPLOTLIB:
            x = [r["speed_set_written_0x8005"] for r in rows]
            y_readback = [r["speed_set_readback_avg_0x8005"] for r in rows]
            y_raw = [r["avg_actual_raw_0x8018"] for r in rows]
            y_raw_sw = [r["avg_actual_raw_0x8018_swapped"] for r in rows]
            y_out = [r["avg_actual_output_rpm"] for r in rows]
            y_out_sw = [r["avg_actual_output_rpm_swapped"] for r in rows]

            plt.figure(figsize=(12, 6))
            plt.plot(x, y_readback, marker="o", label="0x8005 readback (avg)")
            plt.plot(x, y_raw, marker="o", label="0x8018 raw (avg)")
            plt.plot(x, y_raw_sw, marker="o", label="0x8018 raw swapped (avg)")
            plt.plot(x, y_out, marker="o", label="interpreted output rpm")
            plt.plot(x, y_out_sw, marker="o", label="interpreted output rpm swapped")
            plt.xlabel("Written raw value to 0x8005")
            plt.ylabel("Measured value")
            plt.title("BLD-510B refined speed test on directly written 0x8005 values (continuous)")
            plt.grid(True)
            plt.legend()
            plt.tight_layout()
            plt.savefig(PLOT_FILE, dpi=150)
            print(f"Plot gespeichert: {PLOT_FILE}")
        else:
            print("matplotlib nicht installiert, daher kein Plot erzeugt.")

    finally:
        driver.stop()
        driver.close()


if __name__ == "__main__":
    main()