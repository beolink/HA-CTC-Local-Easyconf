"""The electricity a heat pump with a compressor of fixed speed draws, where nothing measures it.

Such a heat pump, an EcoAir 420 for one, has no inverter to say what it draws
and no counter that fills: its supplied power reads CTC's marker for no value.
What it draws is not hard to know, though, because a compressor of fixed speed
is either on or off. Three ways, by what the house has (the option the owner
picks, const.POWER_SOURCES):

**A meter of its own** on the heat pump's supply. The meter is the power, and
nothing is learnt.

**The house's meter**, which most houses with a battery or solar panels have.
The heat pump is the largest thing in the house that switches, so each start
and each stop of the compressor shows as a step in what the house draws, and
the integration knows the moment of each from the status register. The step is
the heat pump's power at that moment, fan and charge pump included
(:class:`StepWatch`). On PT's EcoAir 420, 21 steps in fifteen hours lay between
5.3 and 6.6 kW, the starts around 5.65 kW at a condensing temperature of 56 °C
and the stops around 6.3 kW at 62 °C: a compressor works harder the higher it
has to lift. :class:`PowerModel` keeps the steps and reads a line through them,
the power against the condensing temperature, which then gives the power at
every poll with the compressor running. A step that coincides with something
else in the house switching, three of PT's thirteen stops were 3 kW too large,
is far from the line and left out.

**A rated power**, typed in, where the house has no meter at all. The same line
with the typed figure as its height, and rougher.

The heat is then the electricity times the coefficient of performance worked out
from the circuit's pressures (cop_estimate.pressure_pair), so the electricity is
about as good as the meter it was learnt from and the heat as rough as that
figure, which the sensors say.

Free of Home Assistant imports.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
import statistics
from typing import Any

#: Where the power comes from: const.POWER_SOURCES holds the same four.
SOURCE_NONE = "none"
SOURCE_METER = "meter"
SOURCE_HOUSE = "house"
SOURCE_RATED = "rated"
SOURCES = (SOURCE_NONE, SOURCE_METER, SOURCE_HOUSE, SOURCE_RATED)

#: The condensing temperature the line's height is given at, in °C: a flow of
#: about 50 °C, the middle of where a heat pump on radiators works.
REFERENCE = 55.0
#: How much more a compressor of fixed speed draws for each degree the
#: condensing temperature is higher, as a share of what it draws at the
#: reference. PT's EcoAir 420 gave 2.0 per cent per degree, which is also what
#: scroll compressors' data sheets give; used until the steps say otherwise.
DEFAULT_SLOPE = 0.02
#: A learnt slope outside these is the steps misleading, not the compressor.
SLOPE_BOUNDS = (0.005, 0.04)
#: The steps a slope of the heat pump's own takes: enough of them, over enough
#: degrees for a line to have a direction.
SLOPE_STEPS = 12
SLOPE_SPAN = 4.0
#: How many steps make a height worth showing, and how many are kept.
MIN_STEPS = 3
MAX_STEPS = 120
#: From this many steps on, one further than this from the line is something
#: else in the house switching at the same moment, and is left out.
OUTLIER_FROM = 6
OUTLIER = 0.25
#: Where the model's data sheet gives a line (models.datasheet_line), a step
#: outside these shares of it is not this heat pump at all, from the first
#: step on: the meter of something else, or a heat pump beside another load.
#: Wide, since the data sheet read a tenth low against the one heat pump both
#: were known for.
DATASHEET_BOUNDS = (0.6, 1.6)

#: The windows a step is read in, in seconds from the poll that saw the
#: compressor change. Before: well clear of the change, which a poll every
#: half minute places up to half a minute late. After a start: once the fan is
#: up and the pressures have built, since a compressor draws less in its first
#: minutes than the run it is the start of. After a stop: once the fan and the
#: pump have run on.
BEFORE = (240, 45)
AFTER_START = (150, 330)
AFTER_STOP = (60, 240)
#: When the condensing temperature of a step is read: with the window after a
#: start, and just before a stop.
START_READ = 240
STOP_READ = -60
#: A change closer than this to the one before has that one's windows in its own.
MIN_APART = 600
#: A window with fewer readings than this says nothing: a meter that reports
#: every few minutes cannot show a step.
MIN_READINGS = 3
#: How unsteady the house may be in a window, as a share of the step and in
#: kilowatts at the least, before the step is its noise.
NOISE_SHARE = 0.08
NOISE_FLOOR = 0.3
#: A step outside these is no heat pump the integration drives.
STEP_BOUNDS = (0.3, 40.0)
#: The immersion heater changing between the windows is a step of its own.
IMMERSION_CHANGE = 0.2
#: A condensing temperature below this is no circuit at work.
MIN_CONDENSING = 20.0
#: How long the meter's readings and the polls are kept: both windows and a margin.
KEEP = timedelta(seconds=BEFORE[0] + AFTER_START[1] + 120)
#: A meter of the heat pump's own that has said nothing for this long has no reading.
METER_SILENT = timedelta(minutes=10)

START = "start"
STOP = "stop"


@dataclass(frozen=True)
class Step:
    """One start or stop as the meter showed it: the power, and where on the line it lies."""

    at: datetime
    kind: str
    condensing: float
    kw: float

    def as_list(self) -> list[Any]:
        return [self.at.isoformat(), self.kind, round(self.condensing, 1), round(self.kw, 3)]


def kilowatts(state: Any, unit: Any) -> float | None:
    """A power entity's state in kilowatts, by its unit, or None where it is no power."""
    try:
        value = float(state)
    except (TypeError, ValueError):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    if unit == "kW":
        return value
    if unit == "W":
        return value / 1000
    return None


