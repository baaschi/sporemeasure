from __future__ import annotations

import csv
from pathlib import Path

from ..models import Session

HEADER = [
    "image",
    "id",
    "x1_px",
    "y1_px",
    "x2_px",
    "y2_px",
    "length_px",
    "length_um",
    "pair_id",
    "pair_role",
    "q",
    "calibration",
    "note",
]


def export_csv(path: str | Path, session: Session) -> None:
    image = Path(session.image_path).name if session.image_path else ""
    cal = session.calibration
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        for m in session.measurements:
            length_um = session.length_unit(m)
            writer.writerow(
                [
                    image,
                    m.id,
                    f"{m.p1[0]:.2f}",
                    f"{m.p1[1]:.2f}",
                    f"{m.p2[0]:.2f}",
                    f"{m.p2[1]:.2f}",
                    f"{m.length_px:.3f}",
                    "" if length_um is None else f"{length_um:.4f}",
                    "" if m.pair_id is None else m.pair_id,
                    m.pair_role or "",
                    "" if (q := session.q_value(m)) is None else f"{q:.4f}",
                    cal.name if cal else "",
                    m.note,
                ]
            )
