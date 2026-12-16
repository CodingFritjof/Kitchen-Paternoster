import unittest
from simulator import Simulator


class SimulatorHomingTests(unittest.TestCase):
    def advance(self, sim, limit=2000):
        for _ in range(limit):
            if not sim.homing.active:
                return
            sim.step(.1)
        self.fail("Referenzfahrt ohne Ende")

    def test_unreferenced_to_referenced(self):
        sim = Simulator(unreferenced=True)
        self.assertFalse(sim.can_select)
        self.assertIsNone(sim.snapshot()["Carousel"]["DoorSlot"])
        with self.assertRaises(ValueError):
            sim.command(dict(Action="move_to_slot", SlotNumber=2))
        sim.command(dict(Action="home"))
        self.advance(sim)
        self.assertEqual(sim.homing.state, "referenced", sim.homing.detail)
        self.assertTrue(sim.can_select)
        sim.command(dict(Action="move_to_slot", SlotNumber=2))
        for _ in range(500):
            sim.step(.1)
            if sim.target_slot is None:
                break
        self.assertEqual(sim.snapshot()["Carousel"]["DoorSlot"], 2)

    def test_clear_marker_and_rehome(self):
        sim = Simulator()
        sim.command(dict(Action="home"))
        self.assertEqual(sim.homing.state, "clearing")
        self.advance(sim)
        self.assertEqual(sim.homing.state, "referenced", sim.homing.detail)

    def test_small_model_homing(self):
        from carousel import Carousel
        for ratio in (.25, .5, 2):
            sim = Simulator(Carousel(revs_per_loop=ratio), unreferenced=True)
            sim.command(dict(Action="home"))
            self.advance(sim)
            self.assertEqual(sim.homing.state, "referenced", sim.homing.detail)

    def test_missing_sensor(self):
        sim = Simulator(unreferenced=True, missing_reference=True)
        sim.command(dict(Action="home"))
        self.advance(sim)
        self.assertEqual(sim.homing.state, "error")
        self.assertFalse(sim.can_select)

    def test_stop_door_fault_and_conflicting_command(self):
        for action in ("stop", "simulate_open_door", "simulate_fault"):
            sim = Simulator(unreferenced=True)
            sim.command(dict(Action="home"))
            sim.step(.5)
            with self.assertRaises(ValueError):
                sim.command(dict(Action="start_reverse", TargetOutputRpm=5))
            sim.command(dict(Action=action))
            self.assertFalse(sim.homing.active)
            self.assertIsNone(sim.homing.origin)
            sim.step(2)
            self.assertEqual(sim.rpm, 0)
            self.assertFalse(sim.can_select)
