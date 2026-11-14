from __future__ import annotations

import statistics

from ..models import UNIT, Measurement, Session


def measurement_summary(session: Session) -> str:
    measurements = session.measurements
    decimals = session.display.decimals
    pairs: dict[int, dict[str | None, Measurement]] = {}
    for measurement in measurements:
        if measurement.pair_id is not None:
            pairs.setdefault(measurement.pair_id, {})[measurement.pair_role] = measurement

    if pairs:
        complete_pairs: list[tuple[Measurement, Measurement]] = []
        for pair in pairs.values():
            length, width = pair.get("length"), pair.get("width")
            if length is not None and width is not None:
                complete_pairs.append((length, width))
        if not complete_pairs:
            return "No complete length/width pairs."

        calibration = session.calibration
        if calibration is None:
            dimensions = [
                (length.length_px, width.length_px) for length, width in complete_pairs
            ]
            unit = "px"
        else:
            dimensions = [
                (
                    calibration.px_to_unit(length.length_px),
                    calibration.px_to_unit(width.length_px),
                )
                for length, width in complete_pairs
            ]
            unit = UNIT
        lengths, widths = zip(*dimensions)

        def fmt(value: float) -> str:
            return f"{value:.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:.0f}"

        notation = (
            f"Basic Notation: {fmt(min(lengths))}–{fmt(max(lengths))} × "
            f"{fmt(min(widths))}–{fmt(max(widths))} {unit}"
        )
        average = (
            f"Average size: {fmt(statistics.fmean(lengths))} × "
            f"{fmt(statistics.fmean(widths))} {unit}"
        )
        q_values = [
            value
            for length, _ in complete_pairs
            if (value := session.q_value(length)) is not None
        ]
        average_q = (
            f"Average Q: {statistics.fmean(q_values):.2f}"
            if q_values
            else "Average Q: unavailable"
        )
        text = f"{notation}\n{average}\n{average_q}"
        return text if calibration is not None else text + "\n(no calibration: dimensions in pixels)"

    if not measurements:
        return "No measurements yet."
    calibration = session.calibration
    calibrated = calibration is not None
    unit = UNIT if calibrated else "px"
    values = [
        calibration.px_to_unit(measurement.length_px) if calibration else measurement.length_px
        for measurement in measurements
    ]
    decimals_for_values = decimals if calibrated else 1
    parts = [
        f"n = {len(values)}",
        f"mean {statistics.fmean(values):.{decimals_for_values}f} {unit}",
    ]
    if len(values) > 1:
        parts.append(f"SD {statistics.stdev(values):.{decimals_for_values}f}")
    parts.extend(
        [
            f"min {min(values):.{decimals_for_values}f}",
            f"max {max(values):.{decimals_for_values}f}",
        ]
    )
    text = " · ".join(parts)
    return text if calibrated else text + "  (no calibration: values in pixels)"
