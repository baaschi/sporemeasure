import csv

import pytest

from sporemeasure.export.csv_export import export_csv
from sporemeasure.models import Calibration, Measurement, Session
from sporemeasure.storage.calibration_store import CalibrationStore
from sporemeasure.storage.paths import config_dir
from sporemeasure.storage.session_io import load_session, save_session
from sporemeasure.storage.settings_store import SettingsStore


def test_config_dir_preserves_linux_xdg_location(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    assert config_dir() == tmp_path / "sporemeasure"


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_config_dir_uses_qt_location_on_non_linux(platform, tmp_path, monkeypatch):
    monkeypatch.setattr("sporemeasure.storage.paths.sys.platform", platform)
    monkeypatch.setattr(
        "sporemeasure.storage.paths.QStandardPaths.writableLocation",
        lambda _: str(tmp_path),
    )

    assert config_dir() == tmp_path


def test_calibration_store_persists(tmp_path):
    path = tmp_path / "cal.json"
    store = CalibrationStore(path)
    a = Calibration.from_reference("200X", 100, 200, 800, 600)
    b = Calibration.from_reference("400X", 100, 400, 800, 600)
    store.add(a)
    store.add(b)

    reloaded = CalibrationStore(path)
    assert [c.name for c in reloaded.all()] == ["200X", "400X"]
    assert reloaded.find_by_name(" 400x ").id == b.id  # case/space insensitive

    reloaded.update(b.copy(name="400X oil"))
    reloaded.remove(a.id)
    final = CalibrationStore(path)
    assert [c.name for c in final.all()] == ["400X oil"]


def test_calibration_store_survives_corrupt_file(tmp_path):
    path = tmp_path / "cal.json"
    path.write_text("{ not json", encoding="utf-8")
    store = CalibrationStore(path)
    assert store.all() == []
    assert (tmp_path / "cal.json.corrupt").exists()
    store.add(Calibration.from_reference("a", 1, 1, 1, 1))
    assert len(CalibrationStore(path).all()) == 1


def test_calibration_store_skips_bad_entries(tmp_path):
    path = tmp_path / "cal.json"
    path.write_text('{"calibrations": [{"name": "bad"}, {"name": "ok", "pixels_per_unit": 2.0}]}', encoding="utf-8")
    assert [c.name for c in CalibrationStore(path).all()] == ["ok"]


def test_settings_roundtrip(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    d = store.display()
    d.line_color = "#00ff00"
    d.label_background_color = "#ffff00"
    d.font_size = 33
    store.set_display(d)
    d.summary_visible = True
    d.summary_position = (124.5, 96.0)
    store.set_display(d)
    store.last_calibration_id = "abc"
    store.save()
    again = SettingsStore(tmp_path / "s.json")
    assert again.display().line_color == "#00ff00"
    assert again.display().label_background_color == "#ffff00"
    assert again.display().font_size == 33
    assert again.display().summary_visible
    assert again.display().summary_position == (124.5, 96.0)
    assert again.last_calibration_id == "abc"


def test_session_roundtrip_uses_relative_image_path(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    image = folder / "sample.jpg"
    image.write_bytes(b"x")
    session = Session(
        image_path=str(image),
        image_size=(800, 600),
        calibration=Calibration.from_reference("400X", 100, 400, 800, 600),
        measurements=[
            Measurement(
                id=1,
                p1=(1, 2),
                p2=(3, 4),
                note="a",
                label_background_color="#00ff00",
                label_position=(123.5, 45.0),
            ),
            Measurement(id=5, p1=(0, 0), p2=(0, 9)),
        ],
        next_id=6,
    )
    session.display.line_color = "#abcdef"
    session.display.summary_visible = True
    session.display.summary_position = (123.5, 45.0)
    save_session(session, folder / "sample.sporemeasure.json")

    # moving the whole folder keeps the relative link working
    moved = tmp_path / "moved"
    folder.rename(moved)
    loaded = load_session(moved / "sample.sporemeasure.json")
    assert loaded.image_path == str((moved / "sample.jpg").resolve())
    assert loaded.calibration.name == "400X"
    assert [m.id for m in loaded.measurements] == [1, 5]
    assert loaded.measurements[0].label_background_color == "#00ff00"
    assert loaded.measurements[0].label_position == (123.5, 45.0)
    assert loaded.next_id == 6
    assert loaded.display.line_color == "#abcdef"
    assert loaded.display.summary_visible
    assert loaded.display.summary_position == (123.5, 45.0)


def test_session_with_missing_image_reports_hint(tmp_path):
    session = Session(image_path=str(tmp_path / "gone.jpg"), image_size=(10, 10))
    save_session(session, tmp_path / "s.sporemeasure.json")
    loaded = load_session(tmp_path / "s.sporemeasure.json")
    assert loaded.image_path is None
    assert loaded.image_hint == "gone.jpg"


def test_csv_export(tmp_path):
    session = Session(
        image_path=str(tmp_path / "img.jpg"),
        calibration=Calibration.from_reference("400X", 100, 400, 800, 600),
        measurements=[Measurement(id=1, p1=(0, 0), p2=(0, 40), note="oval, small")],
    )
    out = tmp_path / "out.csv"
    export_csv(out, session)
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert rows[0]["image"] == "img.jpg"
    assert rows[0]["length_px"] == "40.000"
    assert rows[0]["length_um"] == "10.0000"
    assert rows[0]["calibration"] == "400X"
    assert rows[0]["note"] == "oval, small"


def test_csv_export_without_calibration_leaves_um_empty(tmp_path):
    session = Session(measurements=[Measurement(id=1, p1=(0, 0), p2=(0, 40))])
    export_csv(tmp_path / "o.csv", session)
    rows = list(csv.DictReader((tmp_path / "o.csv").open(encoding="utf-8")))
    assert rows[0]["length_um"] == ""


def test_csv_export_includes_pair_and_q(tmp_path):
    session = Session(
        measurements=[
            Measurement(id=1, p1=(0, 0), p2=(100, 0), pair_id=1, pair_role="length"),
            Measurement(id=2, p1=(0, 0), p2=(0, 50), pair_id=1, pair_role="width"),
        ]
    )
    export_csv(tmp_path / "paired.csv", session)
    rows = list(csv.DictReader((tmp_path / "paired.csv").open(encoding="utf-8")))
    assert rows[0]["pair_id"] == "1" and rows[0]["pair_role"] == "length"
    assert rows[0]["q"] == "2.0000"
    assert rows[1]["pair_role"] == "width" and rows[1]["q"] == ""
