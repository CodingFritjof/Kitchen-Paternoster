#!/usr/bin/env python3

import csv
import sys
import time
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except Exception:
    HAS_MATPLOTLIB = False


# --------------------------------------------------
# Raspberry Pi Pin Mapping
# --------------------------------------------------
GPIO_A = 17   # Pin 11
GPIO_B = 27   # Pin 13
GPIO_Z = 22   # Pin 15, optional

# Encoder
PPR = 600
USE_INDEX = True
SAMPLE_INTERVAL = 0.2
RPM_AVG_WINDOW = 5          # gleitender Mittelwert
COUNTS_PER_REV = PPR * 4    # Quadratur auf allen Flanken

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
CSV_FILE = f"{TIMESTAMP}_encoder_live_test.csv"
PLOT_FILE = f"{TIMESTAMP}_encoder_live_test.png"


# --------------------------------------------------
# Backend-Auswahl
# --------------------------------------------------
BACKEND = None
lgpio = None
GPIO = None

try:
    import lgpio  # type: ignore
    BACKEND = "lgpio"
except Exception:
    try:
        import RPi.GPIO as GPIO  # type: ignore
        BACKEND = "RPi.GPIO"
    except Exception:
        print("Fehler: Weder 'lgpio' noch 'RPi.GPIO' verfügbar.")
        print("Installiere z. B.:")
        print("  sudo apt install -y python3-lgpio")
        print("oder im venv:")
        print("  python -m pip install RPi.GPIO")
        sys.exit(1)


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
        self._last_ab = 0

        self._chip = None
        self._cb_a = None
        self._cb_b = None
        self._cb_z = None

    def _read_ab(self) -> int:
        if BACKEND == "lgpio":
            a = lgpio.gpio_read(self._chip, self.gpio_a)
            b = lgpio.gpio_read(self._chip, self.gpio_b)
        else:
            a = GPIO.input(self.gpio_a)
            b = GPIO.input(self.gpio_b)
        return ((a & 1) << 1) | (b & 1)

    def _handle_ab_change(self) -> None:
        new_ab = self._read_ab()
        with self._lock:
            prev_ab = self._last_ab
            key = (prev_ab << 2) | new_ab
            delta = self.TRANSITIONS.get(key, 0)

            if delta != 0:
                self.state.position_counts += delta
                self.state.last_direction = delta

            self._last_ab = new_ab

    def _handle_index(self) -> None:
        with self._lock:
            self.state.index_count += 1

    # lgpio callbacks
    def _lgpio_ab_callback(self, chip, gpio, level, tick):
        if level in (0, 1):
            self._handle_ab_change()

    def _lgpio_z_callback(self, chip, gpio, level, tick):
        if level == 1:
            self._handle_index()

    # RPi.GPIO callbacks
    def _rpi_ab_callback(self, channel):
        self._handle_ab_change()

    def _rpi_z_callback(self, channel):
        self._handle_index()

    def start(self) -> None:
        if BACKEND == "lgpio":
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

        else:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(self.gpio_a, GPIO.IN)
            GPIO.setup(self.gpio_b, GPIO.IN)

            if self.gpio_z is not None:
                GPIO.setup(self.gpio_z, GPIO.IN)

            self._last_ab = self._read_ab()

            GPIO.add_event_detect(self.gpio_a, GPIO.BOTH, callback=self._rpi_ab_callback)
            GPIO.add_event_detect(self.gpio_b, GPIO.BOTH, callback=self._rpi_ab_callback)

            if self.gpio_z is not None:
                GPIO.add_event_detect(self.gpio_z, GPIO.RISING, callback=self._rpi_z_callback)

    def stop(self) -> None:
        if BACKEND == "lgpio":
            if self._cb_a is not None:
                self._cb_a.cancel()
            if self._cb_b is not None:
                self._cb_b.cancel()
            if self._cb_z is not None:
                self._cb_z.cancel()
            if self._chip is not None:
                lgpio.gpiochip_close(self._chip)
                self._chip = None
        else:
            try:
                GPIO.cleanup()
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
        return "FORWARD"
    if direction < 0:
        return "REVERSE"
    return "UNKNOWN"


def main() -> None:
    print(f"Encoder live test with backend: {BACKEND}")
    print(f"A=GPIO{GPIO_A}, B=GPIO{GPIO_B}, Z={'GPIO'+str(GPIO_Z) if USE_INDEX else 'disabled'}")
    print(f"PPR={PPR}, COUNTS_PER_REV={COUNTS_PER_REV}")
    print(f"CSV output: {CSV_FILE}")
    if HAS_MATPLOTLIB:
        print(f"Plot output: {PLOT_FILE}")
    print("Beenden mit Ctrl+C.\n")

    encoder = QuadratureEncoder(GPIO_A, GPIO_B, GPIO_Z if USE_INDEX else None)
    encoder.start()

    rows = []
    rpm_window = deque(maxlen=RPM_AVG_WINDOW)

    start_time = time.time()
    last_counts, _, _ = encoder.snapshot()
    last_time = start_time

    try:
        while True:
            time.sleep(SAMPLE_INTERVAL)

            now = time.time()
            elapsed = now - start_time
            counts, direction, index_count = encoder.snapshot()

            delta_counts = counts - last_counts
            delta_time = now - last_time

            revs = delta_counts / COUNTS_PER_REV
            rpm = (revs / delta_time) * 60.0 if delta_time > 0 else 0.0

            rpm_window.append(rpm)
            rpm_avg = sum(rpm_window) / len(rpm_window)

            row = {
                "t_sec": elapsed,
                "counts": counts,
                "delta_counts": delta_counts,
                "direction": direction_to_text(direction),
                "rpm": rpm,
                "rpm_avg": rpm_avg,
                "index_count": index_count,
            }
            rows.append(row)

            print(
                f"\rcounts={counts:>8} | "
                f"delta={delta_counts:>5} | "
                f"dir={direction_to_text(direction):>7} | "
                f"rpm={rpm:>8.3f} | "
                f"avg={rpm_avg:>8.3f} | "
                f"index={index_count:>3}",
                end="",
                flush=True,
            )

            last_counts = counts
            last_time = now

    except KeyboardInterrupt:
        print("\n\nBeende Encoder-Test ...")

    finally:
        encoder.stop()

        with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["t_sec", "counts", "delta_counts", "direction", "rpm", "rpm_avg", "index_count"],
            )
            writer.writeheader()
            writer.writerows(rows)

        print(f"CSV gespeichert: {CSV_FILE}")

        if HAS_MATPLOTLIB and rows:
            x = [r["t_sec"] for r in rows]
            y = [r["rpm_avg"] for r in rows]

            plt.figure(figsize=(10, 5))
            plt.plot(x, y, marker="o")
            plt.xlabel("Zeit [s]")
            plt.ylabel("RPM (gemittelt)")
            plt.title("Encoder live test")
            plt.grid(True)
            plt.tight_layout()
            plt.savefig(PLOT_FILE, dpi=150)
            print(f"Plot gespeichert: {PLOT_FILE}")


if __name__ == "__main__":
    main()