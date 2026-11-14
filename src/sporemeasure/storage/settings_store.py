from __future__ import annotations

from pathlib import Path

from ..models import DisplaySettings
from .jsonio import read_json, write_json_atomic
from .paths import config_dir


class SettingsStore:
    """Application settings in the per-user application config directory."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else config_dir() / "settings.json"
        data = read_json(self.path)
        self._data: dict = data if isinstance(data, dict) else {}

    def display(self) -> DisplaySettings:
        return DisplaySettings.from_dict(self._data.get("display"))

    def set_display(self, display: DisplaySettings) -> None:
        self._data["display"] = display.to_dict()

    @property
    def last_dir(self) -> str:
        value = self._data.get("last_dir", "")
        if isinstance(value, str) and value and Path(value).is_dir():
            return value
        return str(Path.home())

    @last_dir.setter
    def last_dir(self, value: str) -> None:
        self._data["last_dir"] = value

    @property
    def last_calibration_id(self) -> str | None:
        return self._data.get("last_calibration_id")

    @last_calibration_id.setter
    def last_calibration_id(self, value: str | None) -> None:
        self._data["last_calibration_id"] = value

    def save(self) -> None:
        write_json_atomic(self.path, self._data)
