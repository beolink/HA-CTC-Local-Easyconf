"""The statistics choice under a real Home Assistant core.

A new entry stores the answer to the set-up's unticked box and is created at
the config flow's minor version 2. An entry of minor version 1 was made before
set-up asked: the migration writes down the choice it ran with, and a choice
it had stored stays as it was. Configure offers the box unticked where no
choice is stored.

Runs like test_homeassistant.py, from a virtual environment with Home
Assistant and pytest-homeassistant-custom-component installed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.loader import async_get_integration
from pytest_homeassistant_custom_component.common import MockConfigEntry

from test_homeassistant import (  # noqa: F401  (the fixtures travel by import)
    HOST,
    IDENTITY,
    MODEL,
    _needs_auto_asyncio_mode,
    stubs_fixture,
)

from custom_components.ctc_ecozenith.config_flow import FIRST_FORM_DEFAULTS, CtcConfigFlow
from custom_components.ctc_ecozenith.const import (
    CONF_IDENTITY,
    CONF_MENU_VERSION,
    CONF_MODBUS_PORT,
    CONF_SEND_STATISTICS,
    CONF_SLAVE,
    CONF_WEB_PORT,
    DOMAIN,
)


async def _entry(hass, minor_version: int, **options) -> MockConfigEntry:
    version = str((await async_get_integration(hass, DOMAIN)).version)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"{DOMAIN}_{HOST}",
        title=f"{MODEL} ({HOST})",
        version=1,
        minor_version=minor_version,
        data={
            CONF_HOST: HOST,
            CONF_MODBUS_PORT: 502,
            CONF_WEB_PORT: 80,
            CONF_SLAVE: 1,
            "model": MODEL,
        },
        options={CONF_MENU_VERSION: version, CONF_IDENTITY: IDENTITY, **options},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_the_flow_makes_entries_of_minor_version_two():
    assert CtcConfigFlow.VERSION == 1
    assert CtcConfigFlow.MINOR_VERSION == 2


def test_configure_offers_the_box_unticked_where_nothing_is_stored():
    assert FIRST_FORM_DEFAULTS[CONF_SEND_STATISTICS] is False


async def test_an_entry_from_before_the_question_keeps_the_choice_it_ran_with(hass, stubs):
    entry = await _entry(hass, 1)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.minor_version == 2
    assert entry.options[CONF_SEND_STATISTICS] is True


@pytest.mark.parametrize("stored", [True, False])
async def test_a_stored_choice_stays_as_it_was(hass, stubs, stored):
    entry = await _entry(hass, 1, **{CONF_SEND_STATISTICS: stored})
    assert entry.minor_version == 2
    assert entry.options[CONF_SEND_STATISTICS] is stored


async def test_an_entry_of_minor_version_two_is_never_touched(hass, stubs):
    entry = await _entry(hass, 2)
    assert entry.state is ConfigEntryState.LOADED
    assert CONF_SEND_STATISTICS not in entry.options


async def test_configure_shows_the_box_unticked_where_nothing_is_stored(hass, stubs):
    entry = await _entry(hass, 2)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    defaults = {
        str(key): key.default() for key in flow["data_schema"].schema if hasattr(key, "default")
    }
    assert defaults[CONF_SEND_STATISTICS] is False
