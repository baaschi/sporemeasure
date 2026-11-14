import pytest

from sporemeasure.models import Calibration, DisplaySettings, Measurement, Session
from sporemeasure.util.scalebar_math import nice_length


def test_calibration_math():
    cal = Calibration.from_reference("400X", 100.0, 400.0, 800, 600)
    assert cal.pixels_per_unit == pytest.approx(4.0)
    assert cal.px_to_unit(10) == pytest.approx(2.5)
    assert cal.unit_to_px(2.5) == pytest.approx(10)


def test_calibration_rejects_bad_values():
    with pytest.raises(ValueError):
        Calibration.from_reference("x", 0, 10, 1, 1)
    with pytest.raises(ValueError):
        Calibration.from_reference("x", 10, 0, 1, 1)
    with pytest.raises(ValueError):
        Calibration(name="x", pixels_per_unit=-1)


def test_calibration_matches_image():
    cal = Calibration.from_reference("a", 10, 10, 800, 600)
    assert cal.matches_image(800, 600)
    assert not cal.matches_image(1600, 1200)
    assert Calibration(name="b", pixels_per_unit=1.0).matches_image(5, 5)  # size unknown


def test_calibration_dict_roundtrip_ignores_unknown_keys():
    cal = Calibration.from_reference("a", 10, 40, 800, 600, notes="n")
    data = cal.to_dict() | {"future_field": 1}
    assert Calibration.from_dict(data) == cal


def test_measurement_length_and_roundtrip():
    m = Measurement(
        id=3,
        p1=(0, 0),
        p2=(3, 4),
        color="#00ff00",
        label_background_color="#ffff00",
        label_position=(120.5, 80.0),
        note="spore",
        pair_id=3,
        pair_role="length",
    )
    assert m.length_px == pytest.approx(5.0)
    assert Measurement.from_dict(m.to_dict()) == m


def test_session_q_value_uses_paired_length_and_width():
    length = Measurement(id=1, p1=(0, 0), p2=(100, 0), pair_id=1, pair_role="length")
    width = Measurement(id=2, p1=(0, 0), p2=(0, 50), pair_id=1, pair_role="width")
    session = Session(measurements=[length, width])
    assert session.q_value(length) == pytest.approx(2.0)
    assert session.q_value(width) is None


def test_session_length_unit_needs_calibration():
    s = Session()
    m = Measurement(id=1, p1=(0, 0), p2=(0, 40))
    assert s.length_unit(m) is None
    s.calibration = Calibration.from_reference("a", 10, 40, 1, 1)
    assert s.length_unit(m) == pytest.approx(10.0)


def test_session_ids_are_monotonic():
    s = Session()
    assert [s.allocate_id() for _ in range(3)] == [1, 2, 3]


def test_display_defaults_scale_with_image():
    d = DisplaySettings()
    assert d.label_background_color is None
    assert d.effective_font_size(3000) == 60
    assert d.effective_font_size(100) == 10  # lower bound
    assert d.effective_line_width(3500) == pytest.approx(7.0)
    assert DisplaySettings(font_size=24).effective_font_size(3000) == 24


def test_display_summary_settings_roundtrip():
    d = DisplaySettings.from_dict(
        {"summary_visible": True, "summary_position": [120.5, 80]}
    )

    assert d.summary_visible
    assert d.summary_position == (120.5, 80.0)
    assert DisplaySettings.from_dict({"summary_position": ["bad"]}).summary_position == (20.0, 20.0)


def test_display_from_dict_tolerates_garbage():
    d = DisplaySettings.from_dict({"line_color": "#123456", "nope": 1, "scale_bar": {"position": "middle"}})
    assert d.line_color == "#123456"
    assert d.scale_bar.position == "bottom-right"


@pytest.mark.parametrize(
    "target,expected",
    [(40, 20), (50, 50), (99, 50), (100, 100), (7, 5), (3, 2), (1.2, 1), (0.34, 0.2), (0.05, 0.05), (1234, 1000)],
)
def test_nice_length(target, expected):
    assert nice_length(target) == pytest.approx(expected)


def test_nice_length_degenerate():
    assert nice_length(0) == 0
    assert nice_length(-5) == 0
    assert nice_length(float("nan")) == 0
