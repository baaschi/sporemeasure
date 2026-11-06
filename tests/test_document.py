from sporemeasure.models import Calibration
from sporemeasure.ui.document import Document


def make_doc(qapp):
    doc = Document()
    return doc


def test_add_undo_redo(qapp):
    doc = make_doc(qapp)
    events = []
    doc.measurementAdded.connect(lambda m: events.append(("add", m.id)))
    doc.measurementRemoved.connect(lambda i: events.append(("rm", i)))
    m = doc.add_line((0, 0), (3, 4))
    assert doc.session.measurements == [m]
    assert doc.is_modified()
    doc.undo_stack.undo()
    assert doc.session.measurements == []
    doc.undo_stack.redo()
    assert doc.session.measurements == [m]
    assert events == [("add", 1), ("rm", 1), ("add", 1)]


def test_remove_many_and_undo_restores_order(qapp):
    doc = make_doc(qapp)
    lines = [doc.add_line((0, 0), (i + 1, 0)) for i in range(5)]
    doc.remove_lines([lines[1].id, lines[3].id])
    assert [m.id for m in doc.session.measurements] == [1, 3, 5]
    doc.undo_stack.undo()  # one undo restores both
    assert [m.id for m in doc.session.measurements] == [1, 2, 3, 4, 5]


def test_ids_are_not_reused_after_delete(qapp):
    doc = make_doc(qapp)
    a = doc.add_line((0, 0), (1, 1))
    doc.remove_lines([a.id])
    b = doc.add_line((0, 0), (1, 1))
    assert b.id == a.id + 1


def test_move_line_is_undoable(qapp):
    doc = make_doc(qapp)
    m = doc.add_line((0, 0), (10, 0))
    doc.move_line(m.id, (0, 0), (20, 0))
    assert m.length_px == 20
    doc.undo_stack.undo()
    assert m.length_px == 10


def test_move_to_same_position_pushes_nothing(qapp):
    doc = make_doc(qapp)
    m = doc.add_line((0, 0), (10, 0))
    count = doc.undo_stack.count()
    doc.move_line(m.id, (0, 0), (10, 0))
    assert doc.undo_stack.count() == count


def test_colors_default_and_override(qapp):
    doc = make_doc(qapp)
    a, b = doc.add_line((0, 0), (1, 0)), doc.add_line((0, 0), (2, 0))
    doc.set_line_color([a.id], "#00ff00")
    assert a.color == "#00ff00" and b.color is None
    doc.set_default_line_color("#0000ff")  # clears overrides, changes default
    assert a.color is None and b.color is None
    assert doc.session.display.line_color == "#0000ff"


def test_label_toggle_and_note(qapp):
    doc = make_doc(qapp)
    m = doc.add_line((0, 0), (1, 0))
    doc.set_label_visible([m.id], False)
    doc.set_note(m.id, "hello")
    assert m.label_visible is False and m.note == "hello"
    doc.undo_stack.undo()
    doc.undo_stack.undo()
    assert m.label_visible is True and m.note == ""


def test_format_length(qapp):
    doc = make_doc(qapp)
    assert doc.format_length(12.34) == "12.3 px"
    doc.set_calibration(Calibration.from_reference("a", 10, 40, 1, 1))
    assert doc.format_length(40) == "10.00 µm"
    doc.update_display(decimals=1)
    assert doc.format_length(40) == "10.0 µm"
