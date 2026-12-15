"""Which refrigerant a heat pump holds, and the temperature its pressures stand for.

The controller reads the two pressures of the refrigerant circuit all the time,
Modbus 62067 and 62077, in bar above the air's pressure. A pressure in a circuit
at work is a temperature: the one the refrigerant condenses at on the warm side
and evaporates at on the cold. Which temperature depends on the refrigerant, and
CTC's heat pumps hold different ones: an EcoAir 420 holds R407C and an EcoAir
720M propane, R290, where the same 17.3 bar is 46.7 °C in the one and 53.1 °C in
the other.

No register says which. The display does, without a word: its heat pump page
prints each side as a pair, "Förångning °C/bar" and "Kondensering °C/bar", the
temperature its own controller worked out beside the pressure it worked it out
from. A pair that only one refrigerant's curve passes through names the
refrigerant (:func:`identify`), and from then on the Modbus pressures can be
read as temperatures at every poll (:func:`dew_temperature`), where the display
is read every half hour.

The curves are Antoine's equation through the dew line of each refrigerant, the
line the display follows, fitted to within a quarter of a degree from -40 to
67 °C. R32 is not told from R410A: their lines lie within a degree of each other
all the way, so a heat pump that holds the one is read rightly by the other's.

Free of Home Assistant imports.
"""

from __future__ import annotations

from collections.abc import Iterable
import math

#: The pressure of the air, in bar: the controller's pressures are above it.
ATMOSPHERE = 1.013

#: ln(p) = A - B / (T + C), with p in bar absolute and T in °C on the dew line.
CURVES: dict[str, tuple[float, float, float]] = {
    "R407C": (10.37482, 2222.96, 251.19),
    "R410A": (10.64216, 2284.83, 266.68),
    "R290": (9.59329, 2106.26, 262.04),
}

#: Below this the lines of R407C and R290 run too close to tell a heat pump by:
#: they cross near 4.5 bar and are 1.1 °C apart at 6.5 bar, the pressure both
#: sides rest at on a mild day, which is less than the display's own rounding
#: can move a pair. At 10 bar and above every two lines are 3 °C apart or more.
#: A condensing pressure is above it whenever the compressor runs.
MIN_TELLING_PRESSURE = 10.0
#: How far a pair may lie from a line and still be on it. The display prints the
#: pressure to a tenth of a bar, which is a third of a degree at these pressures,
#: and the fit adds a quarter.
TOLERANCE = 1.5


def dew_temperature(refrigerant: str | None, gauge_bar: object) -> float | None:
    """The temperature ``gauge_bar`` stands for in ``refrigerant``, in °C, or None.

    None for a refrigerant without a curve, a pressure that is no number, and a
    pressure at or below a vacuum, which no circuit holds.
    """
    curve = CURVES.get(refrigerant or "")
    if curve is None or isinstance(gauge_bar, bool) or not isinstance(gauge_bar, (int, float)):
        return None
    absolute = gauge_bar + ATMOSPHERE
    if absolute <= 0.1:
        return None
    a, b, c = curve
    denominator = a - math.log(absolute)
    if denominator <= 0:
        return None
    return b / denominator - c


def identify(pairs: Iterable[tuple[object, object]]) -> str | None:
    """The one refrigerant whose line every telling pair lies on, or None.

    ``pairs`` are (temperature in °C, pressure in bar) as the display prints
    them. Only a pair at :data:`MIN_TELLING_PRESSURE` or above tells: below it
    two lines run too close. None while no such pair has been read, which is a
    heat pump at rest, and where the pairs fit no line or more than one.
    """
    fitting: set[str] | None = None
    for temperature, pressure in pairs:
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            for value in (temperature, pressure)
        ):
            continue
        if pressure < MIN_TELLING_PRESSURE:
            continue
        here = {
            name for name in CURVES
            if abs(dew_temperature(name, pressure) - temperature) <= TOLERANCE
        }
        fitting = here if fitting is None else fitting & here
    if fitting is None or len(fitting) != 1:
        return None
    return next(iter(fitting))
