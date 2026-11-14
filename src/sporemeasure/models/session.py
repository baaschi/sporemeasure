from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

from .calibration import Calibration
from .measurement import Measurement

SCALE_BAR_POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right")


def _known(cls, data: dict) -> dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


@dataclass
class ScaleBarSettings:
    visible: bool = True
    position: str = "bottom-right"
    color: str = "#ffffff"
    thickness: float = 0.0  # image pixels, 0 = automatic
    fixed_length: float = 0.0  # µm, 0 = automatic "nice" length
    show_text: bool = True

    @classmethod
    def from_dict(cls, data: dict | None) -> "ScaleBarSettings":
        obj = cls(**_known(cls, data or {}))
        if obj.position not in SCALE_BAR_POSITIONS:
            obj.position = "bottom-right"
        return obj


@dataclass
class DisplaySettings:
    """Appearance settings. Sizes are in image pixels; 0 means automatic
    (scaled to the image height) so that exported images look right at any
    resolution."""

    line_color: str = "#ff3b30"
    label_background_color: str | None = None
    line_width: float = 0.0
    font_size: int = 0
    show_labels: bool = True
    decimals: int = 2
    scale_bar: ScaleBarSettings = field(default_factory=ScaleBarSettings)
    summary_visible: bool = False
    summary_position: tuple[float, float] = (20.0, 20.0)

    def effective_font_size(self, image_height: int) -> int:
        return int(self.font_size) or max(10, round(image_height / 50))

    def effective_line_width(self, image_height: int) -> float:
        return float(self.line_width) or max(2.0, image_height / 500)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "DisplaySettings":
        data = dict(data or {})
        scale_bar = ScaleBarSettings.from_dict(data.pop("scale_bar", None))
        position = data.get("summary_position", (20.0, 20.0))
        if not isinstance(position, (list, tuple)) or len(position) != 2:
            position = (20.0, 20.0)
        try:
            data["summary_position"] = (float(position[0]), float(position[1]))
        except (TypeError, ValueError):
            data["summary_position"] = (20.0, 20.0)
        return cls(scale_bar=scale_bar, **_known(cls, data))


@dataclass
class Session:
    image_path: str | None = None
    image_hint: str = ""  # file name remembered from a saved session
    image_size: tuple[int, int] = (0, 0)
    calibration: Calibration | None = None
    measurements: list[Measurement] = field(default_factory=list)
    display: DisplaySettings = field(default_factory=DisplaySettings)
    next_id: int = 1

    def allocate_id(self) -> int:
        value = self.next_id
        self.next_id += 1
        return value

    def find(self, measurement_id: int) -> Measurement | None:
        for m in self.measurements:
            if m.id == measurement_id:
                return m
        return None

    def length_unit(self, m: Measurement) -> float | None:
        """Length in µm, or None when no calibration is active."""
        if self.calibration is None:
            return None
        return self.calibration.px_to_unit(m.length_px)

    def q_value(self, m: Measurement) -> float | None:
        """Return length / width for a complete pair, displayed on its length row."""
        if m.pair_id is None or m.pair_role != "length":
            return None
        width = next(
            (candidate for candidate in self.measurements
             if candidate.pair_id == m.pair_id and candidate.pair_role == "width"),
            None,
        )
        if width is None or width.length_px <= 0:
            return None
        return m.length_px / width.length_px
