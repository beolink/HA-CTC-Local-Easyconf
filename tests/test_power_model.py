"""The electricity of a heat pump with a compressor of fixed speed, learnt or typed, without HA.

Such a heat pump measures nothing it draws. power_model.py gives it a figure
from the source the owner picks: a meter of its own, the house's meter, which
shows the heat pump as a step each time the compressor starts and stops, or a
rated power. These tests hold the reading of a step off the house's meter and
everything that makes a change no step; the line through the steps, its slope
and what it leaves out; and the powers and sums made of it. The figures are
those PT's EcoAir 420 gave: about 5.7 kW at a condensing temperature of 55 °C
and 6.3 kW at 62 °C.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import load

STOCKHOLM = ZoneInfo("Europe/Stockholm")
T0 = datetime(2026, 12, 15, 6, 0, tzinfo=UTC)


class FakeStore:
    def __init__(self, data=None) -> None:
        self.data = data

    async def async_load(self):
        return self.data

    async def async_save(self, data):
        self.data = data

    def async_delay_save(self, maker, _delay):
        self.data = maker()


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture(scope="module")
def pm():
    return load("power_model")


def _at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def _house(pm, *, base=1.2, pump=5.7, change_at=600, start=True, until=1200, every=30,
           condensing=56.0, noise=None, immersion=None, extra=None):
    """A watch fed a house that draws ``base`` and a heat pump that changes at ``change_at``.

    Returns the watch and the steps its polls handed over. ``noise`` adds to the
    house's draw by reading, ``immersion`` gives the heater's draw by second,
    ``extra`` another load in the house by second.
    """
    watch = pm.StepWatch()
    steps = []
    readings = iter(noise or [])
    for second in range(0, until + 1, every):
        on = (second >= change_at) == start
        # A meter reports a little after the fact, as Ferroamp's does.
        draw = base + (pump if on else 0.0) + next(readings, 0.0)
        if extra is not None:
            draw += extra(second)
        watch.meter(_at(second), draw)
        step = watch.poll(
            _at(second + 1), on, condensing if on or not start else 15.0,
            immersion(second) if immersion else 0.0,
        )
        if step is not None:
            steps.append(step)
    return watch, steps


# ------------------------------------------------------------ one step


def test_a_start_shows_as_the_step_in_what_the_house_draws(pm):
    watch, steps = _house(pm)
    (step,) = steps
    assert step.kind == "start" and step.kw == pytest.approx(5.7)
    assert step.condensing == 56.0
    assert watch.last_miss is None


def test_a_stop_is_read_just_before_it(pm):
    _watch, steps = _house(pm, start=False, pump=6.3, condensing=62.0)
    (step,) = steps
    assert step.kind == "stop" and step.kw == pytest.approx(6.3)
    # The condensing temperature of the run that ended, not of the rest after it.
    assert step.condensing == 62.0


def test_nothing_is_read_before_the_window_after_the_change_has_passed(pm):
    _watch, steps = _house(pm, until=600 + pm.AFTER_START[1] - 60)
    assert steps == []


def test_an_unsteady_house_gives_no_step(pm):
    """The oven cycling through both windows: the step would be its noise."""
    noise = [0.0, 2.5] * 40
    watch, steps = _house(pm, noise=noise)
    assert steps == [] and watch.last_miss == "house_unsteady"


def test_a_meter_that_reports_every_five_minutes_cannot_show_a_step(pm):
    watch = pm.StepWatch()
    steps = []
    for second in range(0, 1201, 30):
        on = second >= 600
        if second % 300 == 0:
            watch.meter(_at(second), 1.2 + (5.7 if on else 0.0))
        step = watch.poll(_at(second + 1), on, 56.0)
        if step is not None:
            steps.append(step)
    assert steps == [] and watch.last_miss == "meter_too_slow"


def test_the_immersion_heater_changing_beside_it_gives_no_step(pm):
    watch, steps = _house(pm, immersion=lambda s: 3.0 if s >= 630 else 0.0,
                          extra=lambda s: 3.0 if s >= 630 else 0.0)
    assert steps == [] and watch.last_miss == "immersion_changed"


def test_two_changes_close_together_give_neither(pm):
    watch = pm.StepWatch()
    steps = []
    for second in range(0, 1501, 30):
        on = 600 <= second < 780
        watch.meter(_at(second), 1.2 + (5.7 if on else 0.0))
        step = watch.poll(_at(second + 1), on, 56.0)
        if step is not None:
            steps.append(step)
    assert steps == [] and watch.last_miss == "too_close"


def test_a_status_that_is_not_known_is_no_change(pm):
    watch = pm.StepWatch()
    for second in range(0, 1201, 30):
        watch.meter(_at(second), 1.2 + (5.7 if second >= 600 else 0.0))
        running = None if second == 570 else second >= 600
        assert watch.poll(_at(second + 1), running, 56.0) is None


def test_a_change_with_nothing_drawn_is_no_step(pm):
    """Whatever started, it was not on this meter: the meter of another house, say."""
    watch, steps = _house(pm, pump=0.05)
    assert steps == [] and watch.last_miss == "no_step"


# ------------------------------------------------------------ the line


def _step(pm, kw, condensing, minutes=0, kind="start"):
    return pm.Step(T0 + timedelta(minutes=minutes), kind, condensing, kw)


def test_no_line_without_steps_or_a_rated_power(pm):
    model = pm.PowerModel()
    assert model.level is None and model.power(55.0) is None
    assert pm.PowerModel(rated=0).rated is None


def test_a_rated_power_is_the_height_until_three_steps_are_learnt(pm):
    model = pm.PowerModel(rated=6.0)
    assert model.power(55.0) == pytest.approx(6.0)
    # Two per cent more for each degree the condensing temperature is higher.
    assert model.power(60.0) == pytest.approx(6.0 * 1.10)
    model.add(_step(pm, 5.6, 55.0))
    model.add(_step(pm, 5.7, 55.0))
    assert not model.learnt and model.level == 6.0
    model.add(_step(pm, 5.8, 55.0))
    assert model.learnt and model.level == pytest.approx(5.7)


def test_the_height_is_the_median_brought_to_the_reference(pm):
    model = pm.PowerModel()
    for kw, condensing in ((5.7, 55.0), (5.7 * 1.14, 62.0), (5.7 * 0.9, 50.0)):
        model.add(_step(pm, kw, condensing))
    assert model.level == pytest.approx(5.7, rel=1e-3)
    assert model.slope == pm.DEFAULT_SLOPE


def test_enough_steps_over_enough_degrees_give_the_heat_pumps_own_slope(pm):
    """PT's EcoAir 420: starts near 56 °C and 5.65 kW, stops near 62 °C and 6.3 kW."""
    model = pm.PowerModel()
    for i in range(8):
        model.add(_step(pm, 5.65 + 0.02 * (i % 3), 55.5 + 0.2 * (i % 3), i * 60))
        model.add(_step(pm, 6.25 + 0.03 * (i % 3), 61.5 + 0.3 * (i % 3), i * 60 + 40, "stop"))
    # 0.6 kW over 6 degrees on 5.9 kW: about 1.7 per cent per degree.
    assert model.slope == pytest.approx(0.017, abs=0.003)
    assert model.power(55.0) == pytest.approx(5.6, abs=0.1)
    assert model.power(62.0) == pytest.approx(6.3, abs=0.1)
    # Steps that all lie at one temperature say nothing of a slope.
    flat = pm.PowerModel()
    for i in range(20):
        flat.add(_step(pm, 5.7, 55.0 + 0.1 * (i % 2), i))
    assert flat.slope == pm.DEFAULT_SLOPE


