from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName("SporeMeasure")
    app.setOrganizationName("sporemeasure")
    window = MainWindow()
    window.show()
    if len(argv) > 1:
        window.open_path(argv[1])
    return app.exec()
