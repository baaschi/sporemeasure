from __future__ import annotations

from pathlib import Path

from ..models import Calibration
from .jsonio import read_json, write_json_atomic
from .paths import config_dir


class CalibrationStore:
    """Named calibrations kept in the per-user application config directory."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else config_dir() / "calibrations.json"
        self._items: list[Calibration] = []
        self.load()

    def load(self) -> None:
        data = read_json(self.path)
        items: list[Calibration] = []
        if isinstance(data, dict):
            for entry in data.get("calibrations", []):
                try:
                    items.append(Calibration.from_dict(entry))
                except (TypeError, ValueError, KeyError):
                    continue
        self._items = items

    def save(self) -> None:
        write_json_atomic(
            self.path,
            {"version": 1, "calibrations": [c.to_dict() for c in self._items]},
        )

    def all(self) -> list[Calibration]:
        return list(self._items)

    def get(self, calibration_id: str | None) -> Calibration | None:
        for c in self._items:
            if c.id == calibration_id:
                return c
        return None

    def find_by_name(self, name: str) -> Calibration | None:
        wanted = name.strip().casefold()
        for c in self._items:
            if c.name.strip().casefold() == wanted:
                return c
        return None

    def add(self, calibration: Calibration) -> None:
        self._items.append(calibration)
        self.save()

    def update(self, calibration: Calibration) -> None:
        for i, c in enumerate(self._items):
            if c.id == calibration.id:
                self._items[i] = calibration
                break
        else:
            self._items.append(calibration)
        self.save()

    def remove(self, calibration_id: str) -> None:
        self._items = [c for c in self._items if c.id != calibration_id]
        self.save()