def test_a_slope_the_steps_mislead_to_is_held_within_bounds(pm):
    model = pm.PowerModel()
    for i in range(10):
        model.add(_step(pm, 5.0, 50.0, i))
        model.add(_step(pm, 5.0 * 1.2, 55.0 + 0.01 * i, i + 30))
    assert pm.SLOPE_BOUNDS[0] <= model.slope <= pm.SLOPE_BOUNDS[1]


def test_a_step_far_from_the_line_is_something_else_switching(pm):
    """Three of PT's thirteen stops were 3 kW too large: another load went off with it."""
    model = pm.PowerModel()
    for i in range(6):
        assert model.add(_step(pm, 6.3 + 0.05 * (i % 2), 62.0, i * 60, "stop"))
    assert model.add(_step(pm, 9.1, 62.5, 400, "stop")) is False
    assert model.rejected == 1 and len(model.steps) == 6
    assert model.add(_step(pm, 6.2, 61.5, 460, "stop")) is True


def test_one_taken_on_trust_before_there_was_a_line_is_dropped_later(pm):
    model = pm.PowerModel()
    model.add(_step(pm, 6.3, 62.0, 0, "stop"))
    assert model.add(_step(pm, 9.5, 62.0, 60, "stop")) is True
    for i in range(4):
        model.add(_step(pm, 6.3, 62.0, 120 + 60 * i, "stop"))
    assert [round(step.kw, 1) for step in model.steps] == [6.3] * 5
    assert model.rejected == 1


