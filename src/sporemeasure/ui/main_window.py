from __future__ import annotations

import json
import sys
from dataclasses import replace
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QGuiApplication, QIcon, QImageReader, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSpinBox,
    QToolBar,
)

from .. import __version__
from ..export.csv_export import export_csv
from ..export.image_export import save_image
from ..models import UNIT, Calibration
from ..storage.calibration_store import CalibrationStore
from ..storage.paths import config_dir
from ..storage.session_io import SESSION_SUFFIX, load_session, save_session
from ..storage.settings_store import SettingsStore
from .canvas import Canvas, Mode
from .dialogs import CalibrationDialog, CalibrationManagerDialog, SettingsDialog
from .document import Document
from .measurements_panel import MeasurementsPanel

IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.tif *.tiff *.bmp);;All files (*)"
SESSION_FILTER = "SporeMeasure sessions (*.sporemeasure.json);;JSON files (*.json)"


def _file_dialog_options() -> QFileDialog.Option:
    if sys.platform.startswith("linux"):
        return QFileDialog.Option.DontUseNativeDialog
    return QFileDialog.Option(0)


class MainWindow(QMainWindow):
    def __init__(self, settings: SettingsStore | None = None, cal_store: CalibrationStore | None = None) -> None:
        super().__init__()
        self.settings = settings or SettingsStore()
        self.cal_store = cal_store or CalibrationStore()
        self.doc = Document(self.settings.display())
        self.canvas = Canvas(self.doc)
        self.panel = MeasurementsPanel(self.doc)
        self._session_file: Path | None = None
        self._calib_dialog: CalibrationDialog | None = None
        self._syncing_toolbar = False
        self._canvas_context_menu: QMenu | None = None

        self.setCentralWidget(self.canvas)
        dock = QDockWidget("Measurements", self)
        dock.setObjectName("measurementsDock")
        dock.setWidget(self.panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.resizeDocks([dock], [400], Qt.Orientation.Horizontal)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()

        self.canvas.selectionChangedIds.connect(self.panel.select_ids)
        self.panel.selectionChangedIds.connect(self.canvas.select_ids)
        self.canvas.cursorMoved.connect(self._on_cursor)
        self.canvas.drawingLength.connect(self._on_drawing_length)
        self.canvas.zoomChanged.connect(lambda s: self.zoom_label.setText(f"{s * 100:.0f}%"))
        self.canvas.calibrationLineChanged.connect(self._on_calibration_line)
        self.canvas.contextMenuRequested.connect(self._show_canvas_context_menu)
        self.doc.imageChanged.connect(self._on_image_changed)
        self.doc.calibrationChanged.connect(self._on_calibration_changed)
        self.doc.displayChanged.connect(self._sync_toolbar_from_display)
        self.doc.modifiedChanged.connect(lambda _: self._update_title())

        last = self.cal_store.get(self.settings.last_calibration_id)
        if last is not None:
            self.doc.set_calibration(last.copy())
        self._refresh_calibration_combo()
        self._sync_toolbar_from_display()
        self._on_calibration_changed()
        self._update_actions()
        self._update_title()
        self.resize(1280, 820)

    # ------------------------------------------------------------------ UI
    def _act(self, text, slot, shortcut=None, checkable=False, tip=None) -> QAction:
        action = QAction(text, self)
        sequence = None
        if shortcut is not None:
            sequence = shortcut if isinstance(shortcut, QKeySequence) else QKeySequence(shortcut)
            action.setShortcut(sequence)
        action.setCheckable(checkable)
        hint = tip or text
        if sequence is not None:
            shortcut_text = sequence.toString(QKeySequence.SequenceFormat.NativeText)
            hint = f"{hint} (Shortcut: {shortcut_text})"
        if tip or sequence is not None:
            action.setToolTip(hint)
            action.setStatusTip(hint)
        action.triggered.connect(slot)
        return action

    def _build_actions(self) -> None:
        S = QKeySequence.StandardKey
        self.a_open = self._act("Open image…", self._open_image_dialog, S.Open)
        self.a_open_session = self._act("Open session…", self._open_session_dialog, "Ctrl+Shift+O")
        self.a_save = self._act("Save session", self.save_session, S.Save)
        self.a_save_as = self._act("Save session as…", self.save_session_as, S.SaveAs)
        self.a_csv = self._act("Export measurements (CSV)…", self.export_csv_dialog, "Ctrl+E")
        self.a_png = self._act("Export annotated image…", self.export_image_dialog, "Ctrl+Shift+E")
        self.a_copy = self._act("Copy annotated image", self.copy_image, "Ctrl+Shift+C")
        self.a_quit = self._act("Quit", self.close, S.Quit)

        self.a_undo = self.doc.undo_stack.createUndoAction(self, "&Undo")
        self.a_undo.setShortcut(S.Undo)
        self.a_redo = self.doc.undo_stack.createRedoAction(self, "&Redo")
        self.a_redo.setShortcut(S.Redo)
        for action in (self.a_undo, self.a_redo):
            hint = (
                f"{action.text().replace('&', '')} (Shortcut: "
                f"{action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})"
            )
            action.setToolTip(hint)
            action.setStatusTip(hint)
        self.a_delete = self._act("Delete selected lines", self.delete_selected, S.Delete)

        self.a_zoom_in = self._act("Zoom in", self.canvas.zoom_in, S.ZoomIn)
        self.a_zoom_out = self._act("Zoom out", self.canvas.zoom_out, S.ZoomOut)
        self.a_fit = self._act("Fit to window", self.canvas.fit, "Ctrl+0")
        self.a_actual = self._act("Actual size (100%)", self.canvas.actual_size, "Ctrl+1")
        self.a_labels = self._act("Show length labels", self._toggle_labels, "L", checkable=True)
        self.a_scalebar = self._act("Show scale bar", self._toggle_scalebar, "B", checkable=True)
        self.a_summary = self._act("Show measurement summary", self._toggle_summary, checkable=True)
        self.a_settings = self._act("Display settings…", self.show_settings)

        self.a_manage = self._act("Manage calibrations…", self.manage_calibrations)
        self.a_about = self._act("About SporeMeasure", self._about)

        group = QActionGroup(self)
        group.setExclusive(True)
        self.tool_actions: dict[Mode, QAction] = {}
        for mode, text, key, tip in (
            (Mode.SELECT, "Select / pan", "S", "Select lines, drag a line to move it, drag end points to resize, drag the background to pan"),
            (Mode.MEASURE, "Measure", "M", "Drag on the image to draw a measurement line"),
            (Mode.CALIBRATE, "Calibrate", "C", "Draw a line along a known length to set the scale"),
        ):
            action = self._act(text, lambda _=False, m=mode: self._set_tool(m), key, checkable=True, tip=tip)
            group.addAction(action)
            self.tool_actions[mode] = action
        self.tool_actions[Mode.SELECT].setChecked(True)

    def _build_menus(self) -> None:
        bar = self.menuBar()
        m = bar.addMenu("&File")
        for a in (self.a_open, self.a_open_session, None, self.a_save, self.a_save_as, None,
                  self.a_csv, self.a_png, self.a_copy, None, self.a_quit):
            m.addSeparator() if a is None else m.addAction(a)
        m = bar.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_delete):
            m.addSeparator() if a is None else m.addAction(a)
        m = bar.addMenu("&View")
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_fit, self.a_actual, None,
                  self.a_labels, self.a_scalebar, self.a_summary, None, self.a_settings):
            m.addSeparator() if a is None else m.addAction(a)
        m = bar.addMenu("&Tools")
        for a in self.tool_actions.values():
            m.addAction(a)
        m = bar.addMenu("&Calibration")
        m.addAction(self.tool_actions[Mode.CALIBRATE])
        m.addAction(self.a_manage)
        bar.addMenu("&Help").addAction(self.a_about)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main", self)
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(tb)
        tb.addAction(self.a_open)
        tb.addSeparator()
        for action in self.tool_actions.values():
            tb.addAction(action)
        tb.addSeparator()
        tb.addWidget(QLabel(" Calibration: "))
        self.cal_combo = QComboBox()
        self.cal_combo.setMinimumWidth(170)
        self.cal_combo.setToolTip("Active calibration (for example one per objective lens)")
        self.cal_combo.activated.connect(self._on_calibration_chosen)
        tb.addWidget(self.cal_combo)
        tb.addSeparator()
        self.a_color = self._act(
            "Line color", self._choose_color,
            tip="Line color: applies to the selected lines, or to all lines if none are selected",
        )
        tb.addAction(self.a_color)
        tb.addWidget(QLabel(" Label font: "))
        self.font_spin = QSpinBox()
        self.font_spin.setRange(0, 500)
        self.font_spin.setSpecialValueText("Auto")
        self.font_spin.setSuffix(" px")
        self.font_spin.setToolTip("Label font size in image pixels (Auto = scaled to the image)")
        self.font_spin.valueChanged.connect(self._on_font_changed)
        tb.addWidget(self.font_spin)
        tb.addSeparator()
        tb.addAction(self.a_labels)
        tb.addAction(self.a_scalebar)

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        self.cursor_label = QLabel()
        self.cal_label = QLabel()
        self.zoom_label = QLabel("100%")
        for w in (self.cursor_label, self.cal_label, self.zoom_label):
            w.setContentsMargins(8, 0, 8, 0)
            sb.addPermanentWidget(w)

    # ------------------------------------------------------------ updates
    def _update_title(self) -> None:
        name = Path(self.doc.session.image_path).name if self.doc.session.image_path else "SporeMeasure"
        self.setWindowTitle(f"{name}[*] — SporeMeasure")
        self.setWindowModified(self.doc.is_modified())

    def _update_actions(self) -> None:
        has = self.doc.has_image
        for a in (self.a_save, self.a_save_as, self.a_csv, self.a_png, self.a_copy,
                  self.a_summary, self.a_zoom_in, self.a_zoom_out, self.a_fit, self.a_actual,
                  self.tool_actions[Mode.MEASURE], self.tool_actions[Mode.CALIBRATE]):
            a.setEnabled(has)

    def _on_image_changed(self) -> None:
        self._update_actions()
        self._update_title()
        self._update_calibration_label()

    def _on_calibration_changed(self) -> None:
        self._update_calibration_label()
        self._refresh_calibration_combo()

    def _update_calibration_label(self) -> None:
        cal = self.doc.session.calibration
        if cal is None:
            self.cal_label.setText("No calibration")
            self.cal_label.setStyleSheet("")
            self.cal_label.setToolTip("Lengths are shown in pixels. Use Calibrate to set the scale.")
            return
        text = f"{cal.name}: {cal.pixels_per_unit:.3f} px/{UNIT}"
        if not self.doc.calibration_matches_image():
            text += "   ⚠ image size differs"
            self.cal_label.setStyleSheet("color: #d97706;")
            self.cal_label.setToolTip(
                f"This calibration was made on a {cal.image_width}×{cal.image_height} px image, "
                f"but this image is {self.doc.image.width()}×{self.doc.image.height()} px. "
                "Measurements may be wrong."
            )
        else:
            self.cal_label.setStyleSheet("")
            self.cal_label.setToolTip("")
        self.cal_label.setText(text)

    def _on_cursor(self, pos) -> None:
        if pos is None:
            self.cursor_label.setText("")
            return
        text = f"x {pos.x():.0f}  y {pos.y():.0f} px"
        cal = self.doc.session.calibration
        if cal is not None:
            text += f"  ({cal.px_to_unit(pos.x()):.1f}, {cal.px_to_unit(pos.y()):.1f} {UNIT})"
        self.cursor_label.setText(text)

    def _on_drawing_length(self, px: float) -> None:
        if px < 0:
            self.statusBar().clearMessage()
        else:
            self.statusBar().showMessage(f"Length: {self.doc.format_length(px)}")

    # ---------------------------------------------------- toolbar controls
    def _sync_toolbar_from_display(self) -> None:
        d = self.doc.session.display
        self._syncing_toolbar = True
        pix = QPixmap(16, 16)
        pix.fill(QColor(d.line_color))
        self.a_color.setIcon(QIcon(pix))
        self.font_spin.setValue(d.font_size)
        self.a_labels.setChecked(d.show_labels)
        self.a_scalebar.setChecked(d.scale_bar.visible)
        self.a_summary.setChecked(d.summary_visible)
        self._syncing_toolbar = False

    def _choose_color(self) -> None:
        ids = self.canvas.selected_ids()
        current = self.doc.session.display.line_color
        if ids:
            m = self.doc.session.find(ids[0])
            current = (m.color if m and m.color else current)
        picked = QColorDialog.getColor(QColor(current), self, "Line color")
        if not picked.isValid():
            return
        if ids:
            self.doc.set_line_color(ids, picked.name())
        else:
            self.doc.set_default_line_color(picked.name())

    def _on_font_changed(self, value: int) -> None:
        if not self._syncing_toolbar:
            self.doc.update_display(font_size=value)

    def _toggle_labels(self, checked: bool) -> None:
        self.doc.update_display(show_labels=checked)

    def _toggle_scalebar(self, checked: bool) -> None:
        d = self.doc.session.display
        self.doc.set_display(replace(d, scale_bar=replace(d.scale_bar, visible=checked)))

    def _toggle_summary(self, checked: bool) -> None:
        if not self._syncing_toolbar:
            self.doc.update_display(summary_visible=checked)

    def _show_canvas_context_menu(self, global_pos) -> None:
        menu = QMenu(self.canvas)
        menu.addAction(self.a_summary)
        self._canvas_context_menu = menu
        menu.aboutToHide.connect(lambda: setattr(self, "_canvas_context_menu", None))
        menu.popup(global_pos)

    def show_settings(self) -> None:
        dlg = SettingsDialog(self.doc.session.display, self)
        if dlg.exec():
            self.doc.set_display(dlg.result_display())

    # -------------------------------------------------------------- tools
    def _set_tool(self, mode: Mode) -> None:
        if mode != Mode.CALIBRATE:
            self._close_calibration_dialog()
        self.canvas.set_mode(mode)
        self.tool_actions[mode].setChecked(True)
        if mode == Mode.CALIBRATE and self._calib_dialog is None:
            self._open_calibration_dialog()
        elif mode == Mode.MEASURE:
            self.statusBar().showMessage("Measure: drag to draw a line. Press S to select and edit lines.", 6000)

    def delete_selected(self) -> None:
        ids = self.canvas.selected_ids() or self.panel.selected_ids()
        if ids:
            self.doc.remove_lines(ids)

    # -------------------------------------------------------- calibration
    def _open_calibration_dialog(self) -> None:
        dlg = CalibrationDialog(f"Calibration {len(self.cal_store.all()) + 1}", self)
        dlg.applied.connect(self._apply_calibration)
        dlg.finished.connect(lambda _=0, d=dlg: self._calibration_dialog_finished(d))
        self._calib_dialog = dlg
        dlg.show()
        self.statusBar().showMessage("Calibrate: drag a line along a known length on the image.", 8000)

    def _close_calibration_dialog(self) -> None:
        dlg, self._calib_dialog = self._calib_dialog, None
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()
        self.canvas.clear_calibration_line()

    def _calibration_dialog_finished(self, dlg) -> None:
        if self._calib_dialog is dlg:
            self._set_tool(Mode.SELECT)

    def _on_calibration_line(self, px: float) -> None:
        if self._calib_dialog is not None:
            self._calib_dialog.set_pixels(px)

    def _apply_calibration(self, name: str, length: float) -> None:
        px = self.canvas.calibration_line_length()
        if px <= 0 or not self.doc.has_image:
            return
        existing = self.cal_store.find_by_name(name)
        if existing is not None:
            answer = QMessageBox.question(
                self, "Replace calibration?", f"A calibration named “{name}” already exists. Replace it?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        cal = Calibration.from_reference(name, length, px, self.doc.image.width(), self.doc.image.height())
        if existing is not None:
            cal = cal.copy(id=existing.id, notes=existing.notes)
            self.cal_store.update(cal)
        else:
            self.cal_store.add(cal)
        self.doc.set_calibration(cal)
        self._set_tool(Mode.SELECT)
        self.statusBar().showMessage(f"Saved calibration “{name}”: {cal.pixels_per_unit:.3f} px/{UNIT}", 8000)

    def _refresh_calibration_combo(self) -> None:
        active = self.doc.session.calibration
        self.cal_combo.blockSignals(True)
        self.cal_combo.clear()
        self.cal_combo.addItem("(no calibration)", None)
        for cal in self.cal_store.all():
            self.cal_combo.addItem(cal.name, cal.id)
        if active is not None:
            index = self.cal_combo.findData(active.id)
            if index < 0:
                self.cal_combo.addItem(f"{active.name} (not saved)", active.id)
                index = self.cal_combo.count() - 1
            self.cal_combo.setCurrentIndex(index)
        self.cal_combo.blockSignals(False)

    def _on_calibration_chosen(self, index: int) -> None:
        cid = self.cal_combo.itemData(index)
        if cid is None:
            self.doc.set_calibration(None)
            return
        cal = self.cal_store.get(cid)
        if cal is None:  # the "(not saved)" entry: already active
            return
        self.doc.set_calibration(cal.copy())
        if not self.doc.calibration_matches_image():
            QMessageBox.warning(
                self,
                "Image size differs",
                f"“{cal.name}” was made on a {cal.image_width}×{cal.image_height} px image, but the "
                f"current image is {self.doc.image.width()}×{self.doc.image.height()} px.\n\n"
                "If the camera resolution or crop changed, measurements will be wrong.",
            )

    def manage_calibrations(self) -> None:
        dlg = CalibrationManagerDialog(self.cal_store, self)
        dlg.changed.connect(self._calibrations_edited)
        dlg.exec()
        self._refresh_calibration_combo()

    def _calibrations_edited(self) -> None:
        active = self.doc.session.calibration
        if active is not None:
            stored = self.cal_store.get(active.id)
            if stored is not None:
                self.doc.set_calibration(stored.copy())
        self._refresh_calibration_combo()

    # -------------------------------------------------------- file: open
    def open_path(self, path: str) -> bool:
        if path.lower().endswith(".json"):
            return self.open_session(path)
        return self.open_image(path)

    def _read_image(self, path: str):
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)  # honour JPEG EXIF orientation
        image = reader.read()
        if image.isNull():
            QMessageBox.critical(self, "Cannot open image", f"{path}\n\n{reader.errorString()}")
        return image

    def _open_image_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open image", self.settings.last_dir, IMAGE_FILTER, options=_file_dialog_options()
        )
        if path:
            self.open_image(path)

    def open_image(self, path: str) -> bool:
        if not self._maybe_save():
            return False
        image = self._read_image(path)
        if image.isNull():
            return False
        self._set_tool(Mode.SELECT)
        resolved = str(Path(path).resolve())
        self.doc.set_image(image, resolved)
        self._session_file = None
        self.settings.last_dir = str(Path(resolved).parent)
        self.statusBar().showMessage(f"Opened {Path(resolved).name} ({image.width()}×{image.height()} px)", 6000)
        return True

    def _open_session_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open session", self.settings.last_dir, SESSION_FILTER, options=_file_dialog_options()
        )
        if path:
            self.open_session(path)

    def open_session(self, path: str) -> bool:
        if not self._maybe_save():
            return False
        try:
            session = load_session(path)
        except (OSError, ValueError, KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
            QMessageBox.critical(self, "Cannot open session", f"{path}\n\n{exc}")
            return False
        if session.image_path is None:
            QMessageBox.information(
                self, "Image not found",
                f"The image “{session.image_hint or 'unknown'}” could not be found. Please locate it.",
            )
            found, _ = QFileDialog.getOpenFileName(
                self, "Locate image", self.settings.last_dir, IMAGE_FILTER, options=_file_dialog_options()
            )
            if not found:
                return False
            session.image_path = str(Path(found).resolve())
        image = self._read_image(session.image_path)
        if image.isNull():
            return False
        stored = session.image_size
        if stored != (0, 0) and stored != (image.width(), image.height()):
            QMessageBox.warning(
                self, "Image size differs",
                f"The session was saved with a {stored[0]}×{stored[1]} px image, but this image is "
                f"{image.width()}×{image.height()} px. Line positions may not match.",
            )
        self._set_tool(Mode.SELECT)
        self.doc.load_session(session, image)
        self._session_file = Path(path).resolve()
        self.settings.last_dir = str(self._session_file.parent)
        self.statusBar().showMessage(f"Opened session {self._session_file.name}", 6000)
        return True

    # -------------------------------------------------------- file: save
    def _default_name(self, suffix: str) -> str:
        image = self.doc.session.image_path
        stem = Path(image).stem if image else "measurements"
        folder = Path(image).parent if image else Path(self.settings.last_dir)
        return str(folder / f"{stem}{suffix}")

    def save_session(self) -> bool:
        if not self.doc.has_image:
            return False
        if self._session_file is None:
            return self.save_session_as()
        return self._write_session(self._session_file)

    def save_session_as(self) -> bool:
        if not self.doc.has_image:
            return False
        path, _ = QFileDialog.getSaveFileName(
            self, "Save session", self._default_name(SESSION_SUFFIX), SESSION_FILTER,
            options=_file_dialog_options(),
        )
        if not path:
            return False
        if not path.lower().endswith(".json"):
            path += SESSION_SUFFIX
        return self._write_session(Path(path))

    def _write_session(self, path: Path) -> bool:
        try:
            save_session(self.doc.session, path)
        except OSError as exc:
            QMessageBox.critical(self, "Cannot save session", f"{path}\n\n{exc}")
            return False
        self._session_file = path.resolve()
        self.doc.mark_saved()
        self.statusBar().showMessage(f"Saved {path.name}", 5000)
        return True

    def _maybe_save(self) -> bool:
        """Ask about unsaved changes. Returns False if the user cancels."""
        if not self.doc.is_modified():
            return True
        answer = QMessageBox.question(
            self, "Unsaved changes", "Save the measurements to a session file first?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self.save_session()
        return True

    # ------------------------------------------------------------ exports
    def export_csv_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export measurements", self._default_name(".csv"), "CSV (*.csv)",
            options=_file_dialog_options(),
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            export_csv(path, self.doc.session)
        except OSError as exc:
            QMessageBox.critical(self, "Cannot export", f"{path}\n\n{exc}")
            return
        self.statusBar().showMessage(f"Exported {len(self.doc.session.measurements)} measurements to {Path(path).name}", 6000)

    def export_image_dialog(self) -> None:
        path, selected = QFileDialog.getSaveFileName(
            self, "Export annotated image", self._default_name("_annotated.png"),
            "PNG (*.png);;JPEG (*.jpg *.jpeg)", options=_file_dialog_options(),
        )
        if not path:
            return
        if not path.lower().endswith((".png", ".jpg", ".jpeg")):
            path += ".jpg" if "JPEG" in selected else ".png"
        error = save_image(self.canvas.render_annotated(), path)
        if error:
            QMessageBox.critical(self, "Cannot export", f"{path}\n\n{error}")
        else:
            self.statusBar().showMessage(f"Exported {Path(path).name}", 6000)

    def copy_image(self) -> None:
        if self.doc.has_image:
            QGuiApplication.clipboard().setImage(self.canvas.render_annotated())
            self.statusBar().showMessage("Annotated image copied to the clipboard", 4000)

    # -------------------------------------------------------------- misc
    def _about(self) -> None:
        QMessageBox.about(
            self, "About SporeMeasure",
            f"<b>SporeMeasure {__version__}</b><br>Measure the size of spores in microscopy pictures.<br><br>"
            f"Calibrations: {escape(str(config_dir() / 'calibrations.json'))}",
        )

    def closeEvent(self, event) -> None:
        if not self._maybe_save():
            event.ignore()
            return
        self._close_calibration_dialog()
        self.settings.set_display(self.doc.session.display)
        cal = self.doc.session.calibration
        self.settings.last_calibration_id = cal.id if cal else None
        try:
            self.settings.save()
        except OSError:
            pass
        event.accept()
