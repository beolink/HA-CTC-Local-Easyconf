"""What the entity platforms do, at set-up, before they add their entities.

Home Assistant reads ``entity_registry_enabled_default`` only when an entity is
first registered. Before 0.14.0 this integration created a good part of its
entities switched off, the less certain registers, display rows without a unit,
the identity rows and the controls, and from 0.14.0 on it creates every one of
them switched on. An installation from before that keeps them off for good: the
registry remembers the old default, and nothing says why the CTC page is
thinner than the README promises. The two houses had theirs switched on by hand
over the websocket. Here each platform does it itself, at set-up, for the
entities it is about to add, before adding them: an entity this integration
switched off and now wants on is switched on, and one somebody switched off by
hand is left alone.

So is everything while the entry's system option "Enable newly added
entities" is off. Home Assistant then registers every new entity as switched
off by the integration, on the owner's behalf, which in the registry looks
exactly like an old default; switching those on would overrule the owner at
every start. An owner with that option off who comes from before 0.14.0 keeps
the old ones off as well, which is what the option asks for.

Home Assistant answers a change of ``disabled_by`` by reloading the entry
thirty seconds after the last one. Only set-up switches anything on, never a
batch a platform adds later, so the reload comes once, at a moment set-up
knows: the count is kept on the runtime (``switched_on``), and the catch-up
task holds the panel until the reload has come, so it cuts no walk short.

No base class and no timer: the platforms call one function, and only for what
they add, so an entity this version no longer provides is never switched on to
stand in the registry unavailable.

Every entity also hands Home Assistant its device here, through
``device_info``. The runtime keeps the heat pump's device as a plain dict of
fields (``CtcRuntime.device``), which the integration reads and adds to as it
learns more about the unit. Since 2026.12 Home Assistant's DeviceInfo is a
dataclass that reports every dict-style read or write and stops taking them in
2027.12, so it is built only at the edge, from the fields, for the entity.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import logging
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo

_LOGGER = logging.getLogger(__name__)


def device_info(device: Mapping[str, Any]) -> DeviceInfo:
    """The DeviceInfo an entity hands Home Assistant, from the heat pump's fields.

    A new one each time, so no entity holds the runtime's own fields: those go
    on changing as the unit is read, and Home Assistant reads an entity's
    device only when the entity is added.
    """
    return DeviceInfo(**device)


def async_switch_on_new_defaults(
    hass: Any, entry: Any, platform: str, entities: Iterable[Any]
) -> int:
    """Switch on what this integration once switched off and now creates switched on.

    ``entities`` are the ones the platform is about to add at set-up. One
    whose registry entry was switched off by the integration, and whose
    default now is on, is switched on before it is added, so it comes up in
    this very set-up. One switched off by the user, or by anything but the
    integration, is left as it is, and so is every one while the entry has
    its option to enable newly added entities switched off. Returns how many
    were switched on, and adds them to the runtime's ``switched_on``; the log
    says it once, on warning, since Home Assistant does not show an
    integration's info lines by default and the reload that follows should
    not come as a surprise.
    """
    if getattr(entry, "pref_disable_new_entities", False):
        # The owner's choice for this entry, and the registry cannot tell its
        # entries from an earlier version's defaults; see the module's text.
        return 0

    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    if not entries:
        return 0
    integration = er.RegistryEntryDisabler.INTEGRATION
    switched_off = {
        item.unique_id: item.entity_id
        for item in entries
        if item.domain == platform and item.disabled_by == integration
    }
    if not switched_off:
        return 0
    switched_on = 0
    for entity in entities:
        if not entity.entity_registry_enabled_default:
            continue
        entity_id = switched_off.get(entity.unique_id)
        if entity_id is None:
            continue
        registry.async_update_entity(entity_id, disabled_by=None)
        switched_on += 1
    if switched_on:
        runtime = getattr(entry, "runtime_data", None)
        if runtime is not None:
            runtime.switched_on = getattr(runtime, "switched_on", 0) + switched_on
        _LOGGER.warning(
            "Switched on %d %s entities that an earlier version of the integration "
            "created switched off; entities switched off by hand are left alone, and "
            "so is everything while the entry's option to enable newly added entities "
            "is off. Home Assistant reloads the entry in about 30 seconds",
            switched_on,
            platform,
        )
    return switched_on