class PowerModel:
    """The line through the steps: the power against the condensing temperature.

    ``rated`` is the height the owner typed, in kilowatts at :data:`REFERENCE`,
    or None, and ``datasheet`` the line CTC's data sheet gives the model
    (models.Line), or None for a model the register does not hold. Until
    :data:`MIN_STEPS` have been learnt, and for good where nothing is learnt,
    the line's height is the typed one, else the data sheet's, and its slope
    the data sheet's where there is one.
    """

    def __init__(self, rated: float | None = None, datasheet: Any = None) -> None:
        self.rated = rated if rated and rated > 0 else None
        self.datasheet = datasheet
        self.steps: list[Step] = []
        #: The steps left out for lying too far from the line.
        self.rejected = 0

    # ------------------------------------------------------------ the line

    @property
    def learnt(self) -> bool:
        return len(self.steps) >= MIN_STEPS

    @property
    def basis(self) -> str | None:
        """What the line's height rests on: "learnt", "typed", "datasheet", or None without one."""
        if self.learnt:
            return "learnt"
        if self.rated is not None:
            return "typed"
        return None if self.datasheet is None else "datasheet"

    def _by_datasheet(self, condensing: float) -> float | None:
        sheet = self.datasheet
        if sheet is None:
            return None
        return sheet.level * (1 + sheet.slope * (condensing - REFERENCE))

    @property
    def slope(self) -> float:
        """The share more per degree: the steps' own where they span enough, else the given."""
        given = DEFAULT_SLOPE if self.datasheet is None else self.datasheet.slope
        if len(self.steps) < SLOPE_STEPS:
            return given
        temperatures = sorted(step.condensing for step in self.steps)
        tenth = len(temperatures) // 10
        if temperatures[-1 - tenth] - temperatures[tenth] < SLOPE_SPAN:
            return given
        # Theil and Sen: the median of the slopes between every two steps far
        # enough apart to have one, which a few steps gone astray do not move.
        slopes = [
            (later.kw - earlier.kw) / (later.condensing - earlier.condensing)
            for index, earlier in enumerate(self.steps)
            for later in self.steps[index + 1:]
            if abs(later.condensing - earlier.condensing) >= 1.0
        ]
        if not slopes:
            return given
        per_degree = statistics.median(slopes)
        middle = statistics.median(step.kw for step in self.steps)
        if middle <= 0:
            return given
        low, high = SLOPE_BOUNDS
        return min(high, max(low, per_degree / middle))

    @property
    def level(self) -> float | None:
        """The power at :data:`REFERENCE`, in kilowatts: learnt, typed, the data sheet's or None."""
        if not self.learnt:
            if self.rated is not None or self.datasheet is None:
                return self.rated
            return self.datasheet.level
        slope = self.slope
        return statistics.median(
            step.kw / (1 + slope * (step.condensing - REFERENCE)) for step in self.steps
        )

    def power(self, condensing: Any) -> float | None:
        """What the heat pump draws at this condensing temperature, or None without a line."""
        level = self.level
        if level is None or isinstance(condensing, bool):
            return None
        if not isinstance(condensing, (int, float)):
            return None
        return max(0.0, level * (1 + self.slope * (condensing - REFERENCE)))

    # ------------------------------------------------------------ learning

    def add(self, step: Step) -> bool:
        """Take one step. False where it lies too far from the line to be the heat pump alone."""
        sheet = self._by_datasheet(step.condensing)
        if sheet and not DATASHEET_BOUNDS[0] <= step.kw / sheet <= DATASHEET_BOUNDS[1]:
            self.rejected += 1
            return False
        if len(self.steps) >= OUTLIER_FROM:
            expected = self.power(step.condensing)
            if expected and abs(step.kw / expected - 1) > OUTLIER:
                self.rejected += 1
                return False
        self.steps.append(step)
        del self.steps[:-MAX_STEPS]
        if len(self.steps) >= OUTLIER_FROM:
            # The first steps were taken on trust, before there was a line to
            # hold them to: one of them that the line now disowns goes too.
            kept = [
                old for old in self.steps
                if not (expected := self.power(old.condensing))
                or abs(old.kw / expected - 1) <= OUTLIER
            ]
            if len(kept) >= MIN_STEPS:
                self.rejected += len(self.steps) - len(kept)
                self.steps = kept
        return True

    # ------------------------------------------------------------ kept

    def as_dict(self) -> dict[str, Any]:
        return {"steps": [step.as_list() for step in self.steps], "rejected": self.rejected}

    def load(self, data: Any) -> None:
        """Take back what as_dict wrote; anything else leaves the model empty."""
        if not isinstance(data, dict):
            return
        steps: list[Step] = []
        for item in data.get("steps") or []:
            try:
                at, kind, condensing, kw = item
                moment = datetime.fromisoformat(str(at))
                steps.append(Step(moment, str(kind), float(condensing), float(kw)))
            except (TypeError, ValueError):
                continue
        self.steps = steps[-MAX_STEPS:]
        rejected = data.get("rejected")
        self.rejected = rejected if isinstance(rejected, int) and rejected >= 0 else 0

    def section(self) -> dict[str, Any]:
        """The line as the sensor's attributes and the diagnostics show it."""
        level = self.level
        last = self.steps[-1] if self.steps else None
        sheet = self.datasheet
        return {
            "steps": len(self.steps),
            "steps_left_out": self.rejected,
            "basis": self.basis,
            "datasheet_power_at_reference_kw": None if sheet is None else round(sheet.level, 2),
            "power_at_reference_kw": None if level is None else round(level, 2),
            "reference_condensing_c": REFERENCE,
            "slope_percent_per_degree": round(self.slope * 100, 2),
            "last_step_kw": None if last is None else round(last.kw, 2),
            "last_step_at": None if last is None else last.at.isoformat(timespec="seconds"),
        }


