"""End-to-end tests that drive the real window with simulated mouse input."""
import csv

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog

import sporemeasure.ui.main_window as main_window
from sporemeasure.storage.calibration_store import CalibrationStore
from sporemeasure.storage.settings_store import SettingsStore
from sporemeasure.ui.canvas import Mode
from sporemeasure.ui.items import HandleItem
from sporemeasure.ui.main_window import MainWindow


@pytest.fixture
def win(qtbot, tmp_path):
    w = MainWindow(SettingsStore(tmp_path / "s.json"), CalibrationStore(tmp_path / "c.json"))
    qtbot.addWidget(w)
    w.show()
    return w


def vp(win, x, y):
    return win.canvas.mapFromScene(QPointF(x, y))


def drag(qtbot, win, p1, p2):
    view = win.canvas.viewport()
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=vp(win, *p1))
    qtbot.mouseMove(view, vp(win, (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2))
    qtbot.mouseMove(view, vp(win, *p2))
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=vp(win, *p2))


def open_and_calibrate(qtbot, win, ruler_image, name="400X"):
    assert win.open_image(str(ruler_image))
    win.canvas.actual_size()  # 1 scene pixel = 1 screen pixel, so mouse input is exact
    win._set_tool(Mode.CALIBRATE)
    drag(qtbot, win, (100, 300), (500, 300))
    assert win.canvas.calibration_line_length() == pytest.approx(400, abs=1)
    dlg = win._calib_dialog
    assert dlg.apply_button.isEnabled()
    dlg.length_spin.setValue(100.0)
    dlg.name_edit.setText(name)
    dlg._apply()


def test_open_image(win, ruler_image):
    assert win.open_image(str(ruler_image))
    assert win.doc.has_image
    assert win.doc.session.image_size == (800, 600)
    assert "ruler.jpg" in win.windowTitle()


def test_linux_open_image_dialog_uses_qt_dialog(win, monkeypatch):
    monkeypatch.setattr(main_window.sys, "platform", "linux")
    dialog_options = []

    def fake_get_open_file_name(*args, **kwargs):
        dialog_options.append(kwargs.get("options"))
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake_get_open_file_name)

    win._open_image_dialog()

    assert dialog_options == [QFileDialog.Option.DontUseNativeDialog]


def test_calibrate_saves_named_calibration_and_shows_scale_bar(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    cal = win.doc.session.calibration
    assert cal.name == "400X"
    assert cal.pixels_per_unit == pytest.approx(4.0, rel=0.01)
    assert [c.name for c in win.cal_store.all()] == ["400X"]
    assert win.canvas.mode == Mode.SELECT  # returns to select after calibrating
    assert win._calib_dialog is None
    assert win.canvas.calibration_line_length() == 0

    bar = win.canvas._scale_bar
    assert bar.isVisible()
    assert bar.text == "20 µm"  # 20% of 200 µm image width -> nice value
    assert bar.bar_length_px == pytest.approx(20 * cal.pixels_per_unit)


def test_measure_lines_are_tracked_in_um(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))  # same 400 px as the calibration -> ~100 µm
    drag(qtbot, win, (200, 450), (300, 450))  # ~25 µm
    ms = win.doc.session.measurements
    assert len(ms) == 2
    assert win.doc.session.length_unit(ms[0]) == pytest.approx(100, rel=0.01)
    assert win.doc.session.length_unit(ms[1]) == pytest.approx(25, rel=0.02)
    assert win.panel.table.rowCount() == 2
    assert "n = 2" in win.panel.stats.text()
    assert "mean 62." in win.panel.stats.text()


def test_tiny_drag_is_ignored(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (101, 400))
    assert win.doc.session.measurements == []


