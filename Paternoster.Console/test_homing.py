import unittest
from homing import Homing, HomingConfig, DebouncedInput


class HomingTests(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.h = Homing(HomingConfig(1000, timeout=10),
                        lambda direction: self.commands.append(direction),
                        lambda: self.commands.append("stop"))

    def start(self, sensor=False):
        self.h.start(0, 0, sensor, True, True)

    def tick(self, t, counts, sensor=False, doors=True, healthy=True, still=False):
        self.h.tick(t, counts, sensor, doors, healthy, still)

    def test_seek_clear_stop_and_reference_edge(self):
        self.start(True)
        self.assertEqual(self.h.state, "clearing")
        self.tick(.1, 10, True)
        self.tick(.2, 20)
        self.assertEqual(self.h.state, "seeking")
        self.tick(.3, 30, True)
        self.assertEqual(self.commands, [1, "stop"])
        self.assertIsNone(self.h.origin)
        self.tick(.4, 33, True)
        self.tick(.5, 33, True, still=True)
        self.tick(1.1, 33, True, still=True)
        self.assertEqual(self.h.origin, 30)
        self.assertEqual(self.h.snapshot(33, True, True, True)["RelativeCounts"], 3)

    def test_guards(self):
        for sensor, doors, still in [(None, True, True), (False, False, True), (False, True, False)]:
            with self.assertRaises(ValueError):
                self.h.start(0, 0, sensor, doors, still)
        self.assertEqual(self.commands, [])

    def test_failure_modes(self):
        for t, counts, sensor, doors, healthy in [
            (3.1, 0, False, True, True), (1, -2, False, True, True),
            (1, 1000, False, True, True), (10, 10, False, True, True),
            (1, 10, False, False, True), (1, 10, False, True, False),
            (1, 0, True, True, True)]:
            self.h.invalidate("test")
            self.start()
            self.tick(t, counts, sensor, doors, healthy)
            self.assertEqual(self.h.state, "error")
            self.assertIsNone(self.h.origin)
            self.assertEqual(self.commands[-1], "stop")

    def test_overrun(self):
        self.start()
        self.tick(.1, 10, True)
        self.tick(.2, 20, False)
        self.tick(.3, 20, False, still=True)
        self.tick(.9, 20, False, still=True)
        self.assertEqual(self.h.state, "error")
        self.assertIsNone(self.h.origin)

    def test_stop_and_restart(self):
        self.start()
        self.h.abort("STOP", cancelled=True)
        self.assertEqual(self.h.state, "cancelled")
        self.start()
        self.assertEqual(self.h.state, "seeking")

    def test_failed_motor_stop(self):
        def fail():
            raise OSError("serial down")
        self.h.stop_drive = fail
        self.start()
        with self.assertRaises(OSError):
            self.h.abort("fault")
        self.assertEqual(self.h.state, "error")
        self.assertIsNone(self.h.origin)

    def test_debounce(self):
        d = DebouncedInput(.03)
        self.assertIsNone(d.update(True, 0))
        self.assertIsNone(d.update(False, .01))
        self.assertIsNone(d.update(True, .02))
        self.assertTrue(d.update(True, .06))
        self.assertIsNone(d.update(False, .07))
        self.assertFalse(d.update(False, .11))
