"""The temperature differences across the heating system and the heat pump (GitHub issue 2).

delta_t.delta_t works one out from a round's Modbus readings: the warm side
minus the cold, to a tenth, in kelvin. It gives nothing where either reading is
missing or no number, nor where the installation has never read either as
anything but zero, CTC's answer for a sensor that is not fitted (seen.py): an
i550 Pro without a heat pump reads 0.0 in and out, and 0.0 K across it would
be a figure about nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from conftest import COMPONENT, load


@pytest.fixture
def parts():
    return load("delta_t"), load("const")


def _delta(module, key):
    return next(d for d in module.DELTA_T_SENSORS if d.key == key)


def test_the_two_differences_are_the_warm_side_minus_the_cold(parts):
    delta, const = parts
    assert [(d.key, d.warm, d.cold) for d in delta.DELTA_T_SENSORS] == [
        ("delta_t_heating", "hs1_flow", "return_temp"),
        ("delta_t_heatpump", "hp1_out", "hp1_in"),
    ]
    readings = {d.key for d in const.MODBUS_SENSORS}
    assert all({d.warm, d.cold} <= readings for d in delta.DELTA_T_SENSORS)


def test_a_difference_is_worked_out_to_a_tenth(parts):
    sensor, _const = parts
    seen = SimpleNamespace(keys={"hs1_flow", "return_temp", "hp1_in", "hp1_out"})
    data = {"hs1_flow": 44.0, "return_temp": 40.0, "hp1_in": 44.5, "hp1_out": 49.8}
    assert sensor.delta_t(data, _delta(sensor, "delta_t_heating"), seen) == 4.0
    assert sensor.delta_t(data, _delta(sensor, "delta_t_heatpump"), seen) == 5.3
    # The water may come back warmer than it left, during a defrost.
    data["hp1_out"] = 41.2
    assert sensor.delta_t(data, _delta(sensor, "delta_t_heatpump"), seen) == -3.3


def test_nothing_without_both_readings_as_numbers(parts):
    sensor, _const = parts
    heating = _delta(sensor, "delta_t_heating")
    assert sensor.delta_t({"hs1_flow": 44.0}, heating) is None
    assert sensor.delta_t({"hs1_flow": 44.0, "return_temp": "Okänd"}, heating) is None
    assert sensor.delta_t(None, heating) is None


def test_nothing_where_a_reading_has_never_been_anything_but_zero(parts):
    """The i550 Pro at PT: water in and out of a heat pump it has not got, both 0.0."""
    sensor, _const = parts
    heatpump = _delta(sensor, "delta_t_heatpump")
    data = {"hp1_in": 0.0, "hp1_out": 0.0, "hs1_flow": 17.0, "return_temp": 17.0}
    seen = SimpleNamespace(keys={"hs1_flow", "return_temp"})
    assert sensor.delta_t(data, heatpump, seen) is None
    # One side fitted and the other not is no difference either.
    assert sensor.delta_t(data, heatpump, SimpleNamespace(keys={"hp1_out"})) is None
    # Where both have read something else, a zero is a real one.
    assert sensor.delta_t(data, _delta(sensor, "delta_t_heating"), seen) == 0.0


def test_a_difference_is_in_kelvin_and_no_temperature():
    """Without the temperature device class, which Home Assistant converts as a temperature."""
    source = (COMPONENT / "sensor.py").read_text(encoding="utf-8")
    body = source.split("class CtcDeltaTSensor", 1)[1].split("\nclass ", 1)[0]
    assert '_attr_native_unit_of_measurement = "K"' in body
    assert "device_class" not in body.split('"""', 2)[2]
