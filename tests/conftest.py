import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen


@pytest.fixture
def ruler_image(tmp_path):
    """800x600 JPEG with a black 'ruler' line from x=100 to x=500 (400 px) at y=300."""
    image = QImage(800, 600, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(QPen(QColor("black"), 3))
    painter.drawLine(100, 300, 500, 300)
    painter.end()
    path = tmp_path / "ruler.jpg"
    assert image.save(str(path), "JPG", 95)
    return path


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    """Modal message boxes would hang a headless test run (e.g. the
    'unsaved changes' prompt when a test window is closed at teardown)."""
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: QMessageBox.StandardButton.Ok)
