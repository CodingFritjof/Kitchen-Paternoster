import unittest
from reference_inputs import ReferenceInputs


class FakeGPIO:
    SET_PULL_UP = 1
    SET_PULL_DOWN = 2

    def __init__(self):
        self.levels = {23: 1, 24: 1, 25: 1}
        self.claims = []

    def gpio_claim_input(self, chip, pin, flags):
        self.claims.append((pin, flags))

    def gpio_read(self, chip, pin):
        return self.levels[pin]


class InputTests(unittest.TestCase):
    def test_closed_stability_and_open_immediate(self):
        gpio = FakeGPIO()
        inputs = ReferenceInputs(gpio, 0, door_pins=(24, 25))
        inputs.start()
        self.assertEqual(inputs.read(0), (None, False))
        self.assertEqual(inputs.read(.1), (False, False))
        gpio.levels.update({23: 0, 24: 0, 25: 0})
        self.assertEqual(inputs.read(.2), (None, False))
        self.assertEqual(inputs.read(.3), (True, True))
        gpio.levels[25] = 1
        self.assertEqual(inputs.read(.31), (True, False))
        self.assertEqual(inputs.door_levels, [True, False])

    def test_active_high_and_read_failure(self):
        gpio = FakeGPIO()
        inputs = ReferenceInputs(gpio, 0, active_high=True)
        inputs.start()
        self.assertEqual(gpio.claims, [(23, 2), (24, 1)])
        inputs.read(0)
        self.assertEqual(inputs.read(.1), (True, False))
        gpio.levels[23] = -1
        with self.assertRaises(OSError):
            inputs.read(.2)
