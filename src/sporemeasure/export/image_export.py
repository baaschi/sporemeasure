from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImage, QImageWriter


def save_image(image: QImage, path: str | Path) -> str | None:
    """Save an image (format from the extension). Returns an error string or None."""
    writer = QImageWriter(str(path))
    if str(path).lower().endswith((".jpg", ".jpeg")):
        writer.setQuality(95)
    if not writer.write(image):
        return writer.errorString()
    return None
