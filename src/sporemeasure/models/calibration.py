from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime, timezone

UNIT = "µm"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Calibration:
    """Maps image pixels to micrometres for one optical setup."""

    name: str
    pixels_per_unit: float
    reference_length: float = 0.0  # known length in µm that was drawn
    reference_pixels: float = 0.0  # length of the drawn line in pixels
    image_width: int = 0  # size of the image the calibration was made on
    image_height: int = 0
    notes: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.pixels_per_unit or self.pixels_per_unit <= 0:
            raise ValueError("pixels_per_unit must be positive")

    @classmethod
    def from_reference(
        cls,
        name: str,
        reference_length: float,
        reference_pixels: float,
        image_width: int,
        image_height: int,
        notes: str = "",
    ) -> "Calibration":
        if reference_length <= 0 or reference_pixels <= 0:
            raise ValueError("reference length and pixel length must be positive")
        return cls(
            name=name,
            pixels_per_unit=reference_pixels / reference_length,
            reference_length=reference_length,
            reference_pixels=reference_pixels,
            image_width=image_width,
            image_height=image_height,
            notes=notes,
        )

    def px_to_unit(self, px: float) -> float:
        return px / self.pixels_per_unit

    def unit_to_px(self, value: float) -> float:
        return value * self.pixels_per_unit

    def matches_image(self, width: int, height: int) -> bool:
        """False if the calibration was made on an image of a different size."""
        if not self.image_width or not self.image_height:
            return True
        return (width, height) == (self.image_width, self.image_height)

    def copy(self, **changes) -> "Calibration":
        return replace(self, **changes)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Calibration":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})
