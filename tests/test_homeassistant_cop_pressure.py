"""The coefficient of performance from the circuit's pressures, under a real Home Assistant core.

PT's heat pump as the integration meets it: an EcoAir 420 behind an i550 Pro. The
heat pump's page shows no delivered heat, an inverter row at zero, the circuit's
two pairs of temperature and pressure, and a supplied power of 65.5 kW, which is
CTC's marker for no value. Modbus hands over the two pressures and the status at
every poll.

The first harvest with the compressor running reads the refrigerant off the
pairs, and from then on every poll gives a figure: the single reading at once,
the day and the lifetime as the polls add up. The marker is no power: its row
has no value, and the sums of the display's two powers take nothing in.

Shares the stand-ins and fixtures of test_homeassistant.py and the answering
panel of test_homeassistant_harvest.py, and runs the same way, from a virtual
environment that has Home Assistant and pytest-homeassistant-custom-component
installed:

    python -m pytest -o asyncio_mode=auto tests/test_homeassistant_cop_pressure.py
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from test_homeassistant import (  # noqa: F401  (the fixtures travel by import)
    HOST,
    IDENTITY,
    MODEL,
    READINGS,
    _entity_id,
    _needs_auto_asyncio_mode,
    stubs_fixture,
)
from test_homeassistant_harvest import INTERVAL, LivePanel, _fire, _prefill

import custom_components.ctc_ecozenith as integration
from custom_components.ctc_ecozenith.catalogue import pages_to_storage
from custom_components.ctc_ecozenith.const import (
    CONF_IDENTITY,
    CONF_MENU,
    CONF_MENU_VERSION,
    CONF_MODBUS_PORT,
    CONF_SLAVE,
    CONF_SLOW_INTERVAL,
    CONF_SLOW_PAGES,
    CONF_WEB_PORT,
    DOMAIN,
    SlowPage,
    SlowValue,
)
from custom_components.ctc_ecozenith.harvest import MIN_FIRST_DELAY
from custom_components.ctc_ecozenith.refrigerant import dew_temperature

PUMP = 42
SCREEN = 138
#: The page in tenths, in the order of the rows below: no heat, no inverter
#: power, the marker, and the pairs of a circuit at work on R407C.
AT_WORK = [0, 0, 655, 40, 43, 563, 222]
AT_REST = [0, 0, 0, 149, 65, 154, 66]
PANEL: dict[str, list[int]] = {"vars": list(AT_WORK)}


def _row(key: str, label: str, index: int, unit: str | None) -> SlowValue:
    return SlowValue(
        key=key, label=label, page=PUMP, screen=SCREEN, fmt="%.1f",
        var_indices=[index], unit=unit, scale=0.1,
    )


PAGES = [
    SlowPage(
        page=PUMP,
        title="Kompressor VP1",
        screens=[SCREEN],
        values=[
            _row("p42_avgiven_varme", "Avgiven värme", 0, "kW"),
            _row("p42_inverter_motoreffekt", "Inverter Motoreffekt", 1, "kW"),
            _row("p42_tillford_effekt", "Tillförd effekt", 2, "kW"),
            _row("p42_forangning_1", "Förångning °C/bar 1", 3, None),
            _row("p42_forangning_2", "Förångning °C/bar 2", 4, None),
            _row("p42_kondensering_1", "Kondensering °C/bar 1", 5, None),
            _row("p42_kondensering_2", "Kondensering °C/bar 2", 6, None),
        ],
        route=[(220, 255)],
    ),
]

#: Modbus with the compressor at work: status 3, Till värme, the two pressures
#: in tenths of a bar, 4.3 on the cold side and 22.2 on the warm, and the
#: marker where the supplied power would be.
RUNNING = {62017: 3, 62077: 43, 62067: 222, 62331: 655}
EXPECTED = round(
    0.5 * (dew_temperature("R407C", 22.2) + 273.15)
    / (dew_temperature("R407C", 22.2) - dew_temperature("R407C", 4.3)),
    2,
)


class PumpPanel(LivePanel):
    async def async_vars(self, screen) -> list:
        if screen == SCREEN:
            return list(PANEL["vars"])
        return await super().async_vars(screen)


#: Noon where the tests' Home Assistant keeps its days, Pacific time: twenty
#: minutes of polls must not cross a midnight, or the day's sums begin again.
NOON = datetime(2026, 12, 15, 20, 0, tzinfo=dt_util.UTC)


@pytest.fixture(autouse=True)
def pump_panel(stubs, monkeypatch, freezer):
    LivePanel.instances.clear()
    PANEL["vars"] = list(AT_WORK)
    freezer.move_to(NOON)
    monkeypatch.setattr(integration, "CtcWebClient", PumpPanel)
    for register, raw in RUNNING.items():
        monkeypatch.setitem(READINGS, register, raw)
    yield


async def _entry(hass) -> MockConfigEntry:
    stored = pages_to_storage(PAGES)
    version = str((await async_get_integration(hass, DOMAIN)).version)
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"{DOMAIN}_{HOST}",
        title=f"{MODEL} ({HOST})",
        data={
            CONF_HOST: HOST, CONF_MODBUS_PORT: 502, CONF_WEB_PORT: 80, CONF_SLAVE: 1,
            "model": MODEL,
        },
        options={
            CONF_MENU_VERSION: version, CONF_IDENTITY: IDENTITY, CONF_MENU: stored,
            CONF_SLOW_PAGES: stored, CONF_SLOW_INTERVAL: INTERVAL,
        },
    )


async def _start(hass, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def _set_up(hass) -> MockConfigEntry:
    entry = await _entry(hass)
    await _start(hass, entry)
    return entry


async def _polls(hass, freezer, entry, count: int) -> None:
    """``count`` Modbus rounds half a minute apart, as the coordinator makes them."""
    for _ in range(count):
        freezer.tick(timedelta(seconds=30))
        await entry.runtime_data.modbus.async_refresh()
    await hass.async_block_till_done()


def _estimate(hass, span: str):
    return hass.states.get(_entity_id(hass, "sensor", f"cop_estimate_{span}"))


async def test_the_refrigerant_is_read_and_every_poll_gives_a_figure(
    hass, hass_storage, stubs, freezer
):
    entry = await _set_up(hass)
    runtime = entry.runtime_data
    await _fire(hass, MIN_FIRST_DELAY + 1)
    assert runtime.refrigerant == "R407C"

    await _polls(hass, freezer, entry, 1)
    now = _estimate(hass, "now")
    assert float(now.state) == pytest.approx(EXPECTED)
    assert 3.0 < EXPECTED < 3.4
    assert now.attributes["method"] == (
        "Carnot ur köldmediekretsens tryck, tidsviktad, approximation"
    )
    assert now.attributes["refrigerant"] == "R407C"
    assert now.attributes["uncertainty"] == "±20 %"
    assert "reason" not in now.attributes

    # Twenty minutes of polls: the day and the lifetime rest on the time at work.
    await _polls(hass, freezer, entry, 40)
    for span in ("day", "lifetime"):
        state = _estimate(hass, span)
        assert float(state.state) == pytest.approx(EXPECTED), span
        assert state.attributes["electric_hours"] == pytest.approx(41 * 30 / 3600, abs=0.02)
    assert runtime.pressure_estimate.extra == {"refrigerant": "R407C"}


async def test_the_marker_is_no_power_and_nothing_is_summed_of_it(
    hass, hass_storage, stubs, freezer
):
    entry = await _set_up(hass)
    await _fire(hass, MIN_FIRST_DELAY + 1)
    runtime = entry.runtime_data
    # The row is read and has no value, so it has never been a number, and a
    # row that never has gets no entity (rows.py); the heat beside it reads 0.
    assert runtime.web.data.get("p42_avgiven_varme") == 0.0
    assert runtime.web.data.get("p42_tillford_effekt") is None
    registry = er.async_get(hass)
    assert registry.async_get_entity_id(
        "sensor", DOMAIN, f"{DOMAIN}_{HOST}_p42_tillford_effekt"
    ) is None
    assert runtime.integrator.totals == (None, None)
    await _polls(hass, freezer, entry, 2)
    freezer.tick(timedelta(seconds=INTERVAL))
    await _fire(hass, INTERVAL + 10)
    assert runtime.integrator.totals == (None, None)
    # Modbus 62331 holds the same marker, and its sensor has nothing to show.
    assert "hp1_power" not in runtime.modbus.data


async def test_a_marker_kept_from_before_is_dropped_when_the_store_comes_back(
    hass, hass_storage, stubs, freezer
):
    """PT at the upgrade: the display store holds 65.5 kW, and the sums 950 kWh of it."""
    entry = await _entry(hass)
    read = dt_util.utcnow().replace(microsecond=0) - timedelta(minutes=10)
    _prefill(hass_storage, entry, read, {"p42_avgiven_varme": 0.0, "p42_tillford_effekt": 65.5})
    hass_storage[f"{DOMAIN}_{entry.entry_id}_integrated"] = {
        "version": 1, "minor_version": 1, "key": f"{DOMAIN}_{entry.entry_id}_integrated",
        "data": {"out": 0.0, "in": 983.1, "hours": 15.0, "last": [read.isoformat(), 0.0, 65.5]},
    }
    await _start(hass, entry)
    runtime = entry.runtime_data
    assert runtime.web.data.get("p42_avgiven_varme") == 0.0
    assert "p42_tillford_effekt" not in runtime.web.data
    assert runtime.integrator.totals == (None, None)
    freezer.tick(timedelta(seconds=INTERVAL))
    await _fire(hass, INTERVAL + 10)
    assert "p42_tillford_effekt" not in runtime.web.data
    assert runtime.integrator.totals == (None, None)


async def test_at_rest_the_reading_says_so_and_before_a_run_the_refrigerant_waits(
    hass, hass_storage, stubs, freezer, monkeypatch
):
    PANEL["vars"] = list(AT_REST)
    monkeypatch.setitem(READINGS, 62017, 1)
    monkeypatch.setitem(READINGS, 62077, 65)
    monkeypatch.setitem(READINGS, 62067, 66)
    entry = await _set_up(hass)
    await _fire(hass, MIN_FIRST_DELAY + 1)
    # Both sides at 6.5 bar name no refrigerant: two lines run too close there.
    assert entry.runtime_data.refrigerant is None
    state = _estimate(hass, "day")
    assert state.state == "unknown"
    assert "Förångning" in state.attributes["skäl"]
    assert "refrigerant has not been read yet" in state.attributes["reason"]