class StepWatch:
    """Reads the heat pump's power off the house's meter at each start and stop.

    Fed from two sides: every reading of the meter (:meth:`meter`) and every
    Modbus poll (:meth:`poll`), which says whether the compressor runs, the
    condensing temperature and what the immersion heater draws. A poll that
    sees the compressor change opens a step; a later poll, once the window
    after the change has passed, reads it and hands it over.
    """

    def __init__(self) -> None:
        self._meter: deque[tuple[datetime, float]] = deque()
        self._polls: deque[tuple[datetime, float | None, float]] = deque()
        self._running: bool | None = None
        self._changed: datetime | None = None
        self._pending: tuple[datetime, str] | None = None
        #: Why the last change gave no step, for the diagnostics: a key of NO_STEP.
        self.last_miss: str | None = None

    def meter(self, at: datetime, kw: float | None) -> None:
        """One reading of the house's meter, in kilowatts. None is no reading."""
        if kw is None:
            return
        self._meter.append((at, kw))
        while self._meter and at - self._meter[0][0] > KEEP:
            self._meter.popleft()

    def poll(
        self, at: datetime, running: bool | None, condensing: float | None, immersion: float = 0.0
    ) -> Step | None:
        """One Modbus poll. Returns the step a change some minutes ago has now given, or None."""
        self._polls.append((at, condensing, immersion))
        while self._polls and at - self._polls[0][0] > KEEP:
            self._polls.popleft()
        if running is None:
            # Not known whether it runs: whatever change comes next is no change.
            self._running = None
            self._pending = None
            return None
        if self._running is not None and running != self._running:
            apart = None if self._changed is None else (at - self._changed).total_seconds()
            self._changed = at
            if self._pending is not None or (apart is not None and apart < MIN_APART):
                # The change before is in this one's windows, and this one in its.
                self._pending = None
                self.last_miss = "too_close"
            else:
                self._pending = (at, START if running else STOP)
        self._running = running
        if self._pending is None:
            return None
        changed, kind = self._pending
        after = AFTER_START if kind == START else AFTER_STOP
        if (at - changed).total_seconds() < after[1]:
            return None
        self._pending = None
        return self._read(changed, kind, after)

    def _window(self, changed: datetime, start: float, end: float) -> list[float]:
        low, high = changed + timedelta(seconds=start), changed + timedelta(seconds=end)
        return [kw for at, kw in self._meter if low <= at <= high]

    def _read(self, changed: datetime, kind: str, after: tuple[int, int]) -> Step | None:
        before = self._window(changed, -BEFORE[0], -BEFORE[1])
        later = self._window(changed, *after)
        if len(before) < MIN_READINGS or len(later) < MIN_READINGS:
            self.last_miss = "meter_too_slow"
            return None
        step = statistics.median(later) - statistics.median(before)
        if kind == STOP:
            step = -step
        if not STEP_BOUNDS[0] <= step <= STEP_BOUNDS[1]:
            self.last_miss = "no_step"
            return None
        noise = max(statistics.pstdev(before), statistics.pstdev(later))
        if noise > max(NOISE_FLOOR, NOISE_SHARE * step):
            self.last_miss = "house_unsteady"
            return None
        span = [
            (at, condensing, immersion) for at, condensing, immersion in self._polls
            if changed - timedelta(seconds=BEFORE[0]) <= at <= changed + timedelta(seconds=after[1])
        ]
        heaters = [immersion for _at, _condensing, immersion in span]
        if heaters and max(heaters) - min(heaters) > IMMERSION_CHANGE:
            self.last_miss = "immersion_changed"
            return None
        read_at = changed + timedelta(seconds=START_READ if kind == START else STOP_READ)
        condensing = None
        for at, value, _immersion in span:
            if at > read_at:
                break
            if value is not None:
                condensing = value
        if condensing is None or condensing < MIN_CONDENSING:
            self.last_miss = "no_condensing"
            return None
        self.last_miss = None
        return Step(changed, kind, condensing, step)


