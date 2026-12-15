"""Idealised carousel geometry for the simulator, independent of hardware."""
import json
import math
from dataclasses import dataclass
from pathlib import Path

COUNTS_PER_OUTPUT_REV = 2400  # Existing simulator assumption, not calibrated hardware.
DEFAULT_NAMES = ("Fach 1", "Fach 2", "Fach 3", "Fach 4")
DEFAULT_REVS_PER_LOOP = 2.0  # Deliberately a demonstration ratio, not a real gear ratio.
DOOR_TOLERANCE_PITCH = 0.06  # ±6% of one compartment spacing.


@dataclass(frozen=True)
class Carousel:
    names: tuple[str, ...] = DEFAULT_NAMES
    revs_per_loop: float = DEFAULT_REVS_PER_LOOP

    def __post_init__(self):
        if not 1 <= len(self.names) <= 32 or any(
            not isinstance(name, str) or not name.strip() or len(name) > 40
            for name in self.names
        ):
            raise ValueError("1–32 Fachnamen mit maximal 40 Zeichen erwartet")
        if not math.isfinite(self.revs_per_loop) or not 0.25 <= self.revs_per_loop <= 100:
            raise ValueError("Simulationsübersetzung muss zwischen 0,25 und 100 Umdrehungen/Umlauf liegen")

    @classmethod
    def from_file(cls, file: Path, revs_per_loop: float):
        names = json.loads(file.read_text(encoding="utf-8")) if file.exists() else list(DEFAULT_NAMES)
        if not isinstance(names, list):
            raise ValueError("slots.json muss ein JSON-Array von Fachnamen sein")
        return cls(tuple(names), revs_per_loop)

    @property
    def counts_per_loop(self):
        return COUNTS_PER_OUTPUT_REV * self.revs_per_loop

    def turns(self, counts):
        # Unwrapped, signed position: interpolation remains correct across 0/1.
        return counts / self.counts_per_loop

    def door_slot(self, turns):
        """One-based index, or None between alignments."""
        pitch_index = -turns * len(self.names)
        nearest = round(pitch_index)
        if abs(pitch_index - nearest) <= DOOR_TOLERANCE_PITCH + 1e-10:
            return nearest % len(self.names) + 1
        return None

    def target_counts(self, counts, slot):
        if type(slot) is not int or not 1 <= slot <= len(self.names):
            raise ValueError("Ungültige Fachnummer")
        current = self.turns(counts)
        phase = -(slot - 1) / len(self.names)
        shortest = (phase - current + 0.5) % 1.0 - 0.5
        # Deterministic forward choice for exactly half a loop.
        if math.isclose(shortest, -0.5, abs_tol=1e-10):
            shortest = 0.5
        return (current + shortest) * self.counts_per_loop

    def snapshot(self, counts, target, moving, can_select):
        turns = self.turns(counts)
        door_slot = self.door_slot(turns)
        return dict(
            Turns=turns, Slots=list(self.names), DoorSlot=door_slot, TargetSlot=target,
            Moving=moving, CanSelect=can_select,
            ReadyAtDoor=can_select and door_slot is not None,
            RevsPerLoop=self.revs_per_loop,
        )
