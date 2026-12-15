"""The coefficient of performance from the refrigerant circuit's pressures, without Home Assistant.

An EcoAir 420 has a compressor of fixed speed and no flow meter: it reports no
delivered heat, its inverter row stands at zero, and its supplied power reads
65.5 kW, CTC's marker for no value. What it does hand over, at every Modbus
poll, is the circuit's two pressures. These tests hold the three things the
figure for such a heat pump rests on: which refrigerant a heat pump holds, read
off the display's own pairs of temperature and pressure, and the temperature a
pressure stands for in it (refrigerant.py); the figure of one poll and the sums
of many, added up by time (cop_estimate.py); and the marker, which is no power
on Modbus, on the display or in the sums made of it.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from conftest import COMPONENT, load

STOCKHOLM = ZoneInfo("Europe/Stockholm")


class FakeStore:
    def __init__(self, data=None) -> None:
        self.data = data
        self.delays: list[float] = []

    async def async_load(self):
        return self.data

    async def async_save(self, data):
        self.data = data

    def async_delay_save(self, maker, delay):
        self.delays.append(delay)
        self.data = maker()


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture(scope="module")
def refrigerant():
    return load("refrigerant")


@pytest.fixture(scope="module")
def estimate_mod():
    return load("cop_estimate")


@pytest.fixture(scope="module")
def integrate():
    return load("integrate")


def _local(hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, 15, hour, minute, second, tzinfo=STOCKHOLM).astimezone(UTC)


# ------------------------------------------------------------ the refrigerant


def test_a_pressure_is_the_temperature_the_display_prints_beside_it(refrigerant):
    """The pairs two houses' displays showed, each on its own refrigerant's line."""
    # PT, an EcoAir 420 at rest: 14.9 °C / 6.5 bar. R407C.
    assert refrigerant.dew_temperature("R407C", 6.5) == pytest.approx(14.9, abs=0.3)
    # VSH, an EcoAir 720M at work: -6.8 °C / 2.8 bar and 53.2 °C / 17.3 bar. Propane.
    assert refrigerant.dew_temperature("R290", 2.8) == pytest.approx(-6.8, abs=0.3)
    assert refrigerant.dew_temperature("R290", 17.3) == pytest.approx(53.2, abs=0.3)
    # The same 17.3 bar is another temperature altogether in the others.
    assert refrigerant.dew_temperature("R407C", 17.3) == pytest.approx(46.6, abs=0.3)
    assert refrigerant.dew_temperature("R410A", 17.3) == pytest.approx(28.8, abs=0.3)


def test_no_temperature_without_a_curve_or_a_pressure(refrigerant):
    assert refrigerant.dew_temperature(None, 6.5) is None
    assert refrigerant.dew_temperature("R22", 6.5) is None
    assert refrigerant.dew_temperature("R407C", None) is None
    assert refrigerant.dew_temperature("R407C", "6.5") is None
    assert refrigerant.dew_temperature("R407C", True) is None
    assert refrigerant.dew_temperature("R407C", -1.0) is None


def test_the_display_names_the_refrigerant_once_the_compressor_runs(refrigerant):
    assert refrigerant.identify([(-6.8, 2.8), (53.2, 17.3)]) == "R290"
    assert refrigerant.identify([(4.0, 4.3), (56.3, 22.2)]) == "R407C"
    assert refrigerant.identify([(0.0, 7.0), (30.0, 17.8)]) == "R410A"


def test_a_heat_pump_at_rest_names_none(refrigerant):
    """Both sides at 6.5 bar: R407C and propane lie a degree apart there, too close to call."""
    assert refrigerant.identify([(14.9, 6.5), (15.4, 6.6)]) is None
    assert abs(
        refrigerant.dew_temperature("R407C", 6.5) - refrigerant.dew_temperature("R290", 6.5)
    ) < refrigerant.TOLERANCE
    assert refrigerant.identify([]) is None
    assert refrigerant.identify([(None, None), ("x", 17.3)]) is None


def test_no_two_lines_can_both_hold_a_telling_pair(refrigerant):
    """From the telling pressure up, every two lines are more than two tolerances apart."""
    names = sorted(refrigerant.CURVES)
    for tenths in range(int(refrigerant.MIN_TELLING_PRESSURE * 10), 300):
        temperatures = [refrigerant.dew_temperature(name, tenths / 10) for name in names]
        for i, first in enumerate(temperatures):
            for second in temperatures[i + 1:]:
                assert abs(first - second) > 2 * refrigerant.TOLERANCE, tenths / 10


def test_a_pair_on_no_line_names_none(refrigerant):
    assert refrigerant.identify([(40.0, 17.3)]) is None


# ------------------------------------------------------------ one poll

#: PT's EcoAir 420 at work on a mild morning: 4.3 and 22.2 bar.
AT_WORK = {"hp1_low_pressure": 4.3, "hp1_high_pressure": 22.2}


def _figure(refrigerant, low=4.3, high=22.2, name="R407C") -> float:
    evaporating = refrigerant.dew_temperature(name, low)
    condensing = refrigerant.dew_temperature(name, high)
    return 0.5 * (condensing + 273.15) / (condensing - evaporating)


def test_a_poll_with_the_compressor_running_is_half_of_carnot_for_one_unit_of_time(
    estimate_mod, refrigerant
):
    heat, weight = estimate_mod.pressure_pair(AT_WORK, "R407C", running=True)
    assert weight == 1.0
    assert heat == pytest.approx(_figure(refrigerant))
    # About 3.2 on that morning, where half of Carnot from the display read 3.26.
    assert 3.0 < heat < 3.4


def test_at_rest_in_a_defrost_and_before_the_status_is_known(estimate_mod):
    assert estimate_mod.pressure_pair(AT_WORK, "R407C", running=False) == (0.0, 0.0)
    # A defrost counts its time and no heat, as it counts its electricity elsewhere.
    assert estimate_mod.pressure_pair(AT_WORK, "R407C", running=True, defrosting=True) == (
        0.0, 1.0,
    )
    assert estimate_mod.pressure_pair(AT_WORK, "R407C", running=None) is None
    # Running, but a pressure that is no reading, or a refrigerant not known.
    assert estimate_mod.pressure_pair({"hp1_low_pressure": 4.3}, "R407C", running=True) is None
    assert estimate_mod.pressure_pair(AT_WORK, None, running=True) is None
    # Two pressures too close for a circuit at work: a start caught half way.
    equal = {"hp1_low_pressure": 6.5, "hp1_high_pressure": 7.5}
    assert estimate_mod.pressure_pair(equal, "R407C", running=True) == (0.0, 1.0)


def test_the_pairs_are_found_as_the_rows_ending_in_one_and_two(estimate_mod, const):
    def row(label, key):
        return const.SlowValue(key=key, label=label, page=42, screen=138, fmt="%.1f",
                               var_indices=[1], unit=None)

    page = const.SlowPage(page=42, title="Kompressor VP1", screens=[138])
    page.values = [
        row("Förångning °C/bar 1", "evap"), row("Förångning °C/bar 2", "evap_bar"),
        row("Kondensering °C/bar 1", "cond"), row("Kondensering °C/bar 2", "cond_bar"),
    ]
    pairs = estimate_mod.find_refrigerant_pairs([page])
    assert [(t.key, p.key) for t, p in pairs] == [("evap", "evap_bar"), ("cond", "cond_bar")]
    data = {"evap": 4.0, "evap_bar": 4.3, "cond": 56.3, "cond_bar": 22.2}
    assert estimate_mod.circuit_pairs(data, pairs) == [(4.0, 4.3), (56.3, 22.2)]
    assert estimate_mod.circuit_pairs(None, pairs) == [(None, None), (None, None)]
    page.values = page.values[:3]
    assert estimate_mod.find_refrigerant_pairs([page]) is None


# ------------------------------------------------------------ the sums, by time


def _runtime(estimate_mod, integrate, *, refrigerant="R407C", data=None, running=False,
             defrosting=False, pairs=True, inverter_kwh=0.0, seen=(), panel=None):
    measured = integrate.EstimateIntegrator(FakeStore(), zone=STOCKHOLM)
    carnot = integrate.EstimateIntegrator(FakeStore(), zone=STOCKHOLM)
    if inverter_kwh:
        carnot.note(_local(5), 3.0, inverter_kwh * 2)
        carnot.note(_local(5, 30), 3.0, inverter_kwh * 2)
    return SimpleNamespace(
        heat_estimate=measured,
        carnot_estimate=carnot,
        pressure_estimate=integrate.EstimateIntegrator(FakeStore(), zone=STOCKHOLM),
        refrigerant=refrigerant,
        refrigerant_pairs=((1, 2), (3, 4)) if pairs else None,
        # What the i550 Pro has: the rows are there, the inverter's reads zero.
        refrigerant_rows=(SimpleNamespace(key="evap"), SimpleNamespace(key="cond")),
        inverter_power=SimpleNamespace(key="motor"),
        power_out=SimpleNamespace(key="out"),
        web=SimpleNamespace(data=panel or {}, last_read=lambda key: None),
        seen=SimpleNamespace(keys=set(seen)),
        modbus=SimpleNamespace(data=data or {}, last_update_success=True),
        transitions=SimpleNamespace(running=running, defrosting=defrosting),
    )


def _run_for(estimate_mod, runtime, start, minutes, data=AT_WORK, *, running=True,
             defrosting=False):
    """Polls every 30 seconds for ``minutes``, as the Modbus coordinator would note them."""
    for step in range(minutes * 2 + 1):
        pair = estimate_mod.pressure_pair(
            data, runtime.refrigerant, running=running, defrosting=defrosting
        )
        runtime.pressure_estimate.note(start + timedelta(seconds=30 * step), *pair)


def test_a_heat_pump_with_nothing_to_weigh_by_gets_the_pressures_figure(
    estimate_mod, integrate, refrigerant
):
    runtime = _runtime(estimate_mod, integrate)
    assert estimate_mod.uses_pressure(runtime)
    _run_for(estimate_mod, runtime, _local(6), 40)
    for span in ("day", "lifetime"):
        result = estimate_mod.estimate_for(runtime, span, _local(8))
        assert result.value == round(_figure(refrigerant), 2)
        assert (result.reason, result.basis) == (None, "carnot_pressure")
        assert result.electric_hours == pytest.approx(40 / 60)


def test_a_run_and_a_rest_weigh_the_run_alone(estimate_mod, integrate, refrigerant):
    """Forty minutes at work and twenty at rest read as the forty: rest is no time at work."""
    runtime = _runtime(estimate_mod, integrate)
    _run_for(estimate_mod, runtime, _local(6), 40)
    _run_for(estimate_mod, runtime, _local(6, 40, 30), 20, running=False)
    result = estimate_mod.estimate_for(runtime, "day", _local(8))
    # The one interval between the last poll at work and the first at rest is
    # shared by the trapezoid, heat and time alike, so the quotient holds.
    assert result.value == round(_figure(refrigerant), 2)


def test_colder_out_and_a_defrost_lower_the_days_figure(estimate_mod, integrate, refrigerant):
    mild = _runtime(estimate_mod, integrate)
    _run_for(estimate_mod, mild, _local(6), 60)
    cold = _runtime(estimate_mod, integrate)
    frost = {"hp1_low_pressure": 2.6, "hp1_high_pressure": 22.2}
    _run_for(estimate_mod, cold, _local(6), 60, frost)
    assert (
        estimate_mod.estimate_for(cold, "day", _local(8)).value
        < estimate_mod.estimate_for(mild, "day", _local(8)).value
    )
    defrosted = _runtime(estimate_mod, integrate)
    _run_for(estimate_mod, defrosted, _local(6), 50)
    _run_for(estimate_mod, defrosted, _local(6, 50, 30), 9, defrosting=True)
    assert (
        estimate_mod.estimate_for(defrosted, "day", _local(8)).value
        < estimate_mod.estimate_for(mild, "day", _local(8)).value
    )


def test_the_single_reading_follows_the_poll(estimate_mod, integrate, refrigerant):
    running = _runtime(estimate_mod, integrate, data=AT_WORK, running=True)
    result = estimate_mod.estimate_for(running, "now", _local(8))
    assert (result.value, result.basis) == (round(_figure(refrigerant), 2), "carnot_pressure")
    resting = _runtime(estimate_mod, integrate, data=AT_WORK, running=False)
    result = estimate_mod.estimate_for(resting, "now", _local(8))
    assert (result.value, result.reason) == (None, estimate_mod.AT_REST)
    failed = _runtime(estimate_mod, integrate, data=AT_WORK, running=True)
    failed.modbus.last_update_success = False
    assert estimate_mod.estimate_for(failed, "now", _local(8)).reason == estimate_mod.SILENT


def test_sums_of_rest_alone_say_the_compressor_has_not_run(estimate_mod, integrate):
    runtime = _runtime(estimate_mod, integrate)
    _run_for(estimate_mod, runtime, _local(6), 30, running=False)
    result = estimate_mod.estimate_for(runtime, "day", _local(8))
    assert (result.value, result.reason) == (None, estimate_mod.NOT_RUN)


def test_without_the_refrigerant_the_reason_says_what_is_missing(estimate_mod, integrate):
    waiting = _runtime(estimate_mod, integrate, refrigerant=None)
    result = estimate_mod.estimate_for(waiting, "day", _local(8))
    assert (result.value, result.reason, result.basis) == (
        None, estimate_mod.NO_REFRIGERANT, "carnot_pressure",
    )


def test_without_the_displays_pairs_the_old_reasons_stand(estimate_mod, integrate):
    """The refrigerant cannot be known, so the figure is the one it was, with its reason."""
    runtime = _runtime(estimate_mod, integrate, pairs=False)
    assert not estimate_mod.uses_pressure(runtime)
    assert estimate_mod.estimate_for(runtime, "now", _local(8)).basis == "carnot"


def test_a_heat_pump_with_an_inverter_keeps_the_figure_weighed_by_energy(
    estimate_mod, integrate
):
    runtime = _runtime(estimate_mod, integrate, inverter_kwh=1.0)
    _run_for(estimate_mod, runtime, _local(6), 40)
    assert not estimate_mod.uses_pressure(runtime)
    assert estimate_mod.uses_carnot(runtime)
    assert estimate_mod.estimate_for(runtime, "lifetime", _local(8)).basis == "carnot"
    # And a runtime from before the sums of the pressures existed has none.
    del runtime.pressure_estimate
    assert not estimate_mod.uses_pressure(runtime)


def test_an_inverter_that_has_ever_shown_a_power_is_one(estimate_mod, integrate):
    """Now, in what the installation has seen, or in the sums: any of the three."""
    # At the very first harvest of a new installation, before any sum.
    first = _runtime(estimate_mod, integrate, panel={"motor": 2.0})
    assert not estimate_mod.uses_pressure(first)
    # At rest after a restart: the record of what has been other than zero.
    resting = _runtime(estimate_mod, integrate, panel={"motor": 0.0}, seen={"motor"})
    assert not estimate_mod.uses_pressure(resting)
    # A row that reads zero and always has is the EcoAir 420's.
    fixed = _runtime(estimate_mod, integrate, panel={"motor": 0.0}, seen={"evap"})
    assert estimate_mod.uses_pressure(fixed)
    # No inverter row on the page at all is nothing to weigh by either.
    fixed.inverter_power = None
    assert estimate_mod.uses_pressure(fixed)


def test_the_diagnostics_say_the_basis_the_refrigerant_and_the_hours(estimate_mod, integrate):
    runtime = _runtime(estimate_mod, integrate)
    _run_for(estimate_mod, runtime, _local(6), 30)
    section = estimate_mod.estimate_section(runtime, _local(8))
    assert (section["basis"], section["refrigerant"]) == ("carnot_pressure", "R407C")
    assert section["pressure"]["lifetime"]["electric_kwh"] == 0.5  # hours at work
    assert section["pressure"]["today"] == section["pressure"]["lifetime"]


def test_the_method_and_the_reasons_have_their_words(estimate_mod):
    explanations = load("explanations")
    assert estimate_mod.METHOD_PRESSURE == (
        "Carnot ur köldmediekretsens tryck, tidsviktad, approximation"
    )
    reasons = explanations.ESTIMATE_REASONS
    assert str(reasons[estimate_mod.AT_REST]) == "kompressorn står stilla"
    assert reasons[estimate_mod.AT_REST].en == "the compressor stands still"
    assert "Förångning" in str(reasons[estimate_mod.NO_REFRIGERANT])
    for key in ("cop_estimate_day", "cop_estimate_lifetime", "cop_estimate_now"):
        text = explanations.DERIVED[key]
        assert "fast varvtal" in str(text) and "fixed speed" in text.en
        assert "tryck" in str(text) and "pressures" in text.en


# ------------------------------------------------------------ what is kept


def test_the_refrigerant_is_kept_with_the_sums_and_an_old_store_has_none(integrate):
    store = FakeStore()
    sums = integrate.EstimateIntegrator(store, zone=STOCKHOLM)
    run(sums.async_load())
    assert sums.extra == {} and "extra" not in sums.as_dict()
    sums.extra["refrigerant"] = "R407C"
    sums.note(_local(6), 3.2, 1.0)
    sums.note(_local(6, 0, 30), 3.2, 1.0)
    sums.save_now()
    assert store.delays == [0]
    again = integrate.EstimateIntegrator(FakeStore(store.data), zone=STOCKHOLM)
    run(again.async_load())
    assert again.extra == {"refrigerant": "R407C"}
    # The sums are written down rounded, to a watt hour and a third of a second.
    assert again.lifetime() == pytest.approx(sums.lifetime(), abs=1e-3)


def test_set_up_reads_keeps_and_saves_as_the_module_says():
    """The wiring, which only a real core runs: held here to what it rests on."""
    source = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    block = source.split("runtime.refrigerant_pairs = find_refrigerant_pairs(pages)")[1]
    block = block.split("runtime.starts_per_day")[0]
    assert '_cop_estimate_pressure"' in block
    assert "kept if kept in REFRIGERANT_CURVES else None" in block
    assert "identify_refrigerant(circuit_pairs(web.data, pairs))" in block
    # The polls come every half minute: the sums are written at a pace of
    # their own, never by save_soon, which every call would put off again.
    assert "save_soon" not in block and "PRESSURE_SAVE_SECONDS" in block
    assert "modbus.async_add_listener(_pressure)" in block
    assert "running=watch.running" in block


# ------------------------------------------------------------ the marker


def test_sixty_five_and_a_half_kilowatts_is_no_power_on_modbus(modbus_api, const):
    description = next(d for d in const.MODBUS_SENSORS if d.key == "hp1_power")
    assert modbus_api.decode_reading(description, {description.address: 655}).value is None
    assert modbus_api.decode_reading(description, {description.address: 21}).value == 2.1
    assert modbus_api.decode_reading(description, {description.address: 654}).value == 65.4
    # A temperature of 65.5 °C is a temperature.
    flow = next(d for d in const.MODBUS_SENSORS if d.key == "hs1_flow")
    assert modbus_api.decode_reading(flow, {flow.address: 655}).value == 65.5


def test_nor_on_the_display(catalogue, const):
    def row(unit, scale=0.1):
        return const.SlowValue(key="p42_s138_v124", label="Tillförd effekt", page=42,
                               screen=138, fmt="%.1f", var_indices=[0], unit=unit, scale=scale)

    assert catalogue.numeric_value(row("kW"), [655]) is None
    assert catalogue.numeric_value(row("kW"), [21]) == 2.1
    assert catalogue.numeric_value(row("°C"), [655]) == 65.5
    assert catalogue.numeric_value(row("kW", scale=1.0), [655]) == 655.0


def test_a_row_that_reads_the_marker_leaves_nothing_standing(catalogue, const):
    """Told from a row that is merely silent, which keeps its last value until it is stale."""
    def row(key, unit="kW", scale=0.1, indices=(0,)):
        return const.SlowValue(key=key, label="Tillförd effekt", page=42, screen=138,
                               fmt="%.1f", var_indices=list(indices), unit=unit, scale=scale)

    assert catalogue.reads_power_marker(row("in"), [655]) is True
    assert catalogue.reads_power_marker(row("in"), [21]) is False
    assert catalogue.reads_power_marker(row("in"), []) is False
    assert catalogue.reads_power_marker(row("in"), [9999]) is False
    assert catalogue.reads_power_marker(row("t", unit="°C"), [655]) is False
    # What a store from before the marker was known comes back with.
    page = const.SlowPage(page=42, title="Kompressor VP1", screens=[138])
    page.values = [row("in"), row("out"), row("t", unit="°C")]
    kept = {"in": 65.5, "out": 0.0, "t": 65.5}
    assert catalogue.marked_powers([page], kept) == ["in"]
    source = (COMPONENT / "coordinator.py").read_text(encoding="utf-8")
    assert source.count("elif reads_power_marker(value, raw):") == 2
    assert "for key in marked_powers(pages, self.data):" in source
    # And the sums take a pair of one harvest only, never a fresh heat
    # beside a supplied power left from an earlier one.
    setup = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    assert "web.last_read(power_in_key) != web.last_read(power_out_key)" in setup


def test_sums_that_end_in_the_marker_start_again(integrate):
    """PT's store: fifteen hours of 65.5 kW, 950 kWh that nothing ever used."""
    stored = {
        "out": 0.0, "in": 950.4, "hours": 14.51,
        "last": ["2026-12-15T05:46:53+00:00", 0.0, 65.5],
    }
    sums = integrate.PowerIntegrator(FakeStore(stored))
    run(sums.async_load())
    assert sums.totals == (None, None) and sums.hours == 0.0
    # The next real pair is a baseline, and the one after it the first energy.
    assert sums.note(_local(8), 0.0, 2.0) is False
    assert sums.note(_local(8, 30), 0.0, 2.0) is True
    assert sums.totals == (0.0, 1.0)
    honest = {"out": 12.0, "in": 4.0, "hours": 2.0, "last": ["2026-12-15T05:46:53+00:00", 6.0, 2.0]}
    kept = integrate.PowerIntegrator(FakeStore(honest))
    run(kept.async_load())
    assert kept.totals == (12.0, 4.0)
