"""BCM GPIO inputs shared by the hardware backend and motor-free sensor test."""
import time
from homing import DebouncedInput


class ReferenceInputs:
    def __init__(self, gpio, chip, reference_pin=23, active_high=False, door_pins=(24,)):
        if len(set((reference_pin, *door_pins))) != 1 + len(door_pins):
            raise ValueError("GPIO mehrfach belegt")
        self.gpio, self.chip = gpio, chip
        self.reference_pin, self.active_high = reference_pin, active_high
        self.door_pins = door_pins
        self.reference_filter = DebouncedInput(.03)
        self.door_filters = [DebouncedInput(.05) for _ in door_pins]
        self.reference = None
        self.doors_closed = None
        self.door_levels = []

    def start(self):
        bias = self.gpio.SET_PULL_DOWN if self.active_high else self.gpio.SET_PULL_UP
        self.gpio.gpio_claim_input(self.chip, self.reference_pin, bias)
        for pin in self.door_pins:
            self.gpio.gpio_claim_input(self.chip, pin, self.gpio.SET_PULL_UP)

    def read(self, now):
        def level(pin):
            value = self.gpio.gpio_read(self.chip, pin)
            if value not in (0, 1):
                raise OSError(f"GPIO {pin}: ungültiger Pegel")
            return value
        self.reference = self.reference_filter.update(level(self.reference_pin) == int(self.active_high), now)
        self.door_levels = []
        for pin, debounce in zip(self.door_pins, self.door_filters):
            raw_closed = level(pin) == 0
            stable = debounce.update(raw_closed, now)
            # Open or disconnected is an immediate inhibit; closing requires stability.
            self.door_levels.append(raw_closed and stable is True)
        self.doors_closed = all(self.door_levels) if self.door_pins else None
        return self.reference, self.doors_closed


def main():
    import argparse
    import lgpio
    parser = argparse.ArgumentParser(description="Nur Sensoren lesen – keine Motoransteuerung")
    parser.add_argument("--reference-gpio", type=int, default=23)
    parser.add_argument("--reference-active-high", action="store_true")
    parser.add_argument("--door-gpios", type=int, nargs="+", default=[24])
    args = parser.parse_args()
    chip = lgpio.gpiochip_open(0)
    try:
        inputs = ReferenceInputs(lgpio, chip, args.reference_gpio,
                                 args.reference_active_high, tuple(args.door_gpios))
        inputs.start()
        previous = None
        while True:
            state = inputs.read(time.monotonic())
            current = (state[0], tuple(inputs.door_levels))
            if current != previous:
                print(f"Referenz={current[0]} | Türen geschlossen={current[1]}", flush=True)
                previous = current
            time.sleep(.02)
    except KeyboardInterrupt:
        pass
    finally:
        lgpio.gpiochip_close(chip)


if __name__ == "__main__":
    main()
