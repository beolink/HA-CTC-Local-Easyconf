"""The estimated power and energy under a real Home Assistant core (power_model.py).

PT's heat pump again, an EcoAir 420 behind an i550 Pro, which measures neither
its electricity nor its heat. The owner picks where the electricity comes from
on a form of its own in the options, and the four sensors follow: the supplied
power and the heat output now, and both added up. With a rated power they have
figures from the first poll; with the house's meter the power is learnt from
the step in what the house draws at each start and stop of the compressor, and
the sensors say they are learning until three steps are in.

Shares the stand-ins of test_homeassistant.py and the heat pump's page of
test_homeassistant_cop_pressure.py, and runs the same way, from a virtual
environment that has Home Assistant and pytest-homeassistant-custom-component
installed:

    python -m pytest -o asyncio_mode=auto tests/test_homeassistant_power.py
"""

from __future__ import annotations

from datetime import timedelta

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from test_homeassistant import (  # noqa: F401  (the fixtures travel by import)
    IDENTITY,
    READINGS,
    FakeModbus,
    _entity_id,
    _needs_auto_asyncio_mode,
    stubs_fixture,
)
from test_homeassistant_cop_pressure import (  # noqa: F401
    AT_REST,
    EXPECTED,
    PANEL,
    _entry,
    _start,
    pump_panel,
)
from test_homeassistant_harvest import _fire

from custom_components.ctc_ecozenith import _async_adopt_identity, models as register
from custom_components.ctc_ecozenith.const import (
    CONF_IDENTITY,
    CONF_POWER_ENTITY,
    CONF_POWER_SETUP,
    CONF_POWER_SOURCE,
    CONF_RATED_POWER,
    DOMAIN,
)
from custom_components.ctc_ecozenith.harvest import MIN_FIRST_DELAY
from custom_components.ctc_ecozenith.identity import Identity
from custom_components.ctc_ecozenith.refrigerant import dew_temperature

HOUSE = "sensor.house_power"
#: The line at the condensing temperature of 22.2 bar on R407C, from 5.7 kW at 55 °C.
CONDENSING = dew_temperature("R407C", 22.2)
AT_WORK_KW = 5.7 * (1 + 0.02 * (CONDENSING - 55.0))


async def _with(hass, **options):
    entry = await _entry(hass)
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, options={**entry.options, **options})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def _sensor(hass, key: str):
    return hass.states.get(_entity_id(hass, "sensor", key))


async def _poll(hass, freezer, entry, seconds: int = 30) -> None:
    freezer.tick(timedelta(seconds=seconds))
    await entry.runtime_data.modbus.async_refresh()
    await hass.async_block_till_done()


# ------------------------------------------------------------ the form


async def test_the_source_is_picked_on_a_form_of_its_own_and_saved_with_the_rest(
    hass, hass_storage, stubs, freezer
):
    entry = await _entry(hass)
    await _start(hass, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert CONF_POWER_SETUP in {str(key) for key in flow["data_schema"].schema}
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_POWER_SETUP: True}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "power"
    assert [str(key) for key in result["data_schema"].schema] == [
        CONF_POWER_SOURCE, CONF_POWER_ENTITY, CONF_RATED_POWER,
    ]
    # The house's meter without a meter says so and saves nothing.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_POWER_SOURCE: "house"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "power_entity_needed"}
    assert CONF_POWER_SOURCE not in entry.options
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_POWER_SOURCE: "rated"}
    )
    assert result["errors"] == {"base": "rated_power_needed"}
    hass.states.async_set(HOUSE, "1200", {"unit_of_measurement": "W", "device_class": "power"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_POWER_SOURCE: "house", CONF_POWER_ENTITY: HOUSE, CONF_RATED_POWER: 5.7},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_POWER_SOURCE] == "house"
    assert entry.options[CONF_POWER_ENTITY] == HOUSE
    assert entry.options[CONF_RATED_POWER] == 5.7
    # The tick box that opened the form is not a setting.
    assert CONF_POWER_SETUP not in entry.options


