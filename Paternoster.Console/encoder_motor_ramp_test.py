#!/usr/bin/env python3

import csv
import math
import sys
import time
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    import lgpio  # type: ignore
except Exception:
    print("Fehler: Dieses Script erwartet lgpio.")
    print("Prüfe im aktiven Python/venv:")
    print("  python3 -c \"import lgpio; print('lgpio ok')\"")
    sys.exit(1)

try:
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except Exception:
    HAS_MATPLOTLIB = False

from motor_console import (
    BLD510B,
    DriverState,
    PORT,
    BAUDRATE,
    DEVICE_ID,
)


# --------------------------------------------------
# Encoder / GPIO
# --------------------------------------------------
GPIO_A = 17
GPIO_B = 27
GPIO_Z = 22
USE_INDEX = True

PPR = 600
COUNTS_PER_REV = PPR * 4

# Falls die Richtung invertiert ist:
# +1 = normal
# -1 = invertiert
ENCODER_SIGN = +1

# --------------------------------------------------
# Testsequenz
# --------------------------------------------------
SAMPLE_INTERVAL = 0.2
RPM_AVG_WINDOW = 5

RAMP_SEC = 1.5
HOLD_SEC = 5.0
STOP_SEC = 2.0

TEST_STEPS = [
    ("FWD", 2.0, HOLD_SEC),
    ("FWD", 4.0, HOLD_SEC),
    ("FWD", 6.0, HOLD_SEC),
    ("STOP", 0.0, STOP_SEC),
    ("REV", 2.0, HOLD_SEC),
    ("REV", 4.0, HOLD_SEC),
    ("REV", 6.0, HOLD_SEC),
    ("STOP", 0.0, STOP_SEC),
]

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
CSV_FILE = f"{TIMESTAMP}_encoder_motor_ramp_test.csv"
PLOT_FILE = f"{TIMESTAMP}_encoder_motor_ramp_test.png"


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
        try:
            if self._cb_a is not None:
                self._cb_a.cancel()
        except Exception:
            pass

        try:
            if self._cb_b is not None:
                self._cb_b.cancel()
        except Exception:
            pass

        try:
            if self._cb_z is not None:
                self._cb_z.cancel()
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
            return (
                self.state.position_counts,
                self.state.last_direction,
                self.state.index_count,
            )


def direction_to_text(direction: int) -> str:
    if direction > 0:
        return "FWD"
    if direction < 0:
        return "REV"
    return "UNK"


def set_driver_step(driver: BLD510B, mode: str, output_rpm: float) -> None:
    if mode == "FWD":
        driver.set_forward()
        driver.set_speed_output_rpm(output_rpm)
        driver.start()
    elif mode == "REV":
        driver.set_reverse()
        driver.set_speed_output_rpm(output_rpm)
        driver.start()
    elif mode == "STOP":
        driver.set_speed_raw(0)
        driver.stop_natural()
    else:
        raise ValueError(f"Unbekannter Modus: {mode}")


