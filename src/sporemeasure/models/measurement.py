from __future__ import annotations

import math
from dataclasses import dataclass
from typing import ClassVar

Point = tuple[float, float]


@dataclass
class Measurement:
    """A straight line in image pixel coordinates.

    The real-world length is never stored; it is always derived from the
    active calibration so that changing the calibration updates everything.
    """

    id: int
    p1: Point
    p2: Point
    color: str | None = None  # None = use the default line color
    label_visible: bool = True
    label_background_color: str | None = None
    label_position: Point | None = None
    note: str = ""
    pair_id: int | None = None
    pair_role: str | None = None

    _DEFAULT_LABEL_POSITION: ClassVar[Point] = (20.0, 20.0)

    @property
    def length_px(self) -> float:
        return math.hypot(self.p2[0] - self.p1[0], self.p2[1] - self.p1[1])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "p1": list(self.p1),
            "p2": list(self.p2),
            "color": self.color,
            "label_visible": self.label_visible,
            "label_background_color": self.label_background_color,
            "label_position": list(self.label_position) if self.label_position is not None else None,
            "note": self.note,
            "pair_id": self.pair_id,
            "pair_role": self.pair_role,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Measurement":
        pair_id = data.get("pair_id")
        pair_role = data.get("pair_role")
        if pair_id is None or pair_role not in ("length", "width"):
            pair_id, pair_role = None, None
        label_position = data.get("label_position")
        if not isinstance(label_position, (list, tuple)) or len(label_position) != 2:
            label_position = None
        else:
            try:
                label_position = (float(label_position[0]), float(label_position[1]))
            except (TypeError, ValueError):
                label_position = None
        return cls(
            id=int(data["id"]),
            p1=(float(data["p1"][0]), float(data["p1"][1])),
            p2=(float(data["p2"][0]), float(data["p2"][1])),
            color=data.get("color"),
            label_visible=bool(data.get("label_visible", True)),
            label_background_color=data.get("label_background_color"),
            label_position=label_position,
            note=str(data.get("note", "")),
            pair_id=int(pair_id) if pair_id is not None else None,
            pair_role=pair_role,
        )