async def test_without_a_source_there_are_no_sensors(hass, hass_storage, stubs, freezer):
    entry = await _entry(hass)
    await _start(hass, entry)
    assert entry.runtime_data.energy is None
    registry = er.async_get(hass)
    made = {
        item.unique_id for item in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert not [unique for unique in made if "_est_" in unique]


# ------------------------------------------------------------ a rated power


async def test_a_rated_power_gives_the_four_sensors_their_figures(
    hass, hass_storage, stubs, freezer
):
    entry = await _with(hass, **{CONF_POWER_SOURCE: "rated", CONF_RATED_POWER: 5.7})
    await _fire(hass, MIN_FIRST_DELAY + 1)
    assert entry.runtime_data.refrigerant == "R407C"
    for _ in range(121):
        await _poll(hass, freezer, entry)

    supplied = _sensor(hass, "est_power_in")
    assert float(supplied.state) == pytest.approx(AT_WORK_KW, abs=0.01)
    assert supplied.attributes["unit_of_measurement"] == "kW"
    assert supplied.attributes["device_class"] == "power"
    assert supplied.attributes["method"] == "angiven märkeffekt"
    assert "reason" not in supplied.attributes

    heat = _sensor(hass, "est_power_out")
    assert float(heat.state) == pytest.approx(AT_WORK_KW * EXPECTED, rel=0.01)
    assert heat.attributes["uncertainty"] == "±20 %"

    # An hour of polls at work: the energies are the powers over that hour.
    electricity = _sensor(hass, "est_energy_in")
    assert float(electricity.state) == pytest.approx(AT_WORK_KW, rel=0.02)
    assert electricity.attributes["state_class"] == "total_increasing"
    assert electricity.attributes["device_class"] == "energy"
    assert float(_sensor(hass, "est_energy_out").state) == pytest.approx(
        AT_WORK_KW * EXPECTED, rel=0.02
    )


# ------------------------------------------------------------ the house's meter


async def test_the_houses_meter_teaches_the_power_at_each_start_and_stop(
    hass, hass_storage, stubs, freezer
):
    hass.states.async_set(HOUSE, "1200", {"unit_of_measurement": "W"})
    entry = await _with(
        hass, **{CONF_POWER_SOURCE: "house", CONF_POWER_ENTITY: HOUSE}
    )
    controller = FakeModbus.instances[-1]
    await _fire(hass, MIN_FIRST_DELAY + 1)
    await _poll(hass, freezer, entry)
    learning = _sensor(hass, "est_power_in")
    assert learning.state == "unknown"
    assert "still learning" in learning.attributes["reason"]
    assert learning.attributes["steps"] == 0
    assert learning.attributes["method"] == "husets elmätare, färre än 3 steg ännu"

    async def run_for(polls: int, on: bool) -> None:
        controller.registers[62017] = 3 if on else 1
        for index in range(polls):
            # The meter moves a little every time, as a real one does, so each
            # reading is a state change the integration hears.
            draw = 1200 + (5700 if on else 0) + index % 2
            hass.states.async_set(HOUSE, str(draw), {"unit_of_measurement": "W"})
            await _poll(hass, freezer, entry)

    # Found running at set-up, which is no start. A stop, a start and a stop,
    # each with a quarter of an hour on either side.
    await run_for(30, True)
    await run_for(30, False)
    await run_for(30, True)
    await run_for(30, False)

    model = entry.runtime_data.energy.model
    assert len(model.steps) == 3
    assert [step.kind for step in model.steps] == ["stop", "start", "stop"]
    assert all(step.kw == pytest.approx(5.7, abs=0.01) for step in model.steps)

    await run_for(20, True)
    supplied = _sensor(hass, "est_power_in")
    assert float(supplied.state) == pytest.approx(5.7, rel=0.03)
    assert supplied.attributes["method"] == "inlärd av husets elmätare vid start och stopp"
    # The start of this run was a step too, once its window had passed.
    assert supplied.attributes["steps"] == 4
    assert supplied.attributes["last_step_kw"] == pytest.approx(5.7, abs=0.01)
    # The line is kept with the sums, for the restart.
    stored = hass_storage[f"{DOMAIN}_{entry.entry_id}_energy_estimate"]["data"]
    assert len(stored["extra"]["power_model"]["steps"]) == 4


# ------------------------------------------------------------ the register of data sheets

EA420 = {CONF_IDENTITY: {**IDENTITY, "heatpump_model": "EA420"}}
#: The EcoAir 420's line by CTC's data sheet, at the stand-in's condensing temperature.
SHEET = register.datasheet_line("EA420")
SHEET_KW = SHEET.level * (1 + SHEET.slope * (CONDENSING - 55.0))


async def test_nothing_typed_is_the_models_figure_from_ctcs_data_sheet(
    hass, hass_storage, stubs, freezer
):
    entry = await _with(hass, **EA420, **{CONF_POWER_SOURCE: "rated"})
    await _fire(hass, MIN_FIRST_DELAY + 1)
    await _poll(hass, freezer, entry)
    supplied = _sensor(hass, "est_power_in")
    assert float(supplied.state) == pytest.approx(SHEET_KW, abs=0.01)
    assert 5.0 < SHEET_KW < 5.4
    assert entry.runtime_data.energy.model.basis == "datasheet"
    assert supplied.attributes["method"] == "CTC:s datablad för modellen"


async def test_a_model_the_display_names_after_set_up_brings_its_data_sheet(
    hass, hass_storage, stubs, freezer
):
    """Set-up gives the estimate the model the options hold. PT's held the page's
    heading, read off a blank screen, and a first start holds none: the model
    that is read later reaches the estimate without a reload."""
    heading = {CONF_IDENTITY: {**IDENTITY, "heatpump_model": "Driftinfo Värmepump"}}
    entry = await _with(hass, **heading, **{CONF_POWER_SOURCE: "rated"})
    runtime = entry.runtime_data
    assert runtime.energy.model.datasheet is None
    await _fire(hass, MIN_FIRST_DELAY + 1)
    await _poll(hass, freezer, entry)
    before = _sensor(hass, "est_power_in")
    assert before.state == "unknown", "nothing typed and no data sheet: no figure"
    assert before.attributes["method"] == "ingen märkeffekt och inget datablad"

    assert _async_adopt_identity(hass, entry, runtime, Identity(heatpump_model="EA420"))
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED and entry.runtime_data is runtime, "no reload"
    assert runtime.identity.heatpump_model == "EA420"
    assert entry.options[CONF_IDENTITY]["heatpump_model"] == "EA420"
    assert runtime.energy.model.datasheet == SHEET
    await _poll(hass, freezer, entry)
    supplied = _sensor(hass, "est_power_in")
    assert float(supplied.state) == pytest.approx(SHEET_KW, abs=0.01)
    assert supplied.attributes["method"] == "CTC:s datablad för modellen"
    assert runtime.energy.model.section()["datasheet_power_at_reference_kw"] == 5.13


async def test_the_form_takes_no_rated_power_for_a_model_in_the_register_only(
    hass, hass_storage, stubs, freezer
):
    known = await _with(hass, **EA420)
    flow = await hass.config_entries.options.async_init(known.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {CONF_POWER_SETUP: True}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_POWER_SOURCE: "rated"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert known.options[CONF_POWER_SOURCE] == "rated"
    assert known.options[CONF_RATED_POWER] is None


async def test_the_register_names_the_refrigerant_before_the_display_has(
    hass, hass_storage, stubs, freezer, monkeypatch
):
    """A heat pump at rest: both sides at 6.5 bar, which names no refrigerant by itself."""
    PANEL["vars"] = list(AT_REST)
    for address, raw in {62017: 1, 62077: 65, 62067: 66}.items():
        monkeypatch.setitem(READINGS, address, raw)
    entry = await _with(hass, **EA420)
    await _fire(hass, MIN_FIRST_DELAY + 1)
    await _poll(hass, freezer, entry)
    assert entry.runtime_data.refrigerant == "R407C"
    # Not kept with the sums: only what the display says is.
    assert entry.runtime_data.pressure_estimate.extra == {}
    state = hass.states.get(_entity_id(hass, "sensor", "cop_estimate_now"))
    assert state.attributes["reason"] == "the compressor stands still"