def test_labels_show_length_and_follow_calibration(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    item = next(iter(win.canvas._items.values()))
    assert item.label.isVisible()
    assert item.label._text.endswith("µm")
    win.doc.update_display(show_labels=False)
    assert not item.label.isVisible()
    win.doc.update_display(show_labels=True, font_size=40)
    assert item.label.isVisible() and item.label.size()[1] > 40


def test_label_can_change_background_and_be_moved(qtbot, win, ruler_image, monkeypatch):
    open_and_calibrate(qtbot, win, ruler_image)
    win.canvas.actual_size()
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    measurement = win.doc.session.measurements[0]
    item = win.canvas._items[measurement.id]

    win.panel.select_ids([measurement.id])
    class MenuAction:
        def __init__(self, text):
            self.text = text

    class MenuStub:
        def __init__(self, parent):
            self.actions = []

        def addAction(self, text):
            action = MenuAction(text)
            self.actions.append(action)
            return action

        def addSeparator(self):
            pass

        def exec(self, pos):
            return next(
                action for action in self.actions
                if action.text == "Set label background color…"
            )

    monkeypatch.setattr("sporemeasure.ui.measurements_panel.QMenu", MenuStub)
    monkeypatch.setattr(
        "sporemeasure.ui.measurements_panel.QColorDialog.getColor",
        lambda *args, **kwargs: QColor("#00ff00"),
    )
    win.panel._context_menu(QPoint())

    assert measurement.label_background_color == "#00ff00"
    assert item.label._background_color == QColor("#00ff00")
    before = win.canvas.render_annotated()
    bg_x = round(item.label.pos().x() + item.label._pad + 1)
    bg_y = round(item.label.pos().y() + item.label._pad + 1)
    # The sample is near the rounded, antialiased edge of the label background.
    assert before.pixelColor(bg_x, bg_y).green() > 100

    center = item.label.mapToScene(item.label.boundingRect().center())
    old_position = item.label.pos()
    drag(qtbot, win, (center.x(), center.y()), (250, 180))
    assert measurement.label_position is not None
    assert measurement.label_position != pytest.approx(
        (old_position.x(), old_position.y()), abs=2
    )
    assert item.label.pos().x() == pytest.approx(measurement.label_position[0])

    after = win.canvas.render_annotated()
    bounds = item.label.boundingRect().toRect().translated(item.label.pos().toPoint())
    assert any(
        after.pixelColor(x, y) != before.pixelColor(x, y)
        for x in range(bounds.left(), bounds.right())
        for y in range(bounds.top(), bounds.bottom())
    )
    win.doc.undo_stack.undo()
    assert measurement.label_position is None
    win.doc.undo_stack.redo()
    assert measurement.label_position is not None
    win.doc.set_label_background_color([measurement.id], None)
    assert measurement.label_background_color is None


def test_display_settings_default_label_background(qtbot, win, ruler_image):
    from sporemeasure.ui.dialogs import SettingsDialog

    win.open_image(str(ruler_image))
    dialog = SettingsDialog(win.doc.session.display, win)
    assert not dialog.label_background_enabled.isChecked()
    assert not dialog.label_background_color.isEnabled()

    dialog.label_background_enabled.setChecked(True)
    dialog.label_background_color._color = QColor("#123456")
    updated = dialog.result_display()
    assert updated.label_background_color == "#123456"

    dialog.label_background_enabled.setChecked(False)
    assert dialog.result_display().label_background_color is None


def test_display_label_background_applies_when_no_measurement_override(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win.canvas.actual_size()
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    measurement = win.doc.session.measurements[0]
    win.doc.update_display(label_background_color="#00ff00")

    item = win.canvas._items[measurement.id]
    assert item.label._background_color == QColor("#00ff00")
    win.doc.set_label_background_color([measurement.id], "#0000ff")
    assert item.label._background_color == QColor("#0000ff")
    win.doc.set_label_background_color([measurement.id], None)
    assert item.label._background_color == QColor("#00ff00")


def test_change_line_color_and_font_size(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    drag(qtbot, win, (100, 450), (500, 450))
    a, b = win.canvas._items.values()
    win.doc.set_default_line_color("#00ff00")
    assert a.pen().color() == QColor("#00ff00") == b.pen().color()
    first = win.doc.session.measurements[0]
    win.doc.set_line_color([first.id], "#0000ff")
    assert a.pen().color() == QColor("#0000ff") and b.pen().color() == QColor("#00ff00")
    win.font_spin.setValue(33)
    assert win.doc.session.display.font_size == 33


def test_dragging_a_handle_edits_the_line_and_undo_restores(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    m = win.doc.session.measurements[0]
    win._set_tool(Mode.SELECT)
    win.canvas.select_ids([m.id])
    assert isinstance(win.canvas.itemAt(vp(win, 500, 400)), HandleItem)

    drag(qtbot, win, (500, 400), (600, 400))
    assert m.p2[0] == pytest.approx(600, abs=1)
    assert win.doc.session.length_unit(m) == pytest.approx(125, rel=0.01)

    win.doc.undo_stack.undo()
    assert m.p2[0] == pytest.approx(500, abs=1)
    assert win.panel.table.item(0, 2).text().startswith("100.")


def test_pairing_measurements_shows_q_and_tracks_undo(qtbot, win, ruler_image, monkeypatch):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    drag(qtbot, win, (200, 450), (400, 450))
    win.panel.select_ids([1, 2])
    assert win.panel.selected_ids() == [1, 2]
    monkeypatch.setattr(
        "sporemeasure.ui.measurements_panel.QInputDialog.getItem",
        lambda *args: ("#1 (100.00 µm)", True),
    )

    win.panel._pair_selected()

    length, width = win.doc.session.measurements
    assert (length.pair_id, length.pair_role) == (1, "length")
    assert (width.pair_id, width.pair_role) == (1, "width")
    assert win.panel.table.item(0, 1).text() == "#1 Length"
    assert win.panel.table.item(1, 1).text() == "#1 Width"
    assert win.panel.table.item(0, 4).text() == "2.00"
    assert win.panel.table.item(1, 4).text() == ""
    assert "Basic Notation: 100–100 × 50–50 µm" in win.panel.stats.text()
    assert "Average size: 100 × 50 µm" in win.panel.stats.text()
    assert "Average Q: 2.00" in win.panel.stats.text()

    win.doc.undo_stack.undo()
    assert length.pair_id is None and width.pair_id is None
    win.doc.undo_stack.redo()
    win.doc.remove_lines([width.id])
    assert length.pair_id is None and length.pair_role is None
    win.doc.undo_stack.undo()
    assert win.doc.session.q_value(length) == pytest.approx(2.0)


def test_grouped_summary_uses_dimension_ranges_and_average_q(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    session = win.doc.session
    measurements = [
        win.doc.add_line((0, 0), (48, 0)),
        win.doc.add_line((0, 0), (0, 40)),
        win.doc.add_line((0, 0), (60, 0)),
        win.doc.add_line((0, 0), (0, 32)),
    ]
    win.doc.pair_measurements(measurements[0].id, measurements[1].id)
    win.doc.pair_measurements(measurements[2].id, measurements[3].id)

    summary = win.panel.stats.text()
    assert "Basic Notation: 12–15 × 8–10 µm" in summary
    assert "n = " not in summary
    assert "Average size: 13.5 × 9 µm" in summary
    assert "Average Q: 1.54" in summary
    assert session.q_value(measurements[0]) == pytest.approx(1.2)


def test_menu_action_tooltips_include_shortcuts(win):
    actions = [win.a_open, win.a_undo, win.a_redo, *win.tool_actions.values()]
    for action in actions:
        shortcut = action.shortcut().toString()
        assert shortcut
        assert shortcut in action.toolTip()


def test_dragging_line_body_moves_both_endpoints_and_undo_restores(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    m = win.doc.session.measurements[0]
    win._set_tool(Mode.SELECT)

    drag(qtbot, win, (300, 400), (300, 430))

    assert m.p1 == pytest.approx((100, 430), abs=1)
    assert m.p2 == pytest.approx((500, 430), abs=1)
    assert win.doc.session.length_unit(m) == pytest.approx(100, rel=0.01)
    win.doc.undo_stack.undo()
    assert m.p1 == pytest.approx((100, 400), abs=1)
    assert m.p2 == pytest.approx((500, 400), abs=1)


def test_delete_and_undo(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    mid = win.doc.session.measurements[0].id
    win._set_tool(Mode.SELECT)
    win.canvas.select_ids([mid])
    win.delete_selected()
    assert win.doc.session.measurements == [] and win.panel.table.rowCount() == 0
    win.doc.undo_stack.undo()
    assert len(win.doc.session.measurements) == 1 and win.panel.table.rowCount() == 1


def test_switching_calibrations_changes_lengths(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image, name="400X")
    win.doc.session  # second calibration: same line means 200 um (2 px/um)
    win._set_tool(Mode.CALIBRATE)
    drag(qtbot, win, (100, 300), (500, 300))
    win._calib_dialog.length_spin.setValue(200.0)
    win._calib_dialog.name_edit.setText("200X")
    win._calib_dialog._apply()
    assert [c.name for c in win.cal_store.all()] == ["400X", "200X"]
    assert win.cal_combo.currentText() == "200X"

    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    m = win.doc.session.measurements[0]
    assert win.doc.session.length_unit(m) == pytest.approx(200, rel=0.01)

    win.cal_combo.setCurrentIndex(win.cal_combo.findText("400X"))
    win._on_calibration_chosen(win.cal_combo.currentIndex())
    assert win.doc.session.length_unit(m) == pytest.approx(100, rel=0.01)  # same line, new scale


def test_calibration_replace_keeps_one_entry(qtbot, win, ruler_image, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    open_and_calibrate(qtbot, win, ruler_image, name="400X")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    win._set_tool(Mode.CALIBRATE)
    drag(qtbot, win, (100, 300), (500, 300))
    win._calib_dialog.length_spin.setValue(50.0)
    win._calib_dialog.name_edit.setText("400x")  # same name, different case
    win._calib_dialog._apply()
    assert len(win.cal_store.all()) == 1
    assert win.doc.session.calibration.pixels_per_unit == pytest.approx(8.0, rel=0.01)


def test_calibration_persists_across_restarts(qtbot, tmp_path, ruler_image):
    paths = (tmp_path / "s.json", tmp_path / "c.json")
    w1 = MainWindow(SettingsStore(paths[0]), CalibrationStore(paths[1]))
    qtbot.addWidget(w1)
    w1.show()
    open_and_calibrate(qtbot, w1, ruler_image)
    w1.close()

    w2 = MainWindow(SettingsStore(paths[0]), CalibrationStore(paths[1]))
    qtbot.addWidget(w2)
    assert w2.doc.session.calibration is not None
    assert w2.doc.session.calibration.name == "400X"
    assert w2.cal_combo.currentText() == "400X"


def test_export_csv_and_annotated_image(qtbot, win, ruler_image, tmp_path):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    from sporemeasure.export.csv_export import export_csv

    export_csv(tmp_path / "m.csv", win.doc.session)
    rows = list(csv.DictReader((tmp_path / "m.csv").open(encoding="utf-8")))
    assert len(rows) == 1 and float(rows[0]["length_um"]) == pytest.approx(100, rel=0.01)

    image = win.canvas.render_annotated()
    assert (image.width(), image.height()) == (800, 600)  # full resolution
    reds = [QColor(image.pixel(300, y)) for y in (399, 400)]
    assert any(c.red() > 200 and c.green() < 120 for c in reds)  # the measurement line
    assert QColor(image.pixel(50, 50)) == QColor("white")  # untouched background
    bar = win.canvas._scale_bar
    px = image.pixelColor(int(bar.pos().x() + bar.boundingRect().width() / 2), int(bar.pos().y() + bar.boundingRect().height() - 8))
    assert px.red() > 240 and px.green() > 240  # white scale bar drawn on dark backing
    assert win.canvas.calibration_line_length() == 0


def test_summary_context_menu_move_and_export(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    win.canvas.actual_size()
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    without_summary = win.canvas.render_annotated()

    local_pos = vp(win, 500, 500)
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        local_pos,
        win.canvas.viewport().mapToGlobal(local_pos),
    )
    QApplication.sendEvent(win.canvas.viewport(), event)
    qtbot.waitUntil(
        lambda: win._canvas_context_menu is not None
        and win._canvas_context_menu.isVisible()
    )
    action = win._canvas_context_menu.actions()[0]
    assert action.text() == "Show measurement summary"
    action.trigger()
    qtbot.waitUntil(lambda: win.canvas._summary.isVisible())

    summary = win.canvas._summary
    assert summary._text == win.panel.stats.text()
    original_pos = summary.pos()
    start = vp(win, original_pos.x() + 10, original_pos.y() + 10)
    finish = vp(win, 250, 180)
    qtbot.mousePress(win.canvas.viewport(), Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(win.canvas.viewport(), finish)
    qtbot.mouseRelease(win.canvas.viewport(), Qt.MouseButton.LeftButton, pos=finish)

    assert summary.pos() != original_pos
    assert win.doc.session.display.summary_position == (
        summary.pos().x(),
        summary.pos().y(),
    )
    annotated = win.canvas.render_annotated()
    bounds = summary.boundingRect().toRect().translated(summary.pos().toPoint())
    assert any(
        annotated.pixelColor(x, y) != without_summary.pixelColor(x, y)
        for x in range(bounds.left(), bounds.right())
        for y in range(bounds.top(), bounds.bottom())
    )


def test_scale_bar_toggle_and_position(qtbot, win, ruler_image):
    open_and_calibrate(qtbot, win, ruler_image)
    bar = win.canvas._scale_bar
    assert bar.isVisible() and bar.pos().x() > 400 and bar.pos().y() > 300  # bottom-right
    win.a_scalebar.trigger()
    assert not bar.isVisible()
    win.a_scalebar.trigger()
    assert bar.isVisible()


def test_no_calibration_means_pixels_and_no_scale_bar(qtbot, win, ruler_image):
    win.open_image(str(ruler_image))
    win.canvas.actual_size()
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    assert not win.canvas._scale_bar.isVisible()
    assert win.panel.table.item(0, 2).text() == "–"
    assert "px" in win.panel.stats.text()
    item = next(iter(win.canvas._items.values()))
    assert item.label._text.endswith("px")


def test_session_save_and_reload(qtbot, win, ruler_image, tmp_path):
    open_and_calibrate(qtbot, win, ruler_image)
    win._set_tool(Mode.MEASURE)
    drag(qtbot, win, (100, 400), (500, 400))
    drag(qtbot, win, (200, 450), (300, 450))
    win.doc.set_note(1, "spore A")
    assert win.doc.is_modified()
    assert win._write_session(tmp_path / "ruler.sporemeasure.json")
    assert not win.doc.is_modified()

    win.open_image(str(ruler_image))  # clears the measurements
    assert win.doc.session.measurements == []
    assert win.open_session(str(tmp_path / "ruler.sporemeasure.json"))
    ms = win.doc.session.measurements
    assert [m.note for m in ms] == ["spore A", ""]
    assert win.doc.session.length_unit(ms[0]) == pytest.approx(100, rel=0.01)
    assert len(win.canvas._items) == 2 and win.panel.table.rowCount() == 2


def test_resolution_mismatch_is_flagged(qtbot, win, ruler_image, tmp_path):
    open_and_calibrate(qtbot, win, ruler_image)
    other = QImage(1600, 1200, QImage.Format.Format_RGB32)
    other.fill(QColor("gray"))
    path = tmp_path / "big.jpg"
    other.save(str(path), "JPG")
    win.open_image(str(path))
    assert not win.doc.calibration_matches_image()
    assert "differs" in win.cal_label.text()
    win.open_image(str(ruler_image))
    assert win.doc.calibration_matches_image()
    assert "differs" not in win.cal_label.text()


def test_cancel_calibration_discards_line(qtbot, win, ruler_image):
    win.open_image(str(ruler_image))
    win.canvas.actual_size()
    win._set_tool(Mode.CALIBRATE)
    drag(qtbot, win, (100, 300), (500, 300))
    win._calib_dialog.reject()
    assert win.canvas.mode == Mode.SELECT
    assert win.canvas.calibration_line_length() == 0
    assert win.doc.session.calibration is None
    assert win.cal_store.all() == []


def test_short_calibration_line_warns(qtbot, win, ruler_image):
    win.open_image(str(ruler_image))
    win.canvas.actual_size()
    win._set_tool(Mode.CALIBRATE)
    drag(qtbot, win, (100, 300), (120, 300))
    assert "Short line" in win._calib_dialog.warning.text()
    win._set_tool(Mode.SELECT)
