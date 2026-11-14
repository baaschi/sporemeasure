"""Graphics items for the image canvas.

Everything on the canvas lives in *image pixel coordinates*. Sizes (line
width, label font, scale bar) are in image pixels too, so what you see is what
gets exported, regardless of zoom."""

from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
)
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsItem, QGraphicsLineItem

from ..models import UNIT, Calibration, DisplaySettings
from ..util.scalebar_math import nice_length

_Change = QGraphicsItem.GraphicsItemChange
_Flag = QGraphicsItem.GraphicsItemFlag

HANDLE_RADIUS = 6.0  # screen pixels (handles ignore the zoom level)
HIT_WIDTH = 14.0  # screen pixels: how close a click must be to select a line


def contrast_color(color: QColor, alpha: int = 150) -> QColor:
    """Black or white (semi-transparent), whichever contrasts with `color`."""
    luminance = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    result = QColor(0, 0, 0) if luminance > 140 else QColor(255, 255, 255)
    result.setAlpha(alpha)
    return result


def _bold_font(pixel_size: float) -> QFont:
    font = QFont()
    font.setPixelSize(max(1, int(round(pixel_size))))
    font.setBold(True)
    return font


class HandleItem(QGraphicsEllipseItem):
    """Draggable end point of a line. Keeps a constant on-screen size."""

    def __init__(self, owner: "MeasureLineItem") -> None:
        super().__init__(-HANDLE_RADIUS, -HANDLE_RADIUS, 2 * HANDLE_RADIUS, 2 * HANDLE_RADIUS, owner)
        self.owner = owner
        self.setFlags(
            _Flag.ItemIsMovable | _Flag.ItemSendsGeometryChanges | _Flag.ItemIgnoresTransformations
        )
        self.setPen(QPen(QColor("white"), 1.5))
        self.setBrush(QBrush(QColor(0, 0, 0, 90)))
        self.setZValue(30)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setVisible(False)

    def itemChange(self, change, value):
        if change == _Change.ItemPositionChange and self.scene() is not None and not self.owner.blocked:
            rect = self.scene().sceneRect()  # keep the end point inside the image
            return QPointF(
                min(max(value.x(), rect.left()), rect.right()),
                min(max(value.y(), rect.top()), rect.bottom()),
            )
        if change == _Change.ItemPositionHasChanged and not self.owner.blocked:
            self.owner.handle_moved()
        return super().itemChange(change, value)

    def mousePressEvent(self, event) -> None:
        self.owner.handle_pressed()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self.owner.handle_released()