def main() -> None:
    print("Encoder + Motor Ramp Test")
    print(f"Motor port      : {PORT}")
    print(f"Encoder GPIO    : A={GPIO_A}, B={GPIO_B}, Z={'GPIO'+str(GPIO_Z) if USE_INDEX else 'disabled'}")
    print(f"PPR             : {PPR}")
    print(f"Counts / Rev    : {COUNTS_PER_REV}")
    print(f"CSV output      : {CSV_FILE}")
    if HAS_MATPLOTLIB:
        print(f"Plot output     : {PLOT_FILE}")
    print("")
    print("ACHTUNG: Der Motor wird automatisch vor/zurück fahren.")
    print("Sicherstellen, dass mechanisch alles frei läuft.")
    print("Start in 2 Sekunden...")
    time.sleep(2.0)

    encoder = QuadratureEncoder(GPIO_A, GPIO_B, GPIO_Z if USE_INDEX else None)
    encoder.start()

    state = DriverState()
    driver = BLD510B(PORT, BAUDRATE, DEVICE_ID, state)
    driver.connect()

    rows = []
    rpm_window = deque(maxlen=RPM_AVG_WINDOW)

    start_time = time.time()
    last_counts, _, _ = encoder.snapshot()
    last_time = start_time

    try:
        # Bekannte gute Registerwerte und Basis-Setup
        driver.fix_8002()
        time.sleep(0.1)
        driver.fix_8004()
        time.sleep(0.1)
        driver.set_mode_communication()
        time.sleep(0.1)
        driver.set_ramp(RAMP_SEC, RAMP_SEC)
        time.sleep(0.1)

        for step_index, (mode, target_rpm, duration_sec) in enumerate(TEST_STEPS, start=1):
            print("")
            print(f"=== STEP {step_index}/{len(TEST_STEPS)}: {mode} @ {target_rpm:.2f} rpm for {duration_sec:.1f}s ===")
            set_driver_step(driver, mode, target_rpm)

            step_start = time.time()
            while (time.time() - step_start) < duration_sec:
                time.sleep(SAMPLE_INTERVAL)

                now = time.time()
                elapsed = now - start_time
                step_elapsed = now - step_start

                counts, enc_direction, index_count = encoder.snapshot()
                delta_counts = counts - last_counts
                delta_time = now - last_time

                encoder_revs_delta = delta_counts / COUNTS_PER_REV
                encoder_rpm = (encoder_revs_delta / delta_time) * 60.0 if delta_time > 0 else 0.0
                encoder_rpm_abs = abs(encoder_rpm)

                rpm_window.append(encoder_rpm)
                encoder_rpm_avg = sum(rpm_window) / len(rpm_window)
                encoder_rpm_avg_abs = abs(encoder_rpm_avg)

                status = driver.read_status()
                drv_rpm_sw = status["actual_output_rpm_swapped"]
                drv_rpm_normal = status["actual_output_rpm"]
                wr_8005 = status["wr_8005"]
                enabled = status["enabled"]
                forward = status["forward"]
                brake = status["brake"]
                fault_raw = status["fault_raw"]
                faults = ",".join(status["faults"]) if status["faults"] else ""
                estimated_target = status["estimated_target_output_rpm"]

                rpm_diff = encoder_rpm_avg_abs - abs(drv_rpm_sw)

                row = {
                    "t_sec": round(elapsed, 3),
                    "step_index": step_index,
                    "step_mode": mode,
                    "step_elapsed_sec": round(step_elapsed, 3),
                    "target_output_rpm": target_rpm,
                    "estimated_target_output_rpm": round(estimated_target, 4),
                    "driver_enabled": int(enabled),
                    "driver_forward": int(forward),
                    "driver_brake": int(brake),
                    "driver_wr_8005": wr_8005,
                    "driver_actual_output_rpm_swapped": round(drv_rpm_sw, 6),
                    "driver_actual_output_rpm_normal": round(drv_rpm_normal, 6),
                    "encoder_counts": counts,
                    "encoder_delta_counts": delta_counts,
                    "encoder_direction": direction_to_text(enc_direction),
                    "encoder_rpm": round(encoder_rpm, 6),
                    "encoder_rpm_avg": round(encoder_rpm_avg, 6),
                    "encoder_revolutions_total": round(counts / COUNTS_PER_REV, 6),
                    "index_count": index_count,
                    "rpm_diff_avg_minus_driver_swapped": round(rpm_diff, 6),
                    "fault_raw": f"0x{fault_raw:04X}",
                    "faults": faults,
                }
                rows.append(row)

                print(
                    f"\rstep={step_index:>2} {mode:>4} "
                    f"| tgt={target_rpm:>4.1f} "
                    f"| wr={wr_8005:>3} "
                    f"| drv_sw={drv_rpm_sw:>7.3f} "
                    f"| enc={encoder_rpm:>7.3f} "
                    f"| enc_avg={encoder_rpm_avg:>7.3f} "
                    f"| cnt={counts:>7} "
                    f"| idx={index_count:>3} "
                    f"| fault=0x{fault_raw:04X}      ",
                    end="",
                    flush=True,
                )

                last_counts = counts
                last_time = now

        print("\n")
        print("Testsequenz fertig. Motor wird gestoppt.")
        driver.set_speed_raw(0)
        time.sleep(0.3)
        driver.stop_natural()
        time.sleep(0.5)

    except KeyboardInterrupt:
        print("\nAbbruch per Ctrl+C")
        try:
            driver.set_speed_raw(0)
            time.sleep(0.2)
            driver.stop_natural()
        except Exception:
            pass

    finally:
        try:
            driver.close()
        except Exception:
            pass

        try:
            encoder.stop()
        except Exception:
            pass

    if rows:
        fieldnames = list(rows[0].keys())
        with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
            writer.writeheader()
            writer.writerows(rows)

        print(f"CSV gespeichert: {CSV_FILE}")

        if HAS_MATPLOTLIB:
            t = [r["t_sec"] for r in rows]
            drv = [r["driver_actual_output_rpm_swapped"] for r in rows]
            enc = [r["encoder_rpm_avg"] for r in rows]
            tgt = [r["target_output_rpm"] for r in rows]

            plt.figure(figsize=(12, 6))
            plt.plot(t, drv, label="Driver actual rpm swapped")
            plt.plot(t, enc, label="Encoder rpm avg")
            plt.plot(t, tgt, label="Target rpm")
            plt.xlabel("Time [s]")
            plt.ylabel("Output RPM")
            plt.title("Encoder vs Driver RPM")
            plt.legend()
            plt.grid(True)
            plt.tight_layout()
            plt.savefig(PLOT_FILE, dpi=150)
            print(f"Plot gespeichert: {PLOT_FILE}")
        else:
            print("matplotlib nicht verfügbar, kein Plot erzeugt.")

    print("Fertig.")


if __name__ == "__main__":
    main()