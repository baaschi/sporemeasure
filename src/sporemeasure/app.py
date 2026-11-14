from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    smoke_test = len(argv) > 1 and argv[1] == "--smoke-test"
    app = QApplication([argv[0]] if smoke_test else argv)
    app.setApplicationName("SporeMeasure")
    app.setOrganizationName("sporemeasure")
    window = MainWindow()
    if smoke_test and len(argv) > 2:
        window.open_path(argv[2])
    window.show()
    if smoke_test:
        app.processEvents()
        window.close()
        app.processEvents()
        return 0
    if len(argv) > 1:
        window.open_path(argv[1])
    return app.exec()
