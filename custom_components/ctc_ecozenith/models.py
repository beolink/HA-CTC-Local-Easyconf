"""What CTC's data sheets say of a heat pump, by the model the controller names.

model_data.py is the register: every outdoor unit and cooling module with its
refrigerant, its kind of compressor and the operating points CTC publishes.
This module reads it, for three uses.

**The refrigerant.** The circuit's pressures stand for temperatures only once
the refrigerant is known (refrigerant.py). The display names it at the first
harvest with the compressor running; the register names it from the first
moment, and what the display then says is held against it.

**Whether the compressor is of fixed speed**, which is what a line of power
against condensing temperature can describe (power_model.py).

**What a compressor of fixed speed draws** (:func:`datasheet_line`), as a
height to start from before the house's meter has taught the integration
better, and for a house with no meter at all. It is a start and not a
measurement: against PT's EcoAir 420, whose power the house's meter showed to
be 5.7 kW at a condensing temperature of 55 °C, the data sheet's line reads
5.1 kW, a tenth low, with the same slope. The data sheet is a new heat pump in
a test room; the meter is this one, with its fan and its charge pump, as it
runs.

The points of the inverter series are not used for power. They are given as
max, nominal and min without the compressor speed each was measured at, and a
heat pump with an inverter says what it draws itself, in the display's row
Inverter Motoreffekt.

Free of Home Assistant imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from .model_data import MODELS, THIRD_PARTY
from .power_model import DEFAULT_SLOPE, REFERENCE, SLOPE_BOUNDS

FIXED = "fixed"
INVERTER = "inverter"

#: How far above the flow temperature the refrigerant condenses, in degrees:
#: the points are named by the flow, the line is against the condensing
#: temperature. PT's EcoAir 420 condensed 5 to 6 degrees above its water out.
APPROACH = 5.0
#: The source temperature the line is read at: the middle of each scale, which
#: every series but the oldest has points for. The EcoAir 105 to 111 are given
#: at 8 °C, and the points nearest the reference are the ones read.
_REFERENCE_SOURCE = {"air": 7.0, "brine": 0.0}
_POINT = re.compile(r"^([AB])(-?\d+)/W(\d+)$")
_CODE = re.compile(r"^(EA|EP)\d{3}M?$")


@dataclass(frozen=True)
class Line:
    """A compressor of fixed speed's power by the data sheet: kW at the reference, and the slope."""

    level: float
    slope: float
    #: Whether any point the line rests on is from a document that is not CTC's own.
    third_party: bool = False


def code_of(model: Any) -> str | None:
    """The register's code for what the controller names the heat pump, or None.

    The controller writes EA420 or EP412, sometimes in lower case or with
    spaces around it; anything else is no code.
    """
    if not isinstance(model, str):
        return None
    cleaned = model.strip().upper().replace(" ", "")
    return cleaned if _CODE.match(cleaned) else None


def variants(model: Any) -> list[dict[str, Any]]:
    """Every entry of the register for a model: one, or one for each supply it exists on."""
    code = code_of(model)
    if code is None:
        return []
    if code in MODELS:
        return [MODELS[code]]
    return [entry for key, entry in MODELS.items() if key.startswith(code + "@")]


def _agreed(model: Any, field: str) -> Any:
    """What every variant of a model says of ``field``, or None where they differ or none does."""
    found = {entry.get(field) for entry in variants(model)}
    return found.pop() if len(found) == 1 else None


def refrigerant_of(model: Any) -> str | None:
    """The refrigerant CTC's documents give the model, or None where it depends on the supply."""
    return _agreed(model, "refrigerant")


def compressor_of(model: Any) -> str | None:
    """FIXED or INVERTER by the register, or None for a model it does not hold."""
    return _agreed(model, "compressor")


def _parse(point: str) -> tuple[str, float, float] | None:
    found = _POINT.match(point)
    if found is None:
        return None
    return found.group(1), float(found.group(2)), float(found.group(3))


def _own_line(entry: dict[str, Any]) -> Line | None:
    """The line through one entry's points at the reference source, or None without any."""
    wanted = _REFERENCE_SOURCE.get(entry.get("kind", ""))
    with_power = [
        (parsed, power, origin)
        for name, _mode, _rps, _heat, power, _cop, origin in entry.get("points", ())
        if (parsed := _parse(name)) is not None and power is not None
    ]
    if wanted is None or not with_power:
        return None
    source = min((parsed[1] for parsed, _power, _origin in with_power),
                 key=lambda temperature: abs(temperature - wanted))
    readings: dict[float, tuple[float, bool]] = {}
    for parsed, power, origin in with_power:
        if parsed[1] != source:
            continue
        condensing = parsed[2] + APPROACH
        # CTC's own figure for a temperature before another document's.
        if condensing not in readings or readings[condensing][1]:
            readings[condensing] = (power, origin in THIRD_PARTY)
    if not readings:
        return None
    third = any(other for _power, other in readings.values())
    if len(readings) == 1:
        ((condensing, (power, _)),) = readings.items()
        return Line(power / (1 + DEFAULT_SLOPE * (condensing - REFERENCE)), DEFAULT_SLOPE, third)
    # The least squares line through the points, read at the reference.
    count = len(readings)
    mean_t = sum(readings) / count
    mean_p = sum(power for power, _ in readings.values()) / count
    spread = sum((t - mean_t) ** 2 for t in readings)
    per_degree = sum((t - mean_t) * (p - mean_p) for t, (p, _) in readings.items()) / spread
    level = mean_p + per_degree * (REFERENCE - mean_t)
    if level <= 0:
        return None
    low, high = SLOPE_BOUNDS
    return Line(level, min(high, max(low, per_degree / level)), third)


def datasheet_line(model: Any) -> Line | None:
    """What a compressor of fixed speed draws by its data sheet, or None.

    None for a model the register does not hold, for one with an inverter,
    and for one whose documents give no input power. A unit of two cooling
    modules is the sum of its modules' lines.
    """
    if compressor_of(model) != FIXED:
        return None
    entries = variants(model)
    if len(entries) != 1:
        return None
    (entry,) = entries
    modules = entry.get("modules")
    if not modules:
        return _own_line(entry)
    lines = [_own_line(MODELS[module]) for module in modules if module in MODELS]
    if len(lines) != len(modules) or any(line is None for line in lines):
        return None
    level = sum(line.level for line in lines)
    slope = sum(line.level * line.slope for line in lines) / level
    return Line(level, slope, any(line.third_party for line in lines))


def section(model: Any) -> dict[str, Any] | None:
    """What the register says of a model, for the diagnostics; None for one it does not hold."""
    entries = variants(model)
    if not entries:
        return None
    line = datasheet_line(model)
    return {
        "code": code_of(model),
        "names": [entry["name"] for entry in entries],
        "compressor": compressor_of(model),
        "refrigerant": refrigerant_of(model),
        "datasheet_power_at_reference_kw": None if line is None else round(line.level, 2),
        "datasheet_slope_percent_per_degree": None if line is None else round(line.slope * 100, 2),
    }
