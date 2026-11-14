from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QContextMenuEvent, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsScene, QGraphicsView

from .document import Document
from ..util.summary import measurement_summary
from .items import HandleItem, LabelItem, MeasureLineItem, ScaleBarItem, SummaryItem

MIN_LINE_PX = 3.0  # shorter drags are treated as accidental clicks
MIN_ZOOM, MAX_ZOOM = 0.02, 40.0
CALIBRATION_COLOR = "#ffd60a"


class Mode(Enum):
    SELECT = "select"  # click lines to select, drag end points, drag background to pan
    MEASURE = "measure"  # drag to draw a measurement line
    CALIBRATE = "calibrate"  # drag to draw the calibration reference line


class Canvas(QGraphicsView):
    cursorMoved = Signal(object)  # QPointF in image pixels, or None when outside
    drawingLength = Signal(float)  # live length in px while drawing, -1 when done
    selectionChangedIds = Signal(list)
    calibrationLineChanged = Signal(float)  # px length of the calibration line, -1 if cleared
    zoomChanged = Signal(float)
    contextMenuRequested = Signal(object)

    def __init__(self, doc: Document, parent=None) -> None:
        super().__init__(parent)
        self.doc = doc
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor(38, 38, 38))
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

        self._pixmap_item = None
        self._scale_bar: ScaleBarItem | None = None
        self._summary: SummaryItem | None = None
        self._items: dict[int, MeasureLineItem] = {}
        self._calib_item: MeasureLineItem | None = None
        self._rubber: QGraphicsLineItem | None = None
        self._start = QPointF()
        self._panning = False
        self._pan_last = None
        self._mode = Mode.SELECT
        self.set_mode(Mode.SELECT)

        doc.imageChanged.connect(self._on_image_changed)
        doc.measurementAdded.connect(self._on_added)
        doc.measurementRemoved.connect(self._on_removed)
        doc.measurementChanged.connect(self._on_changed)
        doc.measurementsReset.connect(self._rebuild_lines)
        doc.calibrationChanged.connect(self._restyle_all)
        doc.displayChanged.connect(self._restyle_all)
        for signal in (
            doc.measurementAdded,
            doc.measurementRemoved,
            doc.measurementChanged,
            doc.measurementsReset,
        ):
            signal.connect(lambda *_: self._refresh_summary())
        self._scene.selectionChanged.connect(self._emit_selection)

    # ---- host interface used by the line items ----
    def format_length(self, px: float) -> str:
        return self.doc.format_length(px)

    def line_moving(self, item: MeasureLineItem) -> None:
        if item.kind == "calibration":
            self.calibrationLineChanged.emit(item.length_px)

    def line_edited(self, item: MeasureLineItem, old, new) -> None:
        if item.kind == "measure":
            self.doc.move_line(item.mid, new[0], new[1])
        else:
            self.calibrationLineChanged.emit(item.length_px)

    def summary_moved(self, position: QPointF) -> None:
        self.doc.update_display(summary_position=(position.x(), position.y()))

    def label_moved(self, mid: int, position: tuple[float, float]) -> None:
        self.doc.set_label_position(mid, position)

    # ---- modes ----
    @property
    def mode(self) -> Mode:
        return self._mode

    def set_mode(self, mode: Mode) -> None:
        self._cancel_drawing()
        self._mode = mode
        if mode == Mode.SELECT:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.viewport().unsetCursor()
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def _cancel_drawing(self) -> None:
        if self._rubber is not None:
            self._scene.removeItem(self._rubber)
            self._rubber = None
            self.drawingLength.emit(-1.0)

    # ---- scene building ----
    def has_image(self) -> bool:
        return self._pixmap_item is not None

    def image_rect(self) -> QRectF:
        return self._scene.sceneRect()

    def _on_image_changed(self) -> None:
        self._scene.blockSignals(True)
        self._scene.clear()
        self._scene.blockSignals(False)
        self._items.clear()
        self._calib_item = None
        self._rubber = None
        self._pixmap_item = None
        self._scale_bar = None
        self._summary = None
        image = self.doc.image
        if image.isNull():
            self._scene.setSceneRect(QRectF())
            self._emit_selection()
            return
        self._pixmap_item = self._scene.addPixmap(QPixmap.fromImage(image))
        self._pixmap_item.setZValue(0)
        self._pixmap_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._scene.setSceneRect(QRectF(0, 0, image.width(), image.height()))
        self._scale_bar = ScaleBarItem()
        self._scene.addItem(self._scale_bar)
        self._summary = SummaryItem(self)
        self._scene.addItem(self._summary)
        self._rebuild_lines()
        self._refresh_scale_bar()
        self._refresh_summary()
        self.fit()

    def _rebuild_lines(self) -> None:
        for item in list(self._items.values()):
            self._scene.removeItem(item)
        self._items.clear()
        if self.has_image():
            for m in self.doc.session.measurements:
                self._add_line_item(m)
        self._emit_selection()

    def _add_line_item(self, m) -> None:
        item = MeasureLineItem(self, m.id, m.p1, m.p2)
        self._scene.addItem(item)
        item.set_hit_scale(self.transform().m11())
        self._items[m.id] = item
        self._style_item(item, m)

    def _style_item(self, item: MeasureLineItem, m) -> None:
        display = self.doc.session.display
        height = self.doc.session.image_size[1]
        background_color = (
            QColor(m.label_background_color or display.label_background_color)
            if m.label_background_color or display.label_background_color
            else None
        )
        if background_color is not None and not background_color.isValid():
            background_color = None
        item.apply_style(
            QColor(m.color or display.line_color),
            display.effective_line_width(height),
            display.effective_font_size(height),
            self.format_length(m.length_px),
            display.show_labels and m.label_visible,
            background_color,
            m.label_position,
        )

    def _on_added(self, m) -> None:
        if self.has_image():
            self._add_line_item(m)

    def _on_removed(self, mid: int) -> None:
        item = self._items.pop(mid, None)
        if item is not None:
            self._scene.removeItem(item)

    def _on_changed(self, mid: int) -> None:
        item, m = self._items.get(mid), self.doc.session.find(mid)
        if item is not None and m is not None:
            item.set_points(m.p1, m.p2)
            self._style_item(item, m)

    def _restyle_all(self) -> None:
        for mid, item in self._items.items():
            m = self.doc.session.find(mid)
            if m is not None:
                self._style_item(item, m)
        self._refresh_scale_bar()
        self._refresh_summary()

    def _refresh_scale_bar(self) -> None:
        if self._scale_bar is not None:
            w, h = self.doc.session.image_size
            self._scale_bar.configure(w, h, self.doc.session.display, self.doc.session.calibration)

    def _refresh_summary(self) -> None:
        if self._summary is None:
            return
        display = self.doc.session.display
        width, height = self.doc.session.image_size
        if width <= 0 or height <= 0:
            self._summary.setVisible(False)
            return
        self._summary.configure(
            measurement_summary(self.doc.session),
            QColor(display.line_color),
            display.effective_font_size(height),
            width,
        )
        x, y = display.summary_position
        x = min(max(0.0, x), max(0.0, width - self._summary.boundingRect().width()))
        y = min(max(0.0, y), max(0.0, height - self._summary.boundingRect().height()))
        self._summary.setPos(x, y)
        self._summary.setVisible(display.summary_visible)

    # ---- selection ----
    def selected_ids(self) -> list[int]:
        return sorted(
            it.mid
            for it in self._scene.selectedItems()
            if isinstance(it, MeasureLineItem) and it.kind == "measure"
        )

    def select_ids(self, ids) -> None:
        wanted = set(ids)
        self._scene.blockSignals(True)
        for mid, item in self._items.items():
            item.setSelected(mid in wanted)
        self._scene.blockSignals(False)

    def _emit_selection(self) -> None:
        self.selectionChangedIds.emit(self.selected_ids())

    # ---- calibration line ----
    def calibration_line_length(self) -> float:
        return self._calib_item.length_px if self._calib_item is not None else 0.0

    def clear_calibration_line(self) -> None:
        if self._calib_item is not None:
            self._scene.removeItem(self._calib_item)
            self._calib_item = None
            self.calibrationLineChanged.emit(-1.0)

    def _set_calibration_line(self, p1: QPointF, p2: QPointF) -> None:
        if self._calib_item is not None:
            self._scene.removeItem(self._calib_item)
        item = MeasureLineItem(self, -1, (p1.x(), p1.y()), (p2.x(), p2.y()), kind="calibration")
        self._scene.addItem(item)
        item.set_hit_scale(self.transform().m11())
        height = self.doc.session.image_size[1]
        display = self.doc.session.display
        item.apply_style(QColor(CALIBRATION_COLOR), display.effective_line_width(height), 12, "", False)
        self._calib_item = item
        self.calibrationLineChanged.emit(item.length_px)

    # ---- zoom ----
    def fit(self) -> None:
        if self._pixmap_item is not None:
            self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
            self._after_zoom()

    def actual_size(self) -> None:
        if self.has_image():
            self.resetTransform()
            self._after_zoom()

    def zoom_by(self, factor: float, centered: bool = True) -> None:
        if not self.has_image():
            return
        current = self.transform().m11()
        factor = min(max(current * factor, MIN_ZOOM), MAX_ZOOM) / current
        anchor = self.transformationAnchor()
        if centered:
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.scale(factor, factor)
        self.setTransformationAnchor(anchor)
        self._after_zoom()

    def zoom_in(self) -> None:
        self.zoom_by(1.25)

    def zoom_out(self) -> None:
        self.zoom_by(1 / 1.25)

    def _after_zoom(self) -> None:
        scale = self.transform().m11()
        for item in self._items.values():
            item.set_hit_scale(scale)
        if self._calib_item is not None:
            self._calib_item.set_hit_scale(scale)
        self.zoomChanged.emit(scale)

    def wheelEvent(self, event) -> None:
        dy = event.angleDelta().y()
        if dy and self.has_image():
            self.zoom_by(1.15 ** (dy / 120.0), centered=False)
            event.accept()
        else:
            super().wheelEvent(event)

    # ---- mouse / keys ----
    def _clamp(self, p: QPointF) -> QPointF:
        r = self._scene.sceneRect()
        return QPointF(min(max(p.x(), r.left()), r.right()), min(max(p.y(), r.top()), r.bottom()))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_last = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if (
            self._mode != Mode.SELECT
            and event.button() == Qt.MouseButton.LeftButton
            and self.has_image()
            and not isinstance(
                self.itemAt(event.position().toPoint()), (HandleItem, LabelItem, SummaryItem)
            )
        ):
            self._start = self._clamp(self.mapToScene(event.position().toPoint()))
            pen = QPen(QColor(CALIBRATION_COLOR if self._mode == Mode.CALIBRATE else self.doc.session.display.line_color), 2)
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            self._rubber = QGraphicsLineItem(QLineF(self._start, self._start))
            self._rubber.setPen(pen)
            self._rubber.setZValue(70)
            self._scene.addItem(self._rubber)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = self.mapToScene(event.position().toPoint())
        self.cursorMoved.emit(pos if self.has_image() and self.image_rect().contains(pos) else None)
        if self._panning:
            now = event.position().toPoint()
            delta = now - self._pan_last
            self._pan_last = now
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        if self._rubber is not None:
            line = QLineF(self._start, self._clamp(pos))
            self._rubber.setLine(line)
            self.drawingLength.emit(line.length())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._panning and event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            if self._mode == Mode.SELECT:
                self.viewport().unsetCursor()
            else:
                self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            event.accept()
            return
        if self._rubber is not None and event.button() == Qt.MouseButton.LeftButton:
            line = self._rubber.line()
            self._cancel_drawing()
            if line.length() >= MIN_LINE_PX:
                if self._mode == Mode.MEASURE:
                    self.doc.add_line((line.x1(), line.y1()), (line.x2(), line.y2()))
                else:
                    self._set_calibration_line(line.p1(), line.p2())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if self.has_image():
            self.contextMenuRequested.emit(event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def leaveEvent(self, event) -> None:
        self.cursorMoved.emit(None)
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self._rubber is not None:
            self._cancel_drawing()
            event.accept()
            return
        super().keyPressEvent(event)

    # ---- export ----
    def render_annotated(self) -> QImage:
        """Render the image with lines, labels, scale bar and summary at full resolution."""
        w, h = self.doc.image.width(), self.doc.image.height()
        out = QImage(w, h, QImage.Format.Format_RGB32)
        out.fill(Qt.GlobalColor.black)
        selected = [it for it in self._scene.selectedItems()]
        self._scene.blockSignals(True)
        self._scene.clearSelection()  # hides the end-point handles
        hidden = [it for it in (self._calib_item, self._rubber) if it is not None and it.isVisible()]
        for it in hidden:
            it.setVisible(False)
        painter = QPainter(out)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self._scene.render(painter, QRectF(0, 0, w, h), QRectF(0, 0, w, h))
        painter.end()
        for it in hidden:
            it.setVisible(True)
        for it in selected:
            it.setSelected(True)
        self._scene.blockSignals(False)
        return out