def test_only_the_last_steps_are_kept(pm):
    model = pm.PowerModel()
    for i in range(pm.MAX_STEPS + 30):
        model.add(_step(pm, 5.7, 55.0, i))
    assert len(model.steps) == pm.MAX_STEPS
    assert model.steps[-1].at == T0 + timedelta(minutes=pm.MAX_STEPS + 29)


def test_the_line_comes_back_as_it_was_written_and_junk_leaves_it_empty(pm):
    model = pm.PowerModel(rated=6.0)
    for i in range(4):
        model.add(_step(pm, 5.7 + 0.01 * i, 55.0 + i, i))
    again = pm.PowerModel()
    again.load(model.as_dict())
    assert again.level == pytest.approx(model.level, abs=1e-3)
    assert [step.kind for step in again.steps] == ["start"] * 4
    for junk in (None, [], {"steps": [["not a time", "start", 55, 5]]}, {"steps": "x"}):
        empty = pm.PowerModel()
        empty.load(junk)
        assert empty.steps == []


def test_the_line_as_the_attributes_show_it(pm):
    model = pm.PowerModel()
    assert model.section()["power_at_reference_kw"] is None
    for i in range(3):
        model.add(_step(pm, 5.7, 55.0, i))
    section = model.section()
    assert section["steps"] == 3 and section["power_at_reference_kw"] == 5.7
    assert section["reference_condensing_c"] == 55.0
    assert section["slope_percent_per_degree"] == 2.0
    assert section["last_step_kw"] == 5.7


# ------------------------------------------------------------ the power now


def test_a_power_entitys_state_in_kilowatts(pm):
    assert pm.kilowatts("7034.4", "W") == pytest.approx(7.0344)
    assert pm.kilowatts("5.7", "kW") == 5.7
    assert pm.kilowatts("5.7", "A") is None
    assert pm.kilowatts("unavailable", "W") is None
    assert pm.kilowatts(None, "W") is None
    assert pm.kilowatts("nan", "W") is None


def test_what_the_heat_pump_draws_by_each_source(pm):
    model = pm.PowerModel(rated=5.7)
    args = {"running": True, "condensing": 55.0, "model": model, "meter_kw": 5.9}
    assert pm.electric_now("meter", **args) == 5.9
    assert pm.electric_now("house", **args) == pytest.approx(5.7)
    assert pm.electric_now("rated", **args) == pytest.approx(5.7)
    assert pm.electric_now("none", **args) is None
    # At rest the line gives nothing; a meter of the heat pump's own its standby.
    resting = {**args, "running": False, "meter_kw": 0.03}
    assert pm.electric_now("house", **resting) == 0.0
    assert pm.electric_now("meter", **resting) == 0.03
    assert pm.electric_now("house", **{**args, "running": None}) is None
    assert pm.electric_now("meter", **{**args, "meter_kw": None}) is None


# ------------------------------------------------------------ the sums


def _estimate(pm, source, rated=None, data=None):
    sums = load("integrate").EstimateIntegrator(FakeStore(data), zone=STOCKHOLM)
    run(sums.async_load())
    return pm.EnergyEstimate(source, sums, rated), sums


def test_a_rated_power_and_the_circuits_figure_give_power_heat_and_their_sums(pm):
    energy, sums = _estimate(pm, "rated", rated=5.7)
    for i in range(121):
        energy.poll(_at(30 * i), running=True, condensing=55.0, share=3.0)
    assert energy.now.electric == pytest.approx(5.7)
    assert energy.now.heat == pytest.approx(17.1)
    assert energy.now.reason is None
    heat, electric = energy.totals()
    # An hour at work: 5.7 kWh in and three times that out.
    assert (heat, electric) == (pytest.approx(17.1), pytest.approx(5.7))
    assert sums.lifetime().hours == pytest.approx(1.0)


def test_at_rest_and_in_a_defrost(pm):
    energy, _sums = _estimate(pm, "rated", rated=5.7)
    energy.poll(_at(0), running=False, condensing=None, share=0.0)
    assert (energy.now.electric, energy.now.heat) == (0.0, 0.0)
    # A defrost draws and gives nothing: the figure of the poll is zero.
    energy.poll(_at(30), running=True, condensing=40.0, share=0.0)
    assert energy.now.electric > 0 and energy.now.heat == 0.0


