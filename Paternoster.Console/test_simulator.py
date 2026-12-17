import unittest
from simulator import Simulator, rpm_for_raw, raw_for_rpm

class SimulatorTests(unittest.TestCase):
    def test_curve(self):
        self.assertAlmostEqual(rpm_for_raw(10),12.09875)
        self.assertEqual(raw_for_rpm(6),5)
        with self.assertRaises(ValueError):
            rpm_for_raw(100)
    def test_motion(self):
        s=Simulator()
        s.command(dict(Action="start_forward",TargetOutputRpm=6))
        s.step(1)
        self.assertGreater(s.counts,0)
        s.command(dict(Action="stop"))
        s.step(2)
        self.assertEqual(s.rpm,0)
    def test_reverse(self):
        s=Simulator()
        s.command(dict(Action="start_reverse",TargetOutputRpm=6))
        s.step(1)
        self.assertLess(s.counts,0)
        self.assertEqual(s.snapshot()["IndexCount"],0)
    def test_fault(self):
        s=Simulator()
        s.command(dict(Action="simulate_fault"))
        with self.assertRaises(ValueError):
            s.command(dict(Action="start_forward",TargetOutputRpm=6))

if __name__ == "__main__":
    unittest.main()
