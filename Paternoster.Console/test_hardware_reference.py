"""Fake GPIO / driver: no real imports, motor or Raspberry Pi required."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch, Mock


def load_backend(gpio):
    motor = types.ModuleType("motor_console")
    motor.BLD510B = Mock()
    motor.DriverState = Mock()
    motor.PORT, motor.BAUDRATE, motor.DEVICE_ID = "fake", 9600, 1
    spec = importlib.util.spec_from_file_location("fake_backend", Path(__file__).with_name("paternoster_testbench_backend.py"))
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"lgpio": gpio, "motor_console": motor, "fake_backend": mod}):
        spec.loader.exec_module(mod)
    return mod


class HardwareReferenceTests(unittest.TestCase):
    def test_quadrature_claims_alerts_and_uses_event_levels(self):
        gpio = Mock()
        gpio.gpiochip_open.return_value = 0
        gpio.gpio_read.return_value = 0
        gpio.BOTH_EDGES = 3
        mod = load_backend(gpio)
        encoder = mod.QuadratureEncoder(17, 27, sign=1)
        encoder.start()
        self.assertEqual([call.args for call in gpio.gpio_claim_alert.call_args_list],
                         [(0, 17, 3), (0, 27, 3)])
        # Levels from the event stream, even though gpio_read remains unchanged.
        for pin, level in [(27, 1), (17, 1), (27, 0), (17, 0)]:
            encoder._lgpio_ab_callback(0, pin, level, 0)
        self.assertEqual(encoder.snapshot()[0], 4)
        for pin, level in [(17, 1), (27, 1), (17, 0), (27, 0)]:
            encoder._lgpio_ab_callback(0, pin, level, 0)
        self.assertEqual(encoder.snapshot()[0], 0)
        encoder._lgpio_ab_callback(0, 27, 0, 0)
        self.assertEqual(encoder.invalid_transitions, 1)
        encoder.stop()
        gpio.gpiochip_close.assert_called_once_with(0)

    def test_stop_attempts_both_modbus_commands(self):
        mod = load_backend(Mock())
        backend = mod.UiBridgeBackend(types.SimpleNamespace(
            encoder_sign=1, home_max_counts=1000, home_timeout=20, home_direction="forward"))
        backend.driver.stop_natural.side_effect = OSError("serial down")
        with self.assertRaises(RuntimeError):
            backend.safe_stop()
        backend.driver.set_speed_raw.assert_called_once_with(0)
        self.assertTrue(backend.stop_failed)
