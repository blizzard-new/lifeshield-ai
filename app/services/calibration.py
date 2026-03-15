from __future__ import annotations

import math


def _clamp01(value: float) -> float:
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


def _sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


class ConfidenceCalibrator:
    def __init__(
        self,
        mode: str = "sigmoid",
        temperature: float = 1.5,
        k: float = 5.0,
        b: float = 0.5,
    ) -> None:
        self.mode = (mode or "sigmoid").strip().lower()
        self.temperature = temperature if temperature > 0 else 1.5
        self.k = k
        self.b = b

    def calibrate(self, raw_score: float) -> float:
        score = _clamp01(float(raw_score))
        if self.mode == "temperature":
            value = score / self.temperature
            return _clamp01(_sigmoid(value))

        value = self.k * (score - self.b)
        return _clamp01(_sigmoid(value))