class LabelItem(QGraphicsItem):
    """Text with a contrasting translucent background."""

    def __init__(self, parent: QGraphicsItem | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._color = QColor("white")
        self._background_color: QColor | None = None
        self._font = _bold_font(12)
        self._rect = QRectF()
        self._pad = 3.0
        self._drag_start: QPointF | None = None
        self.setZValue(15)
        self.setFlags(_Flag.ItemIsMovable | _Flag.ItemSendsGeometryChanges)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_content(
        self,
        text: str,
        color: QColor,
        font_px: float,
        background_color: QColor | None = None,
    ) -> None:
        self.prepareGeometryChange()
        self._text, self._color = text, color
        self._background_color = background_color
        self._font = _bold_font(font_px)
        metrics = QFontMetricsF(self._font)
        self._pad = max(2.0, font_px * 0.25)
        self._rect = QRectF(
            0, 0, metrics.horizontalAdvance(text) + 2 * self._pad, metrics.height() + self._pad
        )
        self.update()

    def size(self) -> tuple[float, float]:
        return self._rect.width(), self._rect.height()

    def boundingRect(self) -> QRectF:
        return self._rect

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        background = self._background_color or contrast_color(self._color)
        painter.setBrush(background)
        painter.drawRoundedRect(self._rect, self._pad, self._pad)
        painter.setFont(self._font)
        if self._background_color is None:
            painter.setPen(self._color)
        else:
            luminance = (
                0.299 * background.red()
                + 0.587 * background.green()
                + 0.114 * background.blue()
            )
            painter.setPen(QColor("black") if luminance > 140 else QColor("white"))
        painter.drawText(self._rect, Qt.AlignmentFlag.AlignCenter, self._text)

    def mousePressEvent(self, event) -> None:
        self._drag_start = self.pos()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self._drag_start is not None and self._drag_start != self.pos():
            self.parentItem().label_moved(self.pos())
        self._drag_start = None

    def itemChange(self, change, value):
        if change == _Change.ItemPositionChange and self.scene() is not None:
            rect = self.scene().sceneRect()
            return QPointF(
                min(max(value.x(), rect.left()), max(rect.left(), rect.right() - self._rect.width())),
                min(max(value.y(), rect.top()), max(rect.top(), rect.bottom() - self._rect.height())),
            )
        return super().itemChange(change, value)


class MeasureLineItem(QGraphicsLineItem):
    """A measurement line (kind="measure") or the temporary calibration line
    (kind="calibration"). `host` (the canvas) supplies format_length(),
    line_moving() and line_edited()."""

    def __init__(self, host, mid: int, p1, p2, kind: str = "measure") -> None:
        super().__init__(QLineF(QPointF(*p1), QPointF(*p2)))
        self.host, self.mid, self.kind = host, mid, kind
        self.blocked = False  # True while we move handles programmatically
        self._hit_scale = 1.0
        self._drag_start = None
        self._color = QColor("red")
        self._font_px = 12.0
        self._label_position: QPointF | None = None
        self.h1 = HandleItem(self)
        self.h2 = HandleItem(self)
        self.label = LabelItem(self)
        self._sync_handles()
        if kind == "measure":
            self.setFlags(_Flag.ItemIsSelectable | _Flag.ItemIsMovable | _Flag.ItemSendsGeometryChanges)
            self.setZValue(10)
        else:  # calibration line: handles always visible, no label
            self.setZValue(60)
            self.h1.setVisible(True)
            self.h2.setVisible(True)
            self.label.setVisible(False)

    # ---- geometry ----
    @property
    def length_px(self) -> float:
        return self.line().length()

    def points(self):
        line = self.line()
        p1, p2 = self.mapToScene(line.p1()), self.mapToScene(line.p2())
        return (p1.x(), p1.y()), (p2.x(), p2.y())

    def set_points(self, p1, p2) -> None:
        self.setPos(0, 0)
        self.setLine(QLineF(QPointF(*p1), QPointF(*p2)))
        self._sync_handles()
        self._refresh_label()

    def _sync_handles(self) -> None:
        self.blocked = True
        self.h1.setPos(self.line().p1())
        self.h2.setPos(self.line().p2())
        self.blocked = False

    def set_hit_scale(self, view_scale: float) -> None:
        self.prepareGeometryChange()
        self._hit_scale = max(view_scale, 1e-6)

    def shape(self) -> QPainterPath:
        path = QPainterPath(self.line().p1())
        path.lineTo(self.line().p2())
        stroker = QPainterPathStroker()
        stroker.setWidth(max(self.pen().widthF(), HIT_WIDTH / self._hit_scale))
        return stroker.createStroke(path)

    def boundingRect(self) -> QRectF:
        return self.shape().boundingRect()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setPen(self.pen())
        painter.drawLine(self.line())

    # ---- style ----
    def apply_style(
        self,
        color: QColor,
        width: float,
        font_px: float,
        text: str,
        show_label: bool,
        label_background_color: QColor | None = None,
        label_position: tuple[float, float] | None = None,
    ) -> None:
        self._color, self._font_px = color, font_px
        pen = QPen(color, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if self.kind == "calibration":
            pen.setStyle(Qt.PenStyle.DashLine)
        self.prepareGeometryChange()
        self.setPen(pen)
        self._label_position = (
            QPointF(*label_position) if label_position is not None else None
        )
        if self.kind == "measure" and show_label:
            self.label.setVisible(True)
            self.label.set_content(text, color, font_px, label_background_color)
            if self._label_position is None:
                self._place_label()
            else:
                self.label.setPos(self._label_position)
        else:
            self.label.setVisible(False)
        self.update()

    def _refresh_label(self) -> None:
        if self.kind == "measure" and self.label.isVisible():
            m = self.host.doc.session.find(self.mid)
            display = self.host.doc.session.display
            background_value = (
                m.label_background_color
                if m and m.label_background_color
                else display.label_background_color
            )
            background = QColor(background_value) if background_value else None
            if background is not None and not background.isValid():
                background = None
            if background is not None and not background.isValid():
                background = None
            self.label.set_content(
                self.host.format_length(self.length_px), self._color, self._font_px, background
            )
            if self._label_position is None:
                self._place_label()

    def label_moved(self, position: QPointF) -> None:
        self._label_position = QPointF(position)
        self.host.label_moved(self.mid, (position.x(), position.y()))

    def _place_label(self) -> None:
        """Put the label beside the middle of the line, on the upper side."""
        line = self.line()
        length = line.length()
        if length > 0:
            nx, ny = -line.dy() / length, line.dx() / length
            if ny > 0:
                nx, ny = -nx, -ny
        else:
            nx, ny = 0.0, -1.0
        w, h = self.label.size()
        gap = self._font_px * 0.4 + self.pen().widthF()
        reach = gap + abs(nx) * w / 2 + abs(ny) * h / 2
        cx = line.center().x() + nx * reach
        cy = line.center().y() + ny * reach
        x, y = cx - w / 2, cy - h / 2
        scene = self.scene()
        if scene is not None and not scene.sceneRect().isEmpty():
            rect = scene.sceneRect()
            x = min(max(x, rect.left()), max(rect.left(), rect.right() - w))
            y = min(max(y, rect.top()), max(rect.top(), rect.bottom() - h))
        self.label.setPos(x, y)

    # ---- handle callbacks ----
    def handle_pressed(self) -> None:
        self._drag_start = self.points()
        self.setFlag(_Flag.ItemIsMovable, False)

    def handle_moved(self) -> None:
        self.setLine(QLineF(self.h1.pos(), self.h2.pos()))
        self._refresh_label()
        self.host.line_moving(self)

    def handle_released(self) -> None:
        old, new = self._drag_start, self.points()
        self._drag_start = None
        self.setFlag(_Flag.ItemIsMovable, True)
        if old is not None and old != new:
            self.host.line_edited(self, old, new)

    def itemChange(self, change, value):
        if change == _Change.ItemPositionChange and self.kind == "measure" and self.scene() is not None:
            rect = self.scene().sceneRect()
            line = self.line()
            min_x, max_x = sorted((line.x1(), line.x2()))
            min_y, max_y = sorted((line.y1(), line.y2()))
            return QPointF(
                min(max(value.x(), rect.left() - min_x), rect.right() - max_x),
                min(max(value.y(), rect.top() - min_y), rect.bottom() - max_y),
            )
        if change == _Change.ItemSelectedHasChanged and self.kind == "measure" and hasattr(self, "h1"):
            self.h1.setVisible(bool(value))
            self.h2.setVisible(bool(value))
        return super().itemChange(change, value)

    def mousePressEvent(self, event) -> None:
        self._drag_start = self.points()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        old, new = self._drag_start, self.points()
        self._drag_start = None
        if old is not None and old != new:
            label_position = self.label.mapToScene(QPointF(0, 0))
            self.setPos(0, 0)
            self.label.setPos(label_position)
            self.label_moved(label_position)
            self.host.line_edited(self, old, new)


class ScaleBarItem(QGraphicsItem):
    """Scale bar with text, placed in a corner of the image."""

    def __init__(self) -> None:
        super().__init__()
        self._rect = QRectF()
        self._text = ""
        self._bar_px = 0.0
        self._thick = 4.0
        self._pad = 6.0
        self._font = _bold_font(12)
        self._text_h = 0.0
        self._content_w = 0.0
        self._color = QColor("white")
        self.setZValue(50)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setVisible(False)

    def configure(self, width: int, height: int, display: DisplaySettings, cal: Calibration | None) -> None:
        sb = display.scale_bar
        if not sb.visible or cal is None or width <= 0 or height <= 0:
            self.setVisible(False)
            return
        length = sb.fixed_length or nice_length(0.2 * width / cal.pixels_per_unit)
        if length <= 0:
            self.setVisible(False)
            return
        self.prepareGeometryChange()
        font_px = display.effective_font_size(height)
        self._font = _bold_font(font_px)
        self._color = QColor(sb.color)
        self._bar_px = length * cal.pixels_per_unit
        self._thick = sb.thickness or max(3.0, height / 250)
        self._pad = font_px * 0.5
        self._text = f"{length:g} {UNIT}" if sb.show_text else ""
        metrics = QFontMetricsF(self._font)
        text_w = metrics.horizontalAdvance(self._text) if self._text else 0.0
        self._text_h = metrics.height() if self._text else 0.0
        self._content_w = max(self._bar_px, text_w)
        content_h = self._thick + (self._text_h + self._pad * 0.5 if self._text else 0.0)
        self._rect = QRectF(0, 0, self._content_w + 2 * self._pad, content_h + 2 * self._pad)
        margin = max(font_px, 0.02 * min(width, height))
        x = margin if "left" in sb.position else width - margin - self._rect.width()
        y = margin if "top" in sb.position else height - margin - self._rect.height()
        self.setPos(max(0.0, x), max(0.0, y))
        self.setVisible(True)
        self.update()

    @property
    def bar_length_px(self) -> float:
        return self._bar_px

    @property
    def text(self) -> str:
        return self._text

    def boundingRect(self) -> QRectF:
        return self._rect

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(contrast_color(self._color, 140))
        painter.drawRoundedRect(self._rect, self._pad, self._pad)
        y = self._pad
        if self._text:
            painter.setFont(self._font)
            painter.setPen(self._color)
            text_rect = QRectF(self._pad, y, self._content_w, self._text_h)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self._text)
            y += self._text_h + self._pad * 0.5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        x = self._pad + (self._content_w - self._bar_px) / 2
        painter.drawRect(QRectF(x, y, self._bar_px, self._thick))


class SummaryItem(QGraphicsItem):
    """Movable measurement summary overlay stored in image coordinates."""

    def __init__(self, host) -> None:
        super().__init__()
        self.host = host
        self._text = ""
        self._font = _bold_font(12)
        self._rect = QRectF()
        self._pad = 6.0
        self._color = QColor("white")
        self._drag_start: QPointF | None = None
        self.setZValue(55)
        self.setFlags(_Flag.ItemIsMovable | _Flag.ItemSendsGeometryChanges)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setVisible(False)

    def configure(self, text: str, color: QColor, font_px: float, image_width: int) -> None:
        self.prepareGeometryChange()
        self._text, self._color = text, color
        self._font = _bold_font(font_px)
        self._pad = max(4.0, font_px * 0.5)
        max_width = max(1.0, image_width * 0.7 - 2 * self._pad)
        metrics = QFontMetricsF(self._font)
        flags = int(Qt.TextFlag.TextWordWrap)
        text_rect = metrics.boundingRect(QRectF(0, 0, max_width, 100000), flags, text)
        self._rect = QRectF(
            0,
            0,
            min(max_width, text_rect.width()) + 2 * self._pad,
            text_rect.height() + 2 * self._pad,
        )
        self.update()

    def boundingRect(self) -> QRectF:
        return self._rect

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(contrast_color(self._color, 190))
        painter.drawRoundedRect(self._rect, self._pad, self._pad)
        painter.setFont(self._font)
        painter.setPen(self._color)
        painter.drawText(
            self._rect.adjusted(self._pad, self._pad, -self._pad, -self._pad),
            int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft),
            self._text,
        )

    def itemChange(self, change, value):
        if change == _Change.ItemPositionChange and self.scene() is not None:
            rect = self.scene().sceneRect()
            return QPointF(
                min(max(value.x(), rect.left()), max(rect.left(), rect.right() - self._rect.width())),
                min(max(value.y(), rect.top()), max(rect.top(), rect.bottom() - self._rect.height())),
            )
        return super().itemChange(change, value)

    def mousePressEvent(self, event) -> None:
        self._drag_start = self.pos()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self._drag_start is not None and self._drag_start != self.pos():
            self.host.summary_moved(self.pos())
        self._drag_start = None
