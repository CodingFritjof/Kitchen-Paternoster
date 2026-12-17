import json
import math
import tempfile
import unittest
from pathlib import Path

from carousel import Carousel, DEFAULT_NAMES
from simulator import Simulator


class GeometryTests(unittest.TestCase):
    def test_alignment_wrapping_and_spacing(self):
        carousel = Carousel(tuple(f"Fach {i}" for i in range(1, 5)))
        for turns, slot in [(0, 1), (.25, 4), (.5, 3), (.75, 2), (1, 1),
                            (-.25, 2), (-.5, 3), (-1.25, 2), (12.75, 2)]:
            self.assertEqual(carousel.door_slot(turns), slot)
        self.assertIsNone(carousel.door_slot(.125))
        self.assertEqual(carousel.door_slot(.01), 1)
        self.assertIsNone(carousel.door_slot(.02))

    def test_target_shortest_path(self):
        carousel = Carousel(tuple(f"Fach {i}" for i in range(1, 5)))
        loop = carousel.counts_per_loop
        self.assertAlmostEqual(carousel.target_counts(0, 2), -.25 * loop)
        self.assertAlmostEqual(carousel.target_counts(0, 4), .25 * loop)
        self.assertAlmostEqual(carousel.target_counts(0, 3), .5 * loop)
        self.assertAlmostEqual(carousel.target_counts(1.02 * loop, 1), loop)
        for bad in (0, 5, True, 1.5, "1", None):
            with self.assertRaises(ValueError):
                carousel.target_counts(0, bad)

    def test_config(self):
        with tempfile.TemporaryDirectory() as d:
            config = Path(d)/"slots.json"
            self.assertEqual(Carousel.from_file(config, 2).names, DEFAULT_NAMES)
            config.write_text(json.dumps(["Tassen", "Teller", "Gläser"]), encoding="utf-8")
            self.assertEqual(Carousel.from_file(config, 3).names, ("Tassen", "Teller", "Gläser"))
            self.assertEqual(Carousel.from_file(config, 3).counts_per_loop, 7200)
            for bad in ({}, [], [None], [" "], ["x"]*33):
                config.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    Carousel.from_file(config, 2)
        for ratio in (0, -1, math.inf, math.nan, 101):
            with self.assertRaises(ValueError):
                Carousel(revs_per_loop=ratio)


    def test_default_and_dual_doors(self):
        self.assertEqual(len(Carousel().names), 8)
        carousel = Carousel(door_count=2)
        self.assertEqual(carousel.door_slots(0), [1, 2])
        self.assertEqual(carousel.door_slots(.125), [8, 1])
        self.assertEqual(carousel.door_slots(-.125), [2, 3])
        self.assertEqual(carousel.door_slots(.0625), [None, None])
        loop = carousel.counts_per_loop
        self.assertAlmostEqual(carousel.target_counts(0, 2), 0)
        self.assertAlmostEqual(carousel.target_counts(0, 3), -.125 * loop)
        self.assertAlmostEqual(carousel.target_counts(0, 8), .125 * loop)
        for doors in (0, 3, True, 1.5):
            with self.assertRaises(ValueError):
                Carousel(door_count=doors)
        with self.assertRaises(ValueError):
            Carousel(("Ein Fach",), door_count=2)

    def test_settings_priority_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"slots.json").write_text(json.dumps(["Alt 1", "Alt 2"]))
            self.assertEqual(Carousel.from_settings(root).names, ("Alt 1", "Alt 2"))
            cfg = root/"carousel_settings.json"
            data = dict(SlotCount=3, SlotNames=["Neu 1", "Neu 2", "Neu 3"], DoorCount=2, RevsPerLoop=4)
            cfg.write_text(json.dumps(data))
            carousel = Carousel.from_settings(root)
            self.assertEqual(carousel.names, tuple(data["SlotNames"]))
            self.assertEqual(carousel.door_count, 2)
            self.assertEqual(carousel.revs_per_loop, 4)
            self.assertEqual(Carousel.from_settings(root, .5).revs_per_loop, .5)
            for updates in (dict(SlotCount=9), dict(DoorCount=3), dict(RevsPerLoop="2")):
                cfg.write_text(json.dumps(data | updates))
                with self.assertRaises(ValueError):
                    Carousel.from_settings(root)