def test_the_reasons_there_is_no_figure(pm):
    learning, _ = _estimate(pm, "house")
    learning.poll(_at(0), running=True, condensing=55.0, share=3.0)
    assert (learning.now.electric, learning.now.reason) == (None, pm.LEARNING)
    assert learning.totals() == (None, None)
    typed, _ = _estimate(pm, "rated")
    typed.poll(_at(0), running=True, condensing=55.0, share=3.0)
    assert typed.now.reason == pm.NO_RATED
    quiet, _ = _estimate(pm, "meter")
    quiet.poll(_at(0), running=True, condensing=55.0, share=3.0)
    assert quiet.now.reason == pm.METER_QUIET
    inverter, _ = _estimate(pm, "rated", rated=5.7)
    inverter.poll(_at(0), running=True, condensing=55.0, share=3.0, fixed_speed=False)
    assert inverter.now.reason == pm.HAS_INVERTER
    unknown, _ = _estimate(pm, "rated", rated=5.7)
    unknown.poll(_at(0), running=None, condensing=55.0, share=None)
    assert unknown.now.reason == pm.STATUS_UNKNOWN
    blind, _ = _estimate(pm, "rated", rated=5.7)
    blind.poll(_at(0), running=True, condensing=None, share=None)
    assert blind.now.reason == pm.NO_CIRCUIT


def test_a_meter_of_the_heat_pumps_own_is_the_power_and_goes_quiet_with_age(pm):
    energy, _sums = _estimate(pm, "meter")
    energy.meter(_at(0), 5.9)
    energy.poll(_at(20), running=True, condensing=55.0, share=3.0, fixed_speed=False)
    assert energy.now.electric == 5.9 and energy.now.heat == pytest.approx(17.7)
    # The electricity is known without the circuit; the heat is not.
    energy.poll(_at(50), running=True, condensing=None, share=None)
    assert energy.now.electric == 5.9 and energy.now.heat is None
    assert energy.now.reason == pm.NO_CIRCUIT
    energy.poll(_at(20 + pm.METER_SILENT.total_seconds() + 60), running=True,
                condensing=55.0, share=3.0)
    assert energy.now.reason == pm.METER_QUIET


