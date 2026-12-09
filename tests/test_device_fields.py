"""The heat pump's device is plain fields, and only an entity gets a DeviceInfo.

Home Assistant 2026.12 made DeviceInfo a dataclass. It reports every
dict-style read or write of one (``device["connections"] = ...``,
``device["identifiers"]``, ``.update``, ``.get``) in the log, stops taking them
in 2027.12, and is no longer a Mapping, so the diagnostics' device section came
out empty. The runtime keeps the fields in a dict the integration may read and
add to, and each entity gets a DeviceInfo built from them.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

from conftest import load
import ha_stub

PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "ctc_ecozenith"
PLATFORMS = ("binary_sensor", "button", "event", "number", "select", "sensor", "switch")


def _source(name: str) -> str:
    return (PACKAGE / f"{name}.py").read_text(encoding="utf-8")


def test_no_entity_holds_the_runtimes_own_fields():
    # Every entity gets a DeviceInfo of its own, built from the fields, and no
    # entity is handed the runtime's dict itself.
    built = 0
    for name in PLATFORMS:
        source = _source(name)
        assert not re.search(r"_attr_device_info = runtime\.device\s*$", source, re.M), name
        built += source.count("self._attr_device_info = device_info(runtime.device)")
    assert built >= len(PLATFORMS)


def test_set_up_builds_plain_fields_and_no_deviceinfo():
    tree = ast.parse(_source("__init__"))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "DeviceInfo" not in called
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    assert "DeviceInfo" not in imported


def _fields(info) -> dict:
    # A TypedDict before 2026.12 (and under the stand-in), a dataclass since.
    return info.as_dict() if hasattr(info, "as_dict") else dict(info)


def test_device_info_is_a_new_one_with_the_same_fields():
    # The stand-in where Home Assistant is not installed, the real class where it is.
    ha_stub.install()
    device_info = load("entity").device_info

    fields = {
        "identifiers": {("ctc_ecozenith", "pump")},
        "name": "CTC EcoZenith i255",
        "configuration_url": None,
    }
    built = device_info(fields)
    assert built is not fields
    assert _fields(built) == fields
    # A field the runtime learns later does not reach a DeviceInfo given out
    # before, and does reach the next one.
    fields["sw_version"] = "2026-03-01"
    assert "sw_version" not in _fields(built)
    assert _fields(device_info(fields))["sw_version"] == "2026-03-01"


def test_the_diagnostics_device_section_reads_the_fields():
    from types import SimpleNamespace

    ha_stub.install()
    device_section = load("diagnostics_data").device_section

    runtime = SimpleNamespace(
        device={"identifiers": {("ctc_ecozenith", "pump")}, "name": "CTC i255", "model": "i255"}
    )
    section = device_section(runtime)
    assert section is not None
    assert section["name"] == "CTC i255"