class CarouselSimulationTests(unittest.TestCase):
    def state(self, sim):
        return sim.snapshot()["Carousel"]

    def advance_until_arrival(self, sim, dt=.1):
        for _ in range(math.ceil(100/dt)):
            if sim.target_slot is None:
                return
            sim.step(dt)
        self.fail("Ziel wurde nicht erreicht")

    def test_manual_position_both_directions(self):
        sim = Simulator()
        sim.command(dict(Action="start_forward", TargetOutputRpm=6))
        sim.step(1)
        self.assertGreater(self.state(sim)["Turns"], 0)
        self.assertTrue(self.state(sim)["Moving"])
        self.assertFalse(self.state(sim)["ReadyAtDoor"])
        sim.command(dict(Action="stop"))
        sim.step(2)
        previous = self.state(sim)["Turns"]
        sim.command(dict(Action="start_reverse", TargetOutputRpm=6))
        sim.step(3)
        self.assertLess(self.state(sim)["Turns"], previous)

    def test_arrival_every_slot_and_variable_dt(self):
        for count in (1, 3, 4, 9, 32):
            for dt in (.025, .1, .4):
                sim = Simulator(Carousel(tuple(str(i) for i in range(count))))
                for slot in list(range(1, count+1)) + [1]:
                    sim.command(dict(Action="move_to_slot", SlotNumber=slot))
                    if sim.target_slot is not None:
                        self.assertEqual(self.state(sim)["TargetSlot"], slot)
                        self.assertFalse(self.state(sim)["ReadyAtDoor"])
                    self.advance_until_arrival(sim, dt)
                    state = self.state(sim)
                    self.assertEqual(state["DoorSlot"], slot)
                    self.assertTrue(state["ReadyAtDoor"])
                    self.assertIsNone(state["TargetSlot"])
                    self.assertEqual(sim.rpm, 0)
                    self.assertEqual(sim.raw, 0)

    def test_no_false_alignment_after_stopping_between_slots(self):
        sim = Simulator(Carousel(("1", "2", "3", "4")))
        sim.counts = sim.carousel.counts_per_loop * .125
        self.assertIsNone(self.state(sim)["DoorSlot"])
        self.assertFalse(self.state(sim)["ReadyAtDoor"])
        self.assertTrue(self.state(sim)["CanSelect"])

    def test_stop_fault_and_conflicting_commands(self):
        for interrupt in ("stop", "simulate_fault", "brake", "init_driver"):
            sim = Simulator()
            sim.command(dict(Action="move_to_slot", SlotNumber=3))
            sim.step(.4)
            for other in (dict(Action="move_to_slot", SlotNumber=2),
                          dict(Action="set_target_rpm", TargetOutputRpm=8)):
                with self.assertRaises(ValueError):
                    sim.command(other)
            sim.command(dict(Action=interrupt))
            self.assertIsNone(sim.target_slot)
            sim.step(2)
            previous = sim.counts
            sim.step(2)
            self.assertEqual(sim.counts, previous)
            self.assertFalse(self.state(sim)["Moving"])
        sim = Simulator()
        self.assertFalse(sim.snapshot("offline")["Carousel"]["ReadyAtDoor"])


    def test_dual_door_arrival_and_reconfiguration(self):
        sim = Simulator(Carousel(door_count=2))
        self.assertEqual(self.state(sim)["DoorSlots"], [1, 2])
        sim.command(dict(Action="move_to_slot", SlotNumber=2))
        self.assertEqual(sim.counts, 0)
        self.assertFalse(self.state(sim)["Moving"])
        sim.command(dict(Action="move_to_slot", SlotNumber=3))
        sim.step(.1)
        with self.assertRaises(ValueError):
            sim.reconfigure(Carousel(("A", "B", "C", "D"), door_count=2))
        self.advance_until_arrival(sim)
        self.assertEqual(self.state(sim)["DoorSlots"], [2, 3])
        self.assertTrue(self.state(sim)["ReadyAtDoor"])
        counts = sim.counts
        sim.reconfigure(Carousel(tuple("ABCDEFGH"), door_count=1))
        self.assertEqual(sim.counts, counts)
        self.assertEqual(self.state(sim)["DoorSlots"], [2])
        sim.reconfigure(Carousel(("A", "B", "C", "D"), door_count=2))
        self.assertEqual(sim.counts, 0)
        self.assertEqual(self.state(sim)["DoorSlots"], [1, 2])


if __name__ == "__main__":
    unittest.main()
