from __future__ import annotations

import json
import os
from pathlib import Path

from ..models import Calibration, DisplaySettings, Measurement, Session
from .jsonio import write_json_atomic

SESSION_VERSION = 1
SESSION_SUFFIX = ".sporemeasure.json"


def save_session(session: Session, path: str | Path) -> None:
    path = Path(path).resolve()
    rel = None
    if session.image_path:
        try:
            rel = os.path.relpath(session.image_path, path.parent)
        except ValueError:
            rel = None
    data = {
        "version": SESSION_VERSION,
        "image": {
            "path": rel,
            "absolute_path": session.image_path,
            "width": session.image_size[0],
            "height": session.image_size[1],
        },
        "calibration": session.calibration.to_dict() if session.calibration else None,
        "next_id": session.next_id,
        "measurements": [m.to_dict() for m in session.measurements],
        "display": session.display.to_dict(),
    }
    write_json_atomic(path, data)


def load_session(path: str | Path) -> Session:
    """Load a session file. `image_path` is None if the image can't be found
    (the caller can then ask the user to locate it; `image_hint` has its name)."""
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a SporeMeasure session file")
    if int(data.get("version", 1)) > SESSION_VERSION:
        raise ValueError("session file was written by a newer version of SporeMeasure")

    image = data.get("image") or {}
    candidates = []
    if image.get("path"):
        candidates.append((path.parent / image["path"]).resolve())
    if image.get("absolute_path"):
        candidates.append(Path(image["absolute_path"]))
    found = next((str(c) for c in candidates if c.is_file()), None)
    hint = Path(image.get("absolute_path") or image.get("path") or "").name

    measurements = [Measurement.from_dict(m) for m in data.get("measurements", [])]
    calibration = data.get("calibration")
    next_id = max(
        int(data.get("next_id", 1)), max((m.id for m in measurements), default=0) + 1
    )
    return Session(
        image_path=found,
        image_hint=hint,
        image_size=(int(image.get("width", 0)), int(image.get("height", 0))),
        calibration=Calibration.from_dict(calibration) if calibration else None,
        measurements=measurements,
        display=DisplaySettings.from_dict(data.get("display")),
        next_id=next_id,
    )
