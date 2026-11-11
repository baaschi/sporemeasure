from __future__ import annotations

import statistics

from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import UNIT, Measurement, Session
from .document import Document

COL_ID, COL_PAIR, COL_UNIT, COL_PX, COL_Q, COL_NOTE = range(6)


class MeasurementsPanel(QWidget):
    """Table of all measurements with summary statistics."""

    selectionChangedIds = Signal(list)

    def __init__(self, doc: Document, parent=None) -> None:
        super().__init__(parent)
        self.doc = doc
        self._syncing = False
        self._editing = False

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["#", "Pair / role", f"Length ({UNIT})", "Length (px)", "Q", "Note"]
        )
        self.table.horizontalHeaderItem(COL_PAIR).setToolTip(
            "Pair two selected measurements as Length and Width from the table context menu."
        )
        self.table.horizontalHeaderItem(COL_Q).setToolTip("Q = Length / Width; shown on the Length row.")
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        header = self.table.horizontalHeader()
        for col in (COL_ID, COL_PAIR, COL_UNIT, COL_PX, COL_Q):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NOTE, QHeaderView.ResizeMode.Stretch)
        self.setMinimumWidth(340)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.table.itemChanged.connect(self._on_item_changed)

        self.stats = QLabel()
        self.stats.setWordWrap(True)
        self.stats.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.stats)

        for signal in (
            doc.measurementAdded,
            doc.measurementRemoved,
            doc.measurementsReset,
            doc.calibrationChanged,
            doc.displayChanged,
        ):
            signal.connect(lambda *_: self.rebuild())
        doc.measurementChanged.connect(self._on_measurement_changed)
        self.rebuild()

    # ---- content ----
    def selected_ids(self) -> list[int]:
        rows = {i.row() for i in self.table.selectedItems()}
        return sorted(self.table.item(r, COL_ID).data(Qt.ItemDataRole.UserRole) for r in rows)

    def rebuild(self) -> None:
        keep = set(self.selected_ids())
        s = self.doc.session
        decimals = s.display.decimals
        self._syncing = True
        self.table.setRowCount(len(s.measurements))
        values: list[float] = []
        for row, m in enumerate(s.measurements):
            length_unit = s.length_unit(m)
            values.append(length_unit if length_unit is not None else m.length_px)
            q_value = s.q_value(m)
            cells = [
                (COL_ID, str(m.id)),
                (COL_PAIR, "" if m.pair_id is None else f"#{m.pair_id} {m.pair_role.title()}"),
                (COL_UNIT, "–" if length_unit is None else f"{length_unit:.{decimals}f}"),
                (COL_PX, f"{m.length_px:.1f}"),
                (COL_Q, "" if q_value is None else f"{q_value:.2f}"),
                (COL_NOTE, m.note),
            ]
            for col, text in cells:
                item = QTableWidgetItem(text)
                if col != COL_NOTE:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col in (COL_ID, COL_UNIT, COL_PX, COL_Q):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == COL_ID:
                    item.setData(Qt.ItemDataRole.UserRole, m.id)
                    if m.color:
                        item.setForeground(QColor(m.color))
                self.table.setItem(row, col, item)
            if m.id in keep:
                self.table.selectRow(row)
        self._syncing = False
        grouped = self._grouped_stats_text(s.measurements, s, decimals)
        self.stats.setText(
            grouped if grouped is not None else self._stats_text(values, s.calibration is not None, decimals)
        )

    @classmethod
    def _grouped_stats_text(
        cls, measurements: list[Measurement], session: Session, decimals: int
    ) -> str | None:
        pairs: dict[int, dict[str | None, Measurement]] = {}
        for measurement in measurements:
            if measurement.pair_id is None:
                continue
            pair = pairs.setdefault(measurement.pair_id, {})
            pair[measurement.pair_role] = measurement
        if not pairs:
            return None

        complete_pairs: list[tuple[Measurement, Measurement]] = []
        for pair in pairs.values():
            length, width = pair.get("length"), pair.get("width")
            if length is not None and width is not None:
                complete_pairs.append((length, width))
        if not complete_pairs:
            return "No complete length/width pairs."

        calibration = session.calibration
        if calibration is None:
            dimensions = [(length.length_px, width.length_px) for length, width in complete_pairs]
            unit = "px"
        else:
            dimensions = [
                (calibration.px_to_unit(length.length_px), calibration.px_to_unit(width.length_px))
                for length, width in complete_pairs
            ]
            unit = UNIT
        lengths, widths = zip(*dimensions)

        def fmt(value: float) -> str:
            return cls._format_stat(value, decimals)

        notation = (
            f"Basic Notation: {fmt(min(lengths))}–{fmt(max(lengths))} × "
            f"{fmt(min(widths))}–{fmt(max(widths))} {unit}"
        )
        example = (
            f"Average size: {fmt(statistics.fmean(lengths))} × "
            f"{fmt(statistics.fmean(widths))} {unit}"
        )
        q_values = [session.q_value(length) for length, _ in complete_pairs]
        q_values = [value for value in q_values if value is not None]
        average_q = (
            f"Average Q: {statistics.fmean(q_values):.2f}" if q_values else "Average Q: unavailable"
        )
        count = f"n = {len(dimensions)} pair" + ("" if len(dimensions) == 1 else "s")
        text = f"{count} · {notation}\n{example}\n{average_q}"
        return text if session.calibration is not None else text + "\n(no calibration: dimensions in pixels)"

    @staticmethod
    def _format_stat(value: float, decimals: int) -> str:
        return f"{value:.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:.0f}"

    @staticmethod
    def _stats_text(values: list[float], calibrated: bool, decimals: int) -> str:
        if not values:
            return "No measurements yet."
        unit = UNIT if calibrated else "px"
        d = decimals if calibrated else 1
        parts = [f"n = {len(values)}", f"mean {statistics.fmean(values):.{d}f} {unit}"]
        if len(values) > 1:
            parts.append(f"SD {statistics.stdev(values):.{d}f}")
        parts += [f"min {min(values):.{d}f}", f"max {max(values):.{d}f}"]
        text = " · ".join(parts)
        return text if calibrated else text + "  (no calibration: values in pixels)"

    # ---- selection sync ----
    def select_ids(self, ids) -> None:
        wanted = set(ids)
        self._syncing = True
        selection = self.table.selectionModel()
        selection.clearSelection()
        for row in range(self.table.rowCount()):
            if self.table.item(row, COL_ID).data(Qt.ItemDataRole.UserRole) in wanted:
                selection.select(
                    self.table.model().index(row, COL_ID),
                    QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
                )
        self._syncing = False

    def _on_selection(self) -> None:
        if not self._syncing:
            self.selectionChangedIds.emit(self.selected_ids())

    # ---- editing ----
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._syncing or item.column() != COL_NOTE:
            return
        mid = self.table.item(item.row(), COL_ID).data(Qt.ItemDataRole.UserRole)
        self._editing = True
        try:
            self.doc.set_note(mid, item.text())
        finally:
            self._editing = False

    def _on_measurement_changed(self, mid: int) -> None:
        if not self._editing:
            self.rebuild()

    def _context_menu(self, pos) -> None:
        ids = self.selected_ids()
        if not ids:
            return
        first = self.doc.session.find(ids[0])
        menu = QMenu(self)
        pair = None
        unpair = None
        if len(ids) == 2:
            pair = menu.addAction("Pair selected as length + width…")
            menu.addSeparator()
        if any((m := self.doc.session.find(mid)) is not None and m.pair_id is not None for mid in ids):
            unpair = menu.addAction("Unpair selected measurements")
            menu.addSeparator()
        toggle = menu.addAction("Hide label" if first and first.label_visible else "Show label")
        color = menu.addAction("Set color…")
        reset = menu.addAction("Use default color")
        menu.addSeparator()
        delete = menu.addAction("Delete")
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is toggle:
            self.doc.set_label_visible(ids, not (first and first.label_visible))
        elif chosen is color:
            picked = QColorDialog.getColor(QColor(first.color or self.doc.session.display.line_color), self)
            if picked.isValid():
                self.doc.set_line_color(ids, picked.name())
        elif chosen is reset:
            self.doc.set_line_color(ids, None)
        elif chosen is delete:
            self.doc.remove_lines(ids)
        elif chosen is pair:
            self._pair_selected(ids)
        elif chosen is unpair:
            self.doc.unpair_measurements(ids)

    def _pair_selected(self, ids: list[int] | None = None) -> None:
        ids = self.selected_ids() if ids is None else ids
        if len(ids) != 2:
            return
        choices = []
        for mid in ids:
            measurement = self.doc.session.find(mid)
            if measurement is not None:
                choices.append(f"#{mid} ({self.doc.format_length(measurement.length_px)})")
        if len(choices) != 2:
            return
        choice, accepted = QInputDialog.getItem(
            self, "Pair measurements", "Which measurement is the length?", choices, 0, False
        )
        if accepted:
            length_id = ids[choices.index(choice)]
            width_id = ids[1] if ids[0] == length_id else ids[0]
            self.doc.pair_measurements(length_id, width_id)