def test_the_houses_meter_teaches_the_line_and_the_line_is_kept_with_the_sums(pm):
    energy, sums = _estimate(pm, "house")
    learnt = []
    # Half an hour at rest and half an hour at work, over and over: a poll
    # and a reading of the meter every half minute for five hours.
    for index in range(600):
        second = 30 * index
        on = (second // 1800) % 2 == 1
        energy.meter(_at(second), 1.2 + (5.7 if on else 0.0))
        step = energy.poll(_at(second + 1), running=on, condensing=56.0 if on else 15.0,
                           share=3.0 if on else 0.0)
        if step is not None:
            learnt.append(step)
    assert len(learnt) >= pm.MIN_STEPS
    assert energy.model.power(56.0) == pytest.approx(5.7, abs=0.05)
    assert sums.extra["power_model"]["steps"]
    # A restart finds the line where it was left.
    again = pm.EnergyEstimate("house", sums)
    assert again.model.level == pytest.approx(energy.model.level)
    section = again.section()
    assert section["source"] == "house" and section["line"]["steps"] == len(learnt)


def test_an_unknown_source_is_none(pm):
    energy, _sums = _estimate(pm, "something else")
    assert energy.source == "none"
    energy.poll(_at(0), running=True, condensing=55.0, share=3.0)
    assert energy.now == pm.Powers(None, None)


# ------------------------------------------------------------ the data sheet's line


def _sheet(level=5.13, slope=0.0141):
    return load("models").Line(level, slope)


def test_the_data_sheet_is_the_height_where_nothing_is_typed_or_learnt(pm):
    model = pm.PowerModel(datasheet=_sheet())
    assert model.basis == "datasheet"
    assert model.power(55.0) == pytest.approx(5.13)
    # Its own slope, not the default: 1.41 per cent a degree.
    assert model.power(65.0) == pytest.approx(5.13 * 1.141)
    # What the owner typed goes before the data sheet, and the steps before both.
    typed = pm.PowerModel(rated=6.0, datasheet=_sheet())
    assert typed.basis == "typed" and typed.power(55.0) == pytest.approx(6.0)
    for i in range(3):
        typed.add(_step(pm, 5.7, 55.0, i))
    assert typed.basis == "learnt" and typed.power(55.0) == pytest.approx(5.7)
    assert pm.PowerModel().basis is None


def test_a_step_far_from_the_data_sheet_is_not_this_heat_pump(pm):
    """From the first step on: a 2 kW pool pump or a 11 kW car charger is no EcoAir 420."""
    model = pm.PowerModel(datasheet=_sheet())
    assert model.add(_step(pm, 2.0, 55.0)) is False
    assert model.add(_step(pm, 11.0, 55.0, 1)) is False
    assert model.rejected == 2 and model.steps == []
    # The heat pump itself, a tenth above its data sheet, is kept.
    assert model.add(_step(pm, 5.7, 55.0, 2)) is True
    assert model.add(_step(pm, 6.3, 62.0, 3)) is True


def test_the_line_shows_what_it_rests_on_beside_the_data_sheet(pm):
    model = pm.PowerModel(datasheet=_sheet())
    section = model.section()
    assert section["basis"] == "datasheet"
    assert section["datasheet_power_at_reference_kw"] == 5.13
    assert section["power_at_reference_kw"] == 5.13
    for i in range(3):
        model.add(_step(pm, 5.7, 55.0, i))
    section = model.section()
    assert (section["basis"], section["power_at_reference_kw"]) == ("learnt", 5.7)
    assert section["datasheet_power_at_reference_kw"] == 5.13


def test_the_method_says_what_the_figure_rests_on_not_what_was_picked(pm):
    """With the house's meter the power is learnt only after three steps: until then the
    attribute names the data sheet or the typed figure it really comes from."""
    def estimate(source, rated=None, datasheet=None):
        sums = load("integrate").EstimateIntegrator(FakeStore(), zone=STOCKHOLM)
        run(sums.async_load())
        return pm.EnergyEstimate(source, sums, rated, datasheet)

    assert estimate("meter").method == "elmätare på värmepumpen"
    assert estimate("rated", rated=5.7).method == "angiven märkeffekt"
    assert estimate("rated", datasheet=_sheet()).method == "CTC:s datablad för modellen"
    assert estimate("rated").method == "ingen märkeffekt och inget datablad"
    assert estimate("none").method == ""

    house = estimate("house", datasheet=_sheet())
    assert house.method == "CTC:s datablad för modellen, tills husets elmätare har gett 3 steg"
    typed = estimate("house", rated=5.7, datasheet=_sheet())
    assert typed.method == "angiven märkeffekt, tills husets elmätare har gett 3 steg"
    assert estimate("house").method == "husets elmätare, färre än 3 steg ännu"
    for i in range(3):
        house.model.add(_step(pm, 5.7, 55.0, i))
    assert house.method == "inlärd av husets elmätare vid start och stopp"


def test_the_data_sheet_can_come_after_the_estimate_was_set_up(pm):
    """The display names the model in the background, after set-up: the line it
    brings is taken then, and what has been learnt is not touched by it."""
    sums = load("integrate").EstimateIntegrator(FakeStore(), zone=STOCKHOLM)
    run(sums.async_load())
    energy = pm.EnergyEstimate("house", sums)
    assert energy.model.basis is None
    assert energy.model.section()["datasheet_power_at_reference_kw"] is None
    energy.use_datasheet(_sheet())
    assert energy.model.basis == "datasheet" and energy.model.power(55.0) == pytest.approx(5.13)
    assert energy.method == "CTC:s datablad för modellen, tills husets elmätare har gett 3 steg"
    # From now on a step is held against it too.
    assert energy.model.add(_step(pm, 11.0, 55.0)) is False
    for i in range(3):
        energy.model.add(_step(pm, 5.7, 55.0, i + 1))
    assert energy.model.basis == "learnt"
    # A model the register does not hold takes the line away again, not the steps.
    energy.use_datasheet(None)
    section = energy.model.section()
    assert section["datasheet_power_at_reference_kw"] is None
    assert (section["basis"], section["steps"]) == ("learnt", 3)
    assert section["power_at_reference_kw"] == 5.7


def test_the_houses_meter_has_a_figure_from_the_first_poll_with_a_data_sheet(pm):
    sums = load("integrate").EstimateIntegrator(FakeStore(), zone=STOCKHOLM)
    run(sums.async_load())
    energy = pm.EnergyEstimate("house", sums, None, _sheet())
    energy.poll(_at(0), running=True, condensing=55.0, share=3.0)
    assert energy.now.electric == pytest.approx(5.13) and energy.now.reason is None