def electric_now(
    source: str,
    *,
    running: bool | None,
    condensing: float | None,
    model: PowerModel | None,
    meter_kw: float | None,
) -> float | None:
    """What the heat pump draws now, in kilowatts, or None where it is not known.

    A meter of the heat pump's own is its reading, at work and at rest. From
    the line, a compressor at rest draws nothing, and one at work what the
    line says at its condensing temperature; the fan, the pump and the
    electronics at rest are not counted.
    """
    if source == SOURCE_METER:
        return None if meter_kw is None else max(0.0, meter_kw)
    if source not in (SOURCE_HOUSE, SOURCE_RATED) or model is None or running is None:
        return None
    if not running:
        return 0.0
    return model.power(condensing)


#: Why there is no figure, by key. The words are in explanations.POWER_REASONS.
METER_QUIET = "meter_quiet"
STATUS_UNKNOWN = "status_unknown"
HAS_INVERTER = "has_inverter"
LEARNING = "learning"
NO_RATED = "no_rated_power"
NO_CIRCUIT = "refrigerant_unknown"


#: What the attribute method says the electricity rests on. Swedish, as the
#: other methods are (cop_estimate.METHOD): the attribute skäl has its English
#: twin, a method is one of a handful of fixed phrases.
METHOD_METER = "elmätare på värmepumpen"
METHOD_LEARNT = "inlärd av husets elmätare vid start och stopp"
METHOD_TYPED = "angiven märkeffekt"
METHOD_DATASHEET = "CTC:s datablad för modellen"
METHOD_UNTIL_LEARNT = f", tills husets elmätare har gett {MIN_STEPS} steg"
METHOD_LEARNING = f"husets elmätare, färre än {MIN_STEPS} steg ännu"
METHOD_NOTHING = "ingen märkeffekt och inget datablad"


@dataclass(frozen=True)
class Powers:
    """What the heat pump draws and gives now, in kilowatts, or why either is not known."""

    electric: float | None
    heat: float | None
    reason: str | None = None


