"""The temperature differences across the heating system and the heat pump (GitHub issue 2).

Worked out from two of the Modbus temperatures every model has: the warm side
minus the cold, to a tenth, in kelvin. Free of Home Assistant imports, so the
rule can be tested without it; sensor.py makes the entities.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final


@dataclass(frozen=True)
class DeltaT:
    """``warm`` minus ``cold``: how much the water is warmed on its way through,
    or how much it gives off on its way round. ``name`` is the Swedish name
    translations/sv.json carries word for word.
    """

    key: str
    warm: str
    cold: str
    name: str


#: The flow against the return of heating system 1, which is what the house
#: takes out of the water, and the water out of the heat pump against the
#: water into it, which is what the heat pump puts in.
DELTA_T_SENSORS: Final[tuple[DeltaT, ...]] = (
    DeltaT("delta_t_heating", "hs1_flow", "return_temp", "Temperaturdifferens värmesystem"),
    DeltaT("delta_t_heatpump", "hp1_out", "hp1_in", "Temperaturdifferens värmepump"),
)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def delta_t(data: Mapping[str, Any] | None, delta: DeltaT, seen: Any = None) -> float | None:
    """``warm`` minus ``cold`` from one round's readings, to a tenth, or None.

    None where either is missing or no number, and where ``seen`` (seen.py,
    the installation's record of what has ever been other than zero) has
    never had either of them: CTC answers with a clean zero for a sensor that
    is not fitted, and the difference of two such zeros, or of a reading and
    such a zero, would be a figure about nothing.
    """
    data = data or {}
    warm, cold = data.get(delta.warm), data.get(delta.cold)
    if not (_number(warm) and _number(cold)):
        return None
    if seen is not None and not {delta.warm, delta.cold} <= set(seen.keys):
        return None
    return round(warm - cold, 1)
