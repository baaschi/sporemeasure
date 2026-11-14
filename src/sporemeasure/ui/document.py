from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage, QUndoCommand, QUndoStack

from ..models import UNIT, Calibration, DisplaySettings, Measurement, Session

Point = tuple[float, float]


class _Add(QUndoCommand):
    def __init__(self, doc: "Document", m: Measurement) -> None:
        super().__init__(f"Add line #{m.id}")
        self.doc, self.m = doc, m

    def redo(self) -> None:
        self.doc._insert(self.m)

    def undo(self) -> None:
        self.doc._remove(self.m.id)


class _Remove(QUndoCommand):
    def __init__(self, doc: "Document", m: Measurement, index: int) -> None:
        super().__init__(f"Delete line #{m.id}")
        self.doc, self.m, self.index = doc, m, index

    def redo(self) -> None:
        self.doc._remove(self.m.id)

    def undo(self) -> None:
        self.doc._insert(self.m, self.index)


class _SetFields(QUndoCommand):
    def __init__(self, doc: "Document", mid: int, old: dict, new: dict, text: str) -> None:
        super().__init__(text)
        self.doc, self.mid, self.old, self.new = doc, mid, old, new

    def redo(self) -> None:
        self.doc._apply(self.mid, self.new)

    def undo(self) -> None:
        self.doc._apply(self.mid, self.old)


