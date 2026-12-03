"""The temperature differences under a real Home Assistant core (GitHub issue 2).

One i255 on Modbus alone. The heating circuit reads 44.0 °C out and 40.0 °C
back, the heat pump 44.5 °C in and 49.8 °C out: the two sensors read 4.0 K and
5.3 K, in kelvin with no device class, kept as statistics. A heat pump that is
not fitted, or not answering, reads 0 in and out, and its difference is then
unknown rather than 0.0 K.

Shares the stand-ins and fixtures of test_homeassistant.py and runs the same
way, from a virtual environment that has Home Assistant and
pytest-homeassistant-custom-component installed:

    python -m pytest -o asyncio_mode=auto tests/test_homeassistant_delta_t.py
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from test_homeassistant import (  # noqa: F401  (the fixtures travel by import)
    READINGS,
    _entity_id,
    _needs_auto_asyncio_mode,
    _set_up,
    stubs_fixture,
)

FLOW = {62011: 440, 62015: 400}
HEAT_PUMP = {62027: 445, 62037: 498}


async def test_the_differences_read_in_kelvin(hass, monkeypatch):
    for register, raw in {**FLOW, **HEAT_PUMP}.items():
        monkeypatch.setitem(READINGS, register, raw)
    await _set_up(hass)
    heating = hass.states.get(_entity_id(hass, "sensor", "delta_t_heating"))
    heatpump = hass.states.get(_entity_id(hass, "sensor", "delta_t_heatpump"))
    assert float(heating.state) == 4.0
    assert float(heatpump.state) == 5.3
    for state in (heating, heatpump):
        assert state.attributes["unit_of_measurement"] == "K"
        assert state.attributes["state_class"] == "measurement"
        assert "device_class" not in state.attributes


async def test_a_heat_pump_that_is_not_fitted_has_no_difference(hass, monkeypatch):
    for register, raw in FLOW.items():
        monkeypatch.setitem(READINGS, register, raw)
    await _set_up(hass)
    assert float(hass.states.get(_entity_id(hass, "sensor", "delta_t_heating")).state) == 4.0
    assert hass.states.get(_entity_id(hass, "sensor", "delta_t_heatpump")).state == "unknown"
