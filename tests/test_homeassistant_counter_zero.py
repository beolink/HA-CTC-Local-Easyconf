"""A counter that only grows, read as zero, under a real Home Assistant core.

PT's i550 Pro reads zero in every register of a heat pump that is not
answering it, the compressor's running hours among them, and has the hours
back when the heat pump wakes. Home Assistant took the zero for a counter that
began again and the return for 4 160 hours run at once, so the day the heat
pump woke showed as 4 166 hours of running, twice in three months.

A counter at zero that has been more is now no value: the sensor is
unavailable for as long as the register reads zero, no state of 0 is ever
written, and the counter comes back where it was.

Shares the stand-ins and fixtures of test_homeassistant.py and runs the same
way, from a virtual environment that has Home Assistant and
pytest-homeassistant-custom-component installed:

    python -m pytest -o asyncio_mode=auto tests/test_homeassistant_counter_zero.py
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from test_homeassistant import (  # noqa: F401  (the fixtures travel by import)
    READINGS,
    FakeModbus,
    _advance,
    _entity_id,
    _needs_auto_asyncio_mode,
    _set_up,
    stubs_fixture,
)

#: The compressor's running hours, a 32 bit counter with the low word first.
HOURS = 62214


async def _hours(hass, value: int) -> None:
    controller = FakeModbus.instances[-1]
    controller.registers[HOURS] = value & 0xFFFF
    controller.registers[HOURS + 1] = value >> 16
    await _advance(hass, 31)


async def test_a_counter_that_falls_to_zero_and_returns_never_reads_zero(hass, monkeypatch):
    monkeypatch.setitem(READINGS, HOURS, 4160)
    await _set_up(hass)
    entity_id = _entity_id(hass, "sensor", "compressor_hours")
    assert hass.states.get(entity_id).state == "4160"
    assert hass.states.get(entity_id).attributes["state_class"] == "total_increasing"
    written: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        lambda event: written.append(event.data["new_state"].state)
        if event.data["entity_id"] == entity_id else None,
    )

    # The heat pump goes silent: every register of it reads zero.
    await _hours(hass, 0)
    assert hass.states.get(entity_id).state == "unavailable"
    await _hours(hass, 0)
    # And wakes, six hours of running later.
    await _hours(hass, 4166)
    assert hass.states.get(entity_id).state == "4166"
    assert "0" not in written and written == ["unavailable", "4166"]


async def test_a_counter_that_has_never_been_more_may_read_zero(hass):
    """A new heat pump, or the compressor's energy on a pump whose controller never fills it."""
    await _set_up(hass)
    assert hass.states.get(_entity_id(hass, "sensor", "compressor_hours")).state == "0"
    await _hours(hass, 1)
    assert hass.states.get(_entity_id(hass, "sensor", "compressor_hours")).state == "1"


async def test_a_reading_that_is_no_counter_may_fall_to_zero(hass, monkeypatch):
    """The outdoor temperature at 0.0 °C is a temperature."""
    monkeypatch.setitem(READINGS, 62000, 72)
    await _set_up(hass)
    FakeModbus.instances[-1].registers[62000] = 0
    await _advance(hass, 31)
    assert float(hass.states.get(_entity_id(hass, "sensor", "outdoor_temp")).state) == 0.0
