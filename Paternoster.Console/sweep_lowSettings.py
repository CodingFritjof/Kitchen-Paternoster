#!/usr/bin/env python3

import csv
import statistics
import time
from dataclasses import dataclass
from datetime import datetime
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

# Sweep genau im interessanten unteren Bereich
WRITE_RAW_START = 0
WRITE_RAW_END = 20
WRITE_RAW_STEP = 1

RAMP_SEC = 1.0
SETTLE_TIME_SEC = 2.0
SAMPLES_PER_STEP = 10
SAMPLE_INTERVAL_SEC = 0.15

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
CSV_FILE = f"{TIMESTAMP}_bld510b_speed_test_lowrange.csv"
PLOT_FILE = f"{TIMESTAMP}_bld510b_speed_test_lowrange.png"

# Register
REG_CONTROL = 0x8000
REG_START_PARAMS = 0x8002
REG_RAMP = 0x8003
REG_MODE_8004 = 0x8004
REG_SPEED_SET = 0x8005
REG_ACTUAL_SPEED = 0x8018
REG_FAULT = 0x801B

# Control bits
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


PORT = detect_port()


@dataclass
class DriverState:
    communication_mode: bool = True
    forward: bool = True
    enabled: bool = False
    brake: bool = False
    pole_pairs: int = POLE_PAIRS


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
        print(f"Set ramp 0x8003 = 0x{value:04X}")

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
            "actual_output_rpm": actual_output_rpm,
            "actual_output_rpm_swapped": actual_output_rpm_swapped,
        }


def main():
    driver = BLD510B(PORT, BAUDRATE, DEVICE_ID)
    driver.connect()

    rows = []

    try:
        driver.restore_known_good_defaults()
        driver.set_ramp(RAMP_SEC)
        driver.set_mode_communication()
        driver.set_forward()

        print("\nSetze ersten Step und starte Motor einmal ...\n")
        first_step = WRITE_RAW_START
        driver.set_speed_written_raw(first_step)
        driver.start()
        time.sleep(SETTLE_TIME_SEC)

        for wr_8005 in range(WRITE_RAW_START, WRITE_RAW_END + 1, WRITE_RAW_STEP):
            logical_if_swapped = swap_u16(wr_8005)

            print(f"--- Step wr_8005 = {wr_8005} (logical_if_swapped = {logical_if_swapped}) ---")
            driver.set_speed_written_raw(wr_8005)

            time.sleep(SETTLE_TIME_SEC)

            rd_8005_samples = []
            actual_raw_samples = []
            actual_raw_swapped_samples = []
            out_rpm_sw_samples = []
            fault_samples = []

            for _ in range(SAMPLES_PER_STEP):
                s = driver.read_status()
                rd_8005_samples.append(s["speed_set_raw"])
                actual_raw_samples.append(s["actual_raw"])
                actual_raw_swapped_samples.append(s["actual_raw_swapped"])
                out_rpm_sw_samples.append(s["actual_output_rpm_swapped"])
                fault_samples.append(s["fault_raw"])
                time.sleep(SAMPLE_INTERVAL_SEC)

            row = {
                "wr_8005": wr_8005,
                "logical_if_swapped": logical_if_swapped,
                "rd_8005_avg": statistics.mean(rd_8005_samples),
                "avg_8018": statistics.mean(actual_raw_samples),
                "avg_8018_sw": statistics.mean(actual_raw_swapped_samples),
                "out_rpm_sw": statistics.mean(out_rpm_sw_samples),
                "fault_last": fault_samples[-1],
                "reg8002": s["reg8002"],
                "reg8004": s["reg8004"],
                "control_raw": s["control_raw"],
            }
            rows.append(row)

            print(
                f"wr_8005={row['wr_8005']:>2} | "
                f"logical_sw={row['logical_if_swapped']:>5} | "
                f"rd_8005={row['rd_8005_avg']:>8.2f} | "
                f"8018={row['avg_8018']:>10.2f} | "
                f"8018_sw={row['avg_8018_sw']:>10.2f} | "
                f"out_rpm_sw={row['out_rpm_sw']:>8.3f} | "
                f"fault=0x{row['fault_last']:04X}"
            )

        print("\nCSV schreiben ...")
        with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "wr_8005",
                    "logical_if_swapped",
                    "rd_8005_avg",
                    "avg_8018",
                    "avg_8018_sw",
                    "out_rpm_sw",
                    "fault_last",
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
            f"{'wr_8005':>8} | {'logical_sw':>10} | {'rd_8005':>10} | "
            f"{'avg_8018':>12} | {'avg_8018sw':>12} | {'out_rpm_sw':>12} | {'fault':>8}"
        )
        print("-" * 92)
        for r in rows:
            print(
                f"{r['wr_8005']:>8} | "
                f"{r['logical_if_swapped']:>10} | "
                f"{r['rd_8005_avg']:>10.2f} | "
                f"{r['avg_8018']:>12.2f} | "
                f"{r['avg_8018_sw']:>12.2f} | "
                f"{r['out_rpm_sw']:>12.3f} | "
                f"0x{r['fault_last']:04X}"
            )

        if HAS_MATPLOTLIB:
            x = [r["wr_8005"] for r in rows]
            y = [r["out_rpm_sw"] for r in rows]

            plt.figure(figsize=(9, 5))
            plt.plot(x, y, marker="o", label="out_rpm_sw")
            plt.xlabel("Written raw value to 0x8005")
            plt.ylabel("Swapped interpreted output rpm")
            plt.title("BLD-510B low-range sweep")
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