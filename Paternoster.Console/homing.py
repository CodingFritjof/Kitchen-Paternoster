"""Hardware-independent, bounded reference search. No motor or GPIO imports."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class HomingConfig:
    max_counts: int
    timeout: float = 120.0
    direction: int = 1
    stall_timeout: float = 3.0
    settle_time: float = 0.5
    settle_timeout: float = 4.0
    debounce: float = 0.03

    def __post_init__(self):
        if type(self.max_counts) is not int or self.max_counts < 1:
            raise ValueError("Maximalen Encoder-Fahrweg in Counts angeben")
        if self.direction not in (-1, 1):
            raise ValueError("Referenzrichtung ungültig")
        for value in (self.timeout, self.stall_timeout, self.settle_time,
                      self.settle_timeout, self.debounce):
            if not math.isfinite(value) or value <= 0:
                raise ValueError("Referenz-Zeitgrenze ungültig")
        if self.settle_time >= self.settle_timeout:
            raise ValueError("Stillstandszeit muss kleiner als Abbruchzeit sein")


class DebouncedInput:
    """None until stable; doors additionally use the unfiltered open signal."""
    def __init__(self, delay):
        self.delay = delay
        self.raw = None
        self.changed = 0.0

    def update(self, value, now):
        if value != self.raw:
            self.raw, self.changed = value, now
        return value if now - self.changed >= self.delay else None


class Homing:
    ACTIVE = {"clearing", "seeking", "settling"}

    def __init__(self, config, start_drive, stop_drive):
        self.config = config
        self.start_drive = start_drive
        self.stop_drive = stop_drive
        self.state = "unreferenced"
        self.detail = "Referenzfahrt erforderlich"
        self.origin = None
        self.edge_counts = None
        self.travel = 0
        self.elapsed = 0
        self._start = self._last_motion = self._settle_start = 0.0
        self._still_since = None
        self._last_count = 0

    @property
    def active(self):
        return self.state in self.ACTIVE

    def invalidate(self, detail):
        self.origin = None
        self.state = "unreferenced"
        self.detail = detail

    def abort(self, detail, cancelled=False):
        self.origin = None
        self.state = "cancelled" if cancelled else "error"
        self.detail = detail
        # A failed stop never leaves a success or active reference state.
        try:
            self.stop_drive()
        except Exception as exc:
            self.state = "error"
            self.detail += f" – STOP nicht bestätigt: {exc}"
            raise

    def start(self, now, counts, sensor, doors_closed, still):
        if self.active or not doors_closed or not still or sensor is None:
            raise ValueError("Referenzfahrt nur bei Stillstand, geschlossenen Türen und stabilem Sensor")
        self.origin = self.edge_counts = None
        self.travel = self.elapsed = 0
        self._start = self._last_motion = now
        self._last_count = counts
        self._still_since = None
        # If already on the magnet, leave it first, then approach in the
        # same direction (one unique marker per loop, no reversal/backlash).
        self.state = "clearing" if sensor else "seeking"
        self.detail = "Magnet verlassen" if sensor else "Referenzmarke suchen"
        try:
            self.start_drive(self.config.direction)
        except Exception as exc:
            self.abort(f"Anfahren fehlgeschlagen: {exc}")
            raise

    def tick(self, now, counts, sensor, doors_closed, healthy, still):
        if not self.active:
            return
        delta = counts - self._last_count
        self._last_count = counts
        self.travel += abs(delta)
        self.elapsed = now - self._start
        if not doors_closed or not healthy:
            self.abort("Tür offen / Sensor- oder Treiberfehler")
            return
        if self.elapsed >= self.config.timeout or self.travel >= self.config.max_counts:
            self.abort("Referenzfahrt: Zeit- oder Fahrweggrenze erreicht")
            return
        if self.state != "settling":
            if delta * self.config.direction < 0:
                self.abort("Encoder-Richtung stimmt nicht mit Fahrtrichtung überein")
                return
            if delta:
                self._last_motion = now
            if now - self._last_motion >= self.config.stall_timeout:
                self.abort("Keine Encoderbewegung – Anschluss/Mechanik prüfen")
                return
        if self.state == "clearing" and sensor is False:
            self.state, self.detail = "seeking", "Referenzmarke suchen"
        elif self.state == "seeking" and sensor is True:
            if not self.travel:
                self.abort("Referenzsensor ohne Encoderbewegung ausgelöst")
                return
            self.edge_counts = counts
            self.state, self.detail = "settling", "Marke erkannt – Stillstand prüfen"
            self._settle_start = now
            self._still_since = None
            try:
                self.stop_drive()
            except Exception as exc:
                self.abort(f"Anhalten fehlgeschlagen: {exc}")
                raise
        elif self.state == "settling":
            if now - self._settle_start >= self.config.settle_timeout:
                self.abort("Stillstand nicht bestätigt")
                return
            if not still or delta:
                self._still_since = None
            elif self._still_since is None:
                self._still_since = now
            elif now - self._still_since >= self.config.settle_time:
                if sensor is not True:
                    self.abort("Nachlauf außerhalb der Referenzmarke")
                    return
                # Origin is the detected edge, not the stopped position.
                self.origin = self.edge_counts
                self.state, self.detail = "referenced", "Referenz erkannt und Stillstand bestätigt"

    def snapshot(self, counts, sensor, doors, can_start, available=True):
        return dict(State=self.state, Detail=self.detail, Active=self.active,
                    Referenced=self.origin is not None, SensorActive=sensor,
                    DoorsClosed=doors, CanStart=can_start, Available=available,
                    OriginCounts=self.origin,
                    RelativeCounts=None if self.origin is None else counts - self.origin,
                    TravelCounts=round(self.travel), ElapsedSeconds=round(self.elapsed, 1),
                    MaxCounts=self.config.max_counts, TimeoutSeconds=self.config.timeout)
