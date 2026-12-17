"""Idealised carousel geometry for the simulator, independent of hardware."""
import json
import math
from dataclasses import dataclass
from pathlib import Path

COUNTS_PER_OUTPUT_REV = 2400  # Existing simulator assumption, not calibrated hardware.
DEFAULT_NAMES = tuple(f"Fach {i}" for i in range(1, 9))
DEFAULT_REVS_PER_LOOP = 2.0  # Demonstration ratio, not a real gear ratio.
DOOR_TOLERANCE_PITCH = 0.06  # ±6% of one compartment spacing.
SETTINGS_FILENAME = "carousel_settings.json"


@dataclass(frozen=True)
class Carousel:
    names: tuple[str, ...] = DEFAULT_NAMES
    revs_per_loop: float = DEFAULT_REVS_PER_LOOP
    door_count: int = 1

    def __post_init__(self):
        if not 1 <= len(self.names) <= 32 or any(
            not isinstance(name, str) or not name.strip() or len(name) > 40
            for name in self.names
        ):
            raise ValueError("1–32 Fachnamen mit maximal 40 Zeichen erwartet")
        if type(self.door_count) is not int or self.door_count not in (1, 2):
            raise ValueError("Eine oder zwei Türen erwartet")
        if self.door_count > len(self.names):
            raise ValueError("Mindestens so viele Fächer wie Türen erforderlich")
        if (type(self.revs_per_loop) not in (int, float) or
                not math.isfinite(self.revs_per_loop) or not 0.25 <= self.revs_per_loop <= 100):
            raise ValueError("Simulationsübersetzung muss zwischen 0,25 und 100 Umdrehungen/Umlauf liegen")

    @classmethod
    def from_file(cls, file: Path, revs_per_loop: float):
        """Legacy names-only configuration."""
        names = json.loads(file.read_text(encoding="utf-8-sig")) if file.exists() else list(DEFAULT_NAMES)
        if not isinstance(names, list):
            raise ValueError("slots.json muss ein JSON-Array von Fachnamen sein")
        return cls(tuple(names), revs_per_loop)

    @classmethod
    def from_settings(cls, directory: Path, ratio_override=None):
        file = directory / SETTINGS_FILENAME
        if not file.exists():
            return cls.from_file(directory / "slots.json",
                                 DEFAULT_REVS_PER_LOOP if ratio_override is None else ratio_override)
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("carousel_settings.json muss ein JSON-Objekt sein")
        count = data.get("SlotCount")
        names = data.get("SlotNames")
        if type(count) is not int or not isinstance(names, list) or len(names) != count:
            raise ValueError("Fachanzahl und Fachnamen stimmen nicht überein")
        ratio = data.get("RevsPerLoop")
        doors = data.get("DoorCount")
        # Validate persisted data even when a CLI ratio override was supplied.
        config = cls(tuple(names), ratio, doors)
        return config if ratio_override is None else cls(config.names, ratio_override, config.door_count)

    @property
    def counts_per_loop(self):
        return COUNTS_PER_OUTPUT_REV * self.revs_per_loop

    def turns(self, counts):
        return counts / self.counts_per_loop

    def door_slots(self, turns):
        """One-based slots at the fixed adjacent access points; None between alignments."""
        pitch_index = -turns * len(self.names)
        nearest = round(pitch_index)
        if abs(pitch_index - nearest) > DOOR_TOLERANCE_PITCH + 1e-10:
            return [None] * self.door_count
        return [(nearest + door) % len(self.names) + 1 for door in range(self.door_count)]

    def door_slot(self, turns):
        return self.door_slots(turns)[0]

    def target_counts(self, counts, slot):
        if type(slot) is not int or not 1 <= slot <= len(self.names):
            raise ValueError("Ungültige Fachnummer")
        current = self.turns(counts)
        candidates = []
        for door in range(self.door_count):
            phase = (door - (slot - 1)) / len(self.names)
            shortest = (phase - current + 0.5) % 1.0 - 0.5
            if math.isclose(shortest, -0.5, abs_tol=1e-10):
                shortest = 0.5
            candidates.append(shortest)
        distance = min(map(abs, candidates))
        # Equal travel distance: prefer forward, then the first access point.
        shortest = max(d for d in candidates if math.isclose(abs(d), distance, abs_tol=1e-10))
        return (current + shortest) * self.counts_per_loop

    def snapshot(self, counts, target, moving, can_select):
        turns = self.turns(counts)
        door_slots = self.door_slots(turns)
        return dict(
            Turns=turns, Slots=list(self.names), DoorCount=self.door_count,
            DoorSlots=door_slots, DoorSlot=door_slots[0], TargetSlot=target,
            Moving=moving, CanSelect=can_select,
            ReadyAtDoor=can_select and all(slot is not None for slot in door_slots),
            RevsPerLoop=self.revs_per_loop,
        )