class Document(QObject):
    """Holds the session (image, calibration, measurements, display settings)
    and is the only thing that modifies it. Everything the user can undo goes
    through the undo stack."""

    imageChanged = Signal()
    calibrationChanged = Signal()
    displayChanged = Signal()
    measurementAdded = Signal(object)
    measurementRemoved = Signal(int)
    measurementChanged = Signal(int)
    measurementsReset = Signal()
    modifiedChanged = Signal(bool)

    def __init__(self, display: DisplaySettings | None = None) -> None:
        super().__init__()
        self.session = Session(display=display or DisplaySettings())
        self.image = QImage()
        self.undo_stack = QUndoStack(self)
        self.undo_stack.cleanChanged.connect(self._on_clean_changed)

    def _on_clean_changed(self, clean: bool) -> None:
        self.modifiedChanged.emit(not clean)

    # ---- state ----
    @property
    def has_image(self) -> bool:
        return not self.image.isNull()

    def is_modified(self) -> bool:
        return not self.undo_stack.isClean()

    def mark_saved(self) -> None:
        self.undo_stack.setClean()

    def format_length(self, px: float) -> str:
        cal = self.session.calibration
        if cal is None:
            return f"{px:.1f} px"
        return f"{cal.px_to_unit(px):.{self.session.display.decimals}f} {UNIT}"

    def calibration_matches_image(self) -> bool:
        cal = self.session.calibration
        if cal is None or not self.has_image:
            return True
        return cal.matches_image(self.image.width(), self.image.height())

    # ---- image / session ----
    def set_image(self, image: QImage, path: str | None) -> None:
        """Open a new image. The calibration is kept; measurements are cleared."""
        s = self.session
        s.image_path = path
        s.image_hint = Path(path).name if path else ""
        s.image_size = (image.width(), image.height())
        s.measurements = []
        s.next_id = 1
        self.image = image
        self.undo_stack.clear()
        self.imageChanged.emit()
        self.measurementsReset.emit()

    def load_session(self, session: Session, image: QImage) -> None:
        session.image_size = (image.width(), image.height())
        self.session = session
        self.image = image
        self.undo_stack.clear()
        self.imageChanged.emit()
        self.measurementsReset.emit()
        self.calibrationChanged.emit()
        self.displayChanged.emit()

    def set_calibration(self, calibration: Calibration | None) -> None:
        self.session.calibration = calibration
        self.calibrationChanged.emit()

    def set_display(self, display: DisplaySettings) -> None:
        self.session.display = display
        self.displayChanged.emit()

    def update_display(self, **changes) -> None:
        self.set_display(replace(self.session.display, **changes))

    # ---- measurement operations (undoable) ----
    def add_line(self, p1: Point, p2: Point) -> Measurement:
        m = Measurement(id=self.session.allocate_id(), p1=p1, p2=p2)
        self.undo_stack.push(_Add(self, m))
        return m

    def remove_lines(self, ids) -> None:
        ids = set(ids)
        found = [(i, m) for i, m in enumerate(self.session.measurements) if m.id in ids]
        if not found:
            return
        removed_pair_ids = {m.pair_id for _, m in found if m.pair_id is not None}
        remaining_pairs = [
            m for m in self.session.measurements if m.id not in ids and m.pair_id in removed_pair_ids
        ]
        self.undo_stack.beginMacro("Delete lines" if len(found) > 1 else f"Delete line #{found[0][1].id}")
        for m in remaining_pairs:
            self.undo_stack.push(
                _SetFields(
                    self,
                    m.id,
                    {"pair_id": m.pair_id, "pair_role": m.pair_role},
                    {"pair_id": None, "pair_role": None},
                    f"Unpair line #{m.id}",
                )
            )
        for index, m in reversed(found):
            self.undo_stack.push(_Remove(self, m, index))
        self.undo_stack.endMacro()

    def move_line(self, mid: int, p1: Point, p2: Point) -> None:
        m = self.session.find(mid)
        if m is None or (m.p1, m.p2) == (p1, p2):
            return
        self.undo_stack.push(
            _SetFields(self, mid, {"p1": m.p1, "p2": m.p2}, {"p1": p1, "p2": p2}, f"Move line #{mid}")
        )

    def pair_measurements(self, length_id: int, width_id: int) -> None:
        if length_id == width_id:
            return
        length, width = self.session.find(length_id), self.session.find(width_id)
        if length is None or width is None:
            return
        old_pair_ids = {m.pair_id for m in (length, width) if m.pair_id is not None}
        affected = [
            m for m in self.session.measurements
            if m.id in (length_id, width_id) or m.pair_id in old_pair_ids
        ]
        assignments = {
            length_id: {"pair_id": length_id, "pair_role": "length"},
            width_id: {"pair_id": length_id, "pair_role": "width"},
        }
        changes = []
        for m in affected:
            new = assignments.get(m.id, {"pair_id": None, "pair_role": None})
            old = {key: getattr(m, key) for key in new}
            if old != new:
                changes.append((m.id, old, new))
        if not changes:
            return
        self.undo_stack.beginMacro(f"Pair lines #{length_id} and #{width_id}")
        for mid, old, new in changes:
            self.undo_stack.push(_SetFields(self, mid, old, new, f"Pair line #{mid}"))
        self.undo_stack.endMacro()

    def unpair_measurements(self, ids) -> None:
        ids = set(ids)
        pair_ids = {
            m.pair_id for m in self.session.measurements
            if m.id in ids and m.pair_id is not None
        }
        affected = [
            m for m in self.session.measurements
            if m.id in ids or m.pair_id in pair_ids
        ]
        changes = [
            m for m in affected if m.pair_id is not None or m.pair_role is not None
        ]
        if not changes:
            return
        self.undo_stack.beginMacro("Unpair measurements")
        for m in changes:
            old = {"pair_id": m.pair_id, "pair_role": m.pair_role}
            self.undo_stack.push(
                _SetFields(
                    self,
                    m.id,
                    old,
                    {"pair_id": None, "pair_role": None},
                    f"Unpair line #{m.id}",
                )
            )
        self.undo_stack.endMacro()

    def set_note(self, mid: int, note: str) -> None:
        self._set_field(mid, "note", note, f"Edit note #{mid}")

    def set_label_visible(self, ids, visible: bool) -> None:
        self._set_many(ids, "label_visible", visible, "Toggle labels")

    def set_label_background_color(self, ids, color: str | None) -> None:
        self._set_many(ids, "label_background_color", color, "Change label background")

    def set_label_position(self, mid: int, position: Point | None) -> None:
        self._set_field(mid, "label_position", position, f"Move label #{mid}")

    def set_line_color(self, ids, color: str | None) -> None:
        """Give specific lines their own color (None = back to the default)."""
        self._set_many(ids, "color", color, "Change line color")

    def set_default_line_color(self, color: str) -> None:
        """Change the color of all lines: set the default and drop overrides."""
        overridden = [m.id for m in self.session.measurements if m.color is not None]
        self._set_many(overridden, "color", None, "Change line color")
        self.update_display(line_color=color)

    def _set_field(self, mid: int, name: str, value, text: str) -> None:
        m = self.session.find(mid)
        if m is None or getattr(m, name) == value:
            return
        self.undo_stack.push(_SetFields(self, mid, {name: getattr(m, name)}, {name: value}, text))

    def _set_many(self, ids, name: str, value, text: str) -> None:
        targets = [m for m in self.session.measurements if m.id in set(ids) and getattr(m, name) != value]
        if not targets:
            return
        self.undo_stack.beginMacro(text)
        for m in targets:
            self.undo_stack.push(_SetFields(self, m.id, {name: getattr(m, name)}, {name: value}, text))
        self.undo_stack.endMacro()

    # ---- internals used by the undo commands ----
    def _insert(self, m: Measurement, index: int | None = None) -> None:
        if index is None:
            self.session.measurements.append(m)
        else:
            self.session.measurements.insert(index, m)
        self.measurementAdded.emit(m)

    def _remove(self, mid: int) -> None:
        m = self.session.find(mid)
        if m is not None:
            self.session.measurements.remove(m)
            self.measurementRemoved.emit(mid)

    def _apply(self, mid: int, values: dict) -> None:
        m = self.session.find(mid)
        if m is None:
            return
        for key, value in values.items():
            setattr(m, key, value)
        self.measurementChanged.emit(mid)
