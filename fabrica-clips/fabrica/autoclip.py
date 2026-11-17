"""Auto-clip: detecta cuando gritas o te ríes fuerte en el micrófono."""
from __future__ import annotations

import math


def to_db(level: float) -> float:
    """Nivel lineal (0..1) de OBS a decibelios."""
    return 20.0 * math.log10(max(float(level), 1e-5))


class PeakDetector:
    """Dispara cuando el volumen supera el umbral de forma sostenida.

    `feed` recibe una lectura cada ~50 ms. Devuelve True una sola vez por
    momento: después respeta un tiempo de enfriamiento.
    """

    def __init__(self, threshold_db: float = -8.0, hold_ms: float = 300,
                 cooldown_s: float = 40, gap_ms: float = 200):
        self.threshold_db = threshold_db
        self.hold_s = hold_ms / 1000.0
        self.cooldown_s = cooldown_s
        self.gap_s = gap_ms / 1000.0
        self._loud_since: float | None = None
        self._last_loud = 0.0
        self._last_fire = -1e9

    def feed(self, now: float, db: float) -> bool:
        loud = db >= self.threshold_db
        if loud:
            if self._loud_since is None:
                self._loud_since = now
            self._last_loud = now
        elif self._loud_since is not None and now - self._last_loud > self.gap_s:
            self._loud_since = None  # el ruido se cortó antes de tiempo
        if (
            loud  # solo dispara mientras sigue sonando fuerte, no en el silencio
            and now - self._loud_since >= self.hold_s
            and now - self._last_fire >= self.cooldown_s
        ):
            self._last_fire = now
            self._loud_since = None
            return True
        return False