class EnergyEstimate:
    """The heat pump's electricity and heat by the owner's choice of source, and their sums.

    Holds the line and the watch that learns it, the last reading of the
    meter, and the two sums in kilowatt hours (integrate.EstimateIntegrator,
    handed in), which the line is kept beside in the same store.
    """

    def __init__(
        self, source: str, sums: Any, rated: float | None = None, datasheet: Any = None
    ) -> None:
        self.source = source if source in SOURCES else SOURCE_NONE
        self.sums = sums
        self.model = PowerModel(rated, datasheet)
        self.model.load((getattr(sums, "extra", None) or {}).get("power_model"))
        self.watch = StepWatch()
        self._meter: tuple[datetime, float] | None = None
        self.now = Powers(None, None)

    def use_datasheet(self, datasheet: Any) -> None:
        """Take the data sheet's line of a model the display has named since set-up.

        The line is the height to start from and what a step is held against
        (PowerModel), and both are asked of it when they are needed, so it can
        be given, changed or taken away while the estimate runs. What has been
        learnt stays as it is.
        """
        self.model.datasheet = datasheet

    @property
    def method(self) -> str:
        """What the electricity rests on right now, in the words of the attribute method.

        The source the owner picked says where it is meant to come from; with
        the house's meter it comes from there only once three steps have been
        learnt, and until then from what was typed or from the data sheet,
        which is what the attribute then says (26.12.2 said "learnt" from the
        first moment).
        """
        if self.source == SOURCE_METER:
            return METHOD_METER
        if self.source not in (SOURCE_HOUSE, SOURCE_RATED):
            return ""
        basis = self.model.basis
        if basis == "learnt":
            return METHOD_LEARNT
        resting = {"typed": METHOD_TYPED, "datasheet": METHOD_DATASHEET}.get(basis)
        if self.source == SOURCE_RATED:
            return resting or METHOD_NOTHING
        return METHOD_LEARNING if resting is None else f"{resting}{METHOD_UNTIL_LEARNT}"

    def meter(self, at: datetime, kw: float | None) -> None:
        """One reading of the meter the owner pointed out, in kilowatts."""
        if kw is None:
            return
        self._meter = (at, kw)
        if self.source == SOURCE_HOUSE:
            self.watch.meter(at, kw)

    def _own_meter(self, at: datetime) -> float | None:
        if self._meter is None or at - self._meter[0] > METER_SILENT:
            return None
        return self._meter[1]

    def poll(
        self,
        at: datetime,
        *,
        running: bool | None,
        condensing: float | None,
        share: float | None,
        immersion: float = 0.0,
        fixed_speed: bool = True,
    ) -> Step | None:
        """One Modbus poll: learn from it, say what is drawn and given now, and add it up.

        ``share`` is the heat per unit of electricity of this poll, the figure
        cop_estimate.pressure_pair gives: nothing in a defrost and at rest,
        None where the circuit cannot be read. ``fixed_speed`` says whether
        the compressor is one whose power a line can describe; with an
        inverter the line is not used, a meter of the heat pump's own still is.
        Returns the step this poll completed, where it was one and was kept.
        """
        learnt = None
        if self.source == SOURCE_HOUSE and fixed_speed:
            step = self.watch.poll(at, running, condensing, immersion)
            if step is not None and self.model.add(step):
                learnt = step
                self.sums.extra["power_model"] = self.model.as_dict()
        self.now = self._powers(at, running, condensing, share, fixed_speed)
        if self.now.electric is not None and self.now.heat is not None:
            self.sums.note(at, self.now.heat, self.now.electric)
        return learnt

    def _powers(
        self, at: datetime, running: bool | None, condensing: float | None,
        share: float | None, fixed_speed: bool,
    ) -> Powers:
        lined = self.source in (SOURCE_HOUSE, SOURCE_RATED)
        if self.source == SOURCE_METER:
            electric = electric_now(
                self.source, running=running, condensing=condensing, model=None,
                meter_kw=self._own_meter(at),
            )
            if electric is None:
                return Powers(None, None, METER_QUIET)
        elif not lined:
            return Powers(None, None)
        elif not fixed_speed:
            return Powers(None, None, HAS_INVERTER)
        elif running is None:
            return Powers(None, None, STATUS_UNKNOWN)
        elif self.model.level is None:
            return Powers(None, None, LEARNING if self.source == SOURCE_HOUSE else NO_RATED)
        elif running and condensing is None:
            return Powers(None, None, NO_CIRCUIT)
        else:
            electric = electric_now(
                self.source, running=running, condensing=condensing, model=self.model,
                meter_kw=None,
            )
        if running is None:
            return Powers(electric, None, STATUS_UNKNOWN)
        if not running:
            return Powers(electric, 0.0)
        if share is None:
            return Powers(electric, None, NO_CIRCUIT)
        return Powers(electric, electric * share)

    def totals(self) -> tuple[float | None, float | None]:
        """The heat and the electricity summed so far, in kilowatt hours, or nothing yet."""
        life = self.sums.lifetime()
        if life.hours <= 0:
            return None, None
        return round(life.heat, 2), round(life.electric, 2)

    def section(self) -> dict[str, Any]:
        """For the diagnostics: the source, the line and what the watch last made of a change."""
        heat, electric = self.totals()
        return {
            "source": self.source,
            "rated_kw": self.model.rated,
            "line": self.model.section(),
            "last_change_gave_no_step": self.watch.last_miss,
            "heat_kwh": heat,
            "electric_kwh": electric,
            "hours": round(self.sums.lifetime().hours, 1),
        }
