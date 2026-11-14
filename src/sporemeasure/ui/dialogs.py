from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..models import UNIT, DisplaySettings
from ..models.session import SCALE_BAR_POSITIONS
from ..storage.calibration_store import CalibrationStore

SHORT_LINE_PX = 50.0


class ColorButton(QPushButton):
    colorChanged = Signal(str)

    def __init__(self, color: str, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedWidth(64)
        self.clicked.connect(self._pick)
        self._paint()

    def color(self) -> str:
        return self._color.name()

    def _paint(self) -> None:
        self.setStyleSheet(f"background-color: {self._color.name()}; border: 1px solid #666; height: 18px;")

    def _pick(self) -> None:
        picked = QColorDialog.getColor(self._color, self)
        if picked.isValid():
            self._color = picked
            self._paint()
            self.colorChanged.emit(picked.name())


class CalibrationDialog(QDialog):
    """Non-modal: stays open while the user draws/adjusts the reference line."""

    applied = Signal(str, float)  # name, known length in µm

    def __init__(self, default_name: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Calibrate")
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self._pixels = 0.0

        info = QLabel(
            "Draw a line along a known length on the image (e.g. between two ticks of a\n"
            "calibration slide). Zoom in and drag the end points to fine-tune it."
        )
        self.px_label = QLabel("Line length: –")
        self.warning = QLabel()
        self.warning.setStyleSheet("color: #d97706;")
        self.warning.setWordWrap(True)
        self.length_spin = QDoubleSpinBox()
        self.length_spin.setRange(0.001, 1_000_000)
        self.length_spin.setDecimals(3)
        self.length_spin.setValue(100.0)
        self.length_spin.setSuffix(f" {UNIT}")
        self.name_edit = QLineEdit(default_name)
        self.name_edit.setPlaceholderText("e.g. 400X")

        form = QFormLayout()
        form.addRow("Known length:", self.length_spin)
        form.addRow("Name:", self.name_edit)
        form.addRow(self.px_label)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = self.buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.apply_button.setText("Save calibration")
        self.apply_button.setEnabled(False)
        self.buttons.rejected.connect(self.reject)
        self.apply_button.clicked.connect(self._apply)

        layout = QVBoxLayout(self)
        layout.addWidget(info)
        layout.addLayout(form)
        layout.addWidget(self.warning)
        layout.addWidget(self.buttons)

    def set_pixels(self, px: float) -> None:
        self._pixels = max(px, 0.0)
        if px <= 0:
            self.px_label.setText("Line length: –")
            self.warning.setText("")
        else:
            self.px_label.setText(f"Line length: {px:.2f} px")
            self.warning.setText(
                "Short line: precision will be poor. Zoom in and draw a longer reference."
                if px < SHORT_LINE_PX
                else ""
            )
        self.apply_button.setEnabled(px > 0)

    def _apply(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            self.warning.setText("Please enter a name for this calibration.")
            return
        self.applied.emit(name, self.length_spin.value())


class CalibrationManagerDialog(QDialog):
    """List, rename, duplicate, edit notes of, and delete saved calibrations."""

    changed = Signal()

    def __init__(self, store: CalibrationStore, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manage calibrations")
        self.resize(480, 340)
        self.store = store
        self.list = QListWidget()
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.list.currentRowChanged.connect(self._show_details)

        buttons = QVBoxLayout()
        for text, slot in (
            ("Rename…", self._rename),
            ("Edit notes…", self._notes),
            ("Duplicate", self._duplicate),
            ("Delete", self._delete),
        ):
            b = QPushButton(text)
            b.clicked.connect(slot)
            buttons.addWidget(b)
        buttons.addStretch(1)

        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(buttons)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        close.accepted.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.addLayout(row, 1)
        layout.addWidget(self.details)
        layout.addWidget(close)
        close.button(QDialogButtonBox.StandardButton.Close).clicked.connect(self.accept)
        self._reload()

    def _reload(self, select_id: str | None = None) -> None:
        self.list.clear()
        for cal in self.store.all():
            item = QListWidgetItem(f"{cal.name}   ({cal.pixels_per_unit:.3f} px/{UNIT})")
            item.setData(Qt.ItemDataRole.UserRole, cal.id)
            self.list.addItem(item)
            if cal.id == select_id:
                self.list.setCurrentItem(item)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self._show_details()

    def _current(self):
        item = self.list.currentItem()
        return self.store.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _show_details(self, *_):
        cal = self._current()
        if cal is None:
            self.details.setText("No saved calibrations yet. Use Calibration → Calibrate… to make one.")
            return
        size = f"{cal.image_width} × {cal.image_height} px" if cal.image_width else "unknown"
        self.details.setText(
            f"Reference: {cal.reference_length:g} {UNIT} = {cal.reference_pixels:.2f} px\n"
            f"Calibration image size: {size}\n"
            f"Created: {cal.created}\n"
            f"Notes: {cal.notes or '–'}"
        )

    def _rename(self):
        cal = self._current()
        if cal is None:
            return
        name, ok = QInputDialog.getText(self, "Rename calibration", "Name:", text=cal.name)
        name = name.strip()
        if not ok or not name:
            return
        other = self.store.find_by_name(name)
        if other is not None and other.id != cal.id:
            QMessageBox.warning(self, "Name in use", f"A calibration named “{name}” already exists.")
            return
        self.store.update(cal.copy(name=name))
        self._reload(cal.id)
        self.changed.emit()

    def _notes(self):
        cal = self._current()
        if cal is None:
            return
        text, ok = QInputDialog.getMultiLineText(self, "Calibration notes", "Notes:", cal.notes)
        if ok:
            self.store.update(cal.copy(notes=text))
            self._reload(cal.id)
            self.changed.emit()

    def _duplicate(self):
        cal = self._current()
        if cal is None:
            return
        import uuid

        name = f"{cal.name} copy"
        n = 2
        while self.store.find_by_name(name):
            name, n = f"{cal.name} copy {n}", n + 1
        new = cal.copy(name=name, id=uuid.uuid4().hex)
        self.store.add(new)
        self._reload(new.id)
        self.changed.emit()

    def _delete(self):
        cal = self._current()
        if cal is None:
            return
        answer = QMessageBox.question(self, "Delete calibration", f"Delete calibration “{cal.name}”?")
        if answer == QMessageBox.StandardButton.Yes:
            self.store.remove(cal.id)
            self._reload()
            self.changed.emit()


class SettingsDialog(QDialog):
    """Less frequently used display options (the toolbar has the common ones)."""

    def __init__(self, display: DisplaySettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Display settings")
        self._display = display
        sb = display.scale_bar

        self.line_width = QDoubleSpinBox()
        self.line_width.setRange(0, 100)
        self.line_width.setDecimals(1)
        self.line_width.setSpecialValueText("Auto")
        self.line_width.setSuffix(" px")
        self.line_width.setValue(display.line_width)
        self.font_size = QSpinBox()
        self.font_size.setRange(0, 500)
        self.font_size.setSpecialValueText("Auto")
        self.font_size.setSuffix(" px")
        self.font_size.setValue(display.font_size)
        self.decimals = QSpinBox()
        self.decimals.setRange(0, 4)
        self.decimals.setValue(display.decimals)
        self.line_color = ColorButton(display.line_color)
        self.label_background_enabled = QCheckBox("Use custom label background")
        self.label_background_enabled.setChecked(display.label_background_color is not None)
        self.label_background_color = ColorButton(
            display.label_background_color or "#ffffff"
        )
        self.label_background_color.setEnabled(self.label_background_enabled.isChecked())
        self.label_background_enabled.toggled.connect(self.label_background_color.setEnabled)
        self.show_labels = QCheckBox("Show length labels")
        self.show_labels.setChecked(display.show_labels)

        lines = QGroupBox("Lines and labels (sizes are in image pixels)")
        form = QFormLayout(lines)
        form.addRow("Line color:", self.line_color)
        form.addRow(self.label_background_enabled, self.label_background_color)
        form.addRow("Line width:", self.line_width)
        form.addRow("Label font size:", self.font_size)
        form.addRow("Decimals:", self.decimals)
        form.addRow(self.show_labels)

        self.sb_visible = QCheckBox("Show scale bar (needs a calibration)")
        self.sb_visible.setChecked(sb.visible)
        self.sb_position = QComboBox()
        self.sb_position.addItems(SCALE_BAR_POSITIONS)
        self.sb_position.setCurrentText(sb.position)
        self.sb_color = ColorButton(sb.color)
        self.sb_thickness = QDoubleSpinBox()
        self.sb_thickness.setRange(0, 200)
        self.sb_thickness.setSpecialValueText("Auto")
        self.sb_thickness.setSuffix(" px")
        self.sb_thickness.setValue(sb.thickness)
        self.sb_length = QDoubleSpinBox()
        self.sb_length.setRange(0, 1_000_000)
        self.sb_length.setDecimals(3)
        self.sb_length.setSpecialValueText("Auto")
        self.sb_length.setSuffix(f" {UNIT}")
        self.sb_length.setValue(sb.fixed_length)
        self.sb_text = QCheckBox("Show length text")
        self.sb_text.setChecked(sb.show_text)

        bar = QGroupBox("Scale bar")
        form2 = QFormLayout(bar)
        form2.addRow(self.sb_visible)
        form2.addRow("Position:", self.sb_position)
        form2.addRow("Color:", self.sb_color)
        form2.addRow("Thickness:", self.sb_thickness)
        form2.addRow("Length:", self.sb_length)
        form2.addRow(self.sb_text)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(lines)
        layout.addWidget(bar)
        layout.addWidget(buttons)

    def result_display(self) -> DisplaySettings:
        sb = replace(
            self._display.scale_bar,
            visible=self.sb_visible.isChecked(),
            position=self.sb_position.currentText(),
            color=self.sb_color.color(),
            thickness=self.sb_thickness.value(),
            fixed_length=self.sb_length.value(),
            show_text=self.sb_text.isChecked(),
        )
        return replace(
            self._display,
            line_color=self.line_color.color(),
            label_background_color=(
                self.label_background_color.color()
                if self.label_background_enabled.isChecked()
                else None
            ),
            line_width=self.line_width.value(),
            font_size=self.font_size.value(),
            decimals=self.decimals.value(),
            show_labels=self.show_labels.isChecked(),
            scale_bar=sb,
        )
