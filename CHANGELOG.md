# Changelog

The notes of a release are its tag's message, as the README says under
Releases. This file collects what is on its way into the next release.

## 26.12.6 (2026-12-16)

### Fixed

- **The heat pump's model is no longer read off a screen the display has not
  filled.** The display writes the outdoor unit's model into its compressor
  page only once that page has been shown, and the page lays its rows out by
  its own variables. Read just after the display had started, every row stood
  at the top of the page, and the page's heading was taken for the model: an
  i550 Pro with an EcoAir 420 came to be called "Driftinfo Värmepump", on the
  device, in the model sensor and in the options, in place of EA420. With no
  model, the estimated power had no figure from CTC's data sheet to start
  from or to hold a step against. The page is now read only while it carries
  the control board's firmware, which is what it is known by, and the model
  only from a row the page shows, below its header. A model that was stored
  wrongly is put right at the first start that finds the page written,
  without anything having to be done.
- The estimated power takes the data sheet's line of a model the display
  names after set-up. It was given the model the options held when the entry
  was set up, which on a first start is none, and kept it until the next
  reload.

## 26.12.5 (2026-12-15)

### Fixed

- **A counter that only grows, read as zero, is no reading.** An i550 Pro
  reads zero in every register of a heat pump that is not answering it, the
  compressor's running hours among them, and has the hours back when the
  heat pump wakes. Home Assistant took the zero for a counter that began
  again and the return for all those hours run at once: on one installation
  the day the heat pump woke showed as 4 166 hours of running, twice in three
  months. A counter of the controller's or the display's that reads zero
  after having read more on this installation is now unavailable until it
  reads something again, so its statistics see neither the fall nor the
  rise. A counter that has never been more may read zero, as a new heat
  pump's does. Statistics that already hold such a jump are not changed by
  this: they are put right under *Developer tools*, *Statistics*, with
  *Adjust sum* at the hour of the jump.

## 26.12.4 (2026-12-15)

### Fixed

- The attribute *method* of the estimated power and energy says what the
  figure rests on, where it said what was picked: with the house's meter it
  read "learnt from the house's meter" from the first moment, while the
  figure still came from the model's data sheet or a typed rated power. It
  now names the data sheet or the typed figure until three steps have been
  learnt.

## 26.12.3 (2026-12-15)

### Changed

- **The anonymous statistics say first why we ask for them.** The last step
  of the setup, Configure and the README open with it: the daily report is
  the quickest way to rule out as many sources of faults as possible and to
  tune the integration's calculations, such as the coefficient of
  performance, on real heat pumps. The box stays unticked, and nothing is
  sent unless it is ticked.
- **Configure offers the statistics box unticked** wherever no choice is
  stored.

## 26.12.2 (2026-12-15)

### Added

- **Estimated power and energy for heat pumps that measure neither.** Four
  sensors, *Estimated supplied power* and *Estimated heat output* in
  kilowatts and *Estimated supplied energy* and *Estimated heat energy* in
  kilowatt hours, which only grow and can be given to the Energy dashboard.
  The heat is the electricity times the estimated coefficient of performance.
  A heat pump with an inverter and no flow meter, a 600 series, gets them by
  itself from the display's row *Inverter Motoreffekt*. A heat pump with a
  compressor of fixed speed, a 400 series, gets them once the owner has
  picked where its electricity comes from, on a new form under *Configure*,
  *Set up estimated power and energy*: a meter on the heat pump alone, the
  house's meter, or a rated power typed in.
- **The house's meter teaches the heat pump's power.** A compressor of fixed
  speed is on or off, so each start and stop shows as a step in what the
  house draws. The integration reads the step off the meter around the
  moment the status register changes, keeps it with the condensing
  temperature it was read at, and puts a line through the steps. Three clean
  steps give the first figure, and the line keeps being refined. A step where
  something else in the house switched at the same moment lies far from the
  line and is left out; an unsteady house, an immersion heater changing
  beside it, or two changes close together give no step that time. The
  sensor's attributes show the line: the number of steps, the power at a
  condensing temperature of 55 °C, the slope and the last step.
- **A register of CTC's data sheets**, 34 models by the code the controller
  names them with: the EcoAir 100, 400, 500M, 600M and 700M and the EcoPart
  400, 600M, Pro, Basic and XL, each with its refrigerant, its kind of compressor
  and every operating point CTC publishes, with the document each figure
  stands in. The refrigerant is known from it at once, where the display
  names it only once the compressor has run. A compressor of fixed speed has
  a power to start from, so the rated power can be left empty for a model the
  register holds, and the house's meter has a figure from the first poll. And
  a step far from the data sheet's line is left out from the first step on.
  Against the one heat pump both are known for, an EcoAir 420, the data sheet
  reads a tenth low with the same slope, so the meter's figure takes over as
  soon as it has three steps.
- On the CTC page the four stand among the energy readings, and *Energy per
  day* draws the estimated energies beside the immersion heater's counter on
  a pump whose own counters stand still.

### Fixed

- **A reload no longer counts time twice in the estimate's sums, nor loses
  some.** The display's stored harvest comes back at a start and is offered
  to the sums as a reading. When it was older than the reading the sums were
  last written at, it became their baseline, and the next harvest counted the
  time between the two a second time. An older reading is now left alone. The
  sums are also written down when the entry is unloaded, where a reload used
  to begin again from what the disk held, some minutes short.

## 26.12.1 (2026-12-15)

### Added

- **A coefficient of performance for heat pumps with a compressor of fixed
  speed**, as an EcoAir 420, which had none: no counters, no delivered heat
  without a flow meter, and no inverter whose power the estimate could weigh
  by, so the three *Estimated COP* sensors read "no electricity in the
  basis". They are now worked out from the refrigerant circuit's two
  pressures, Modbus 62067 and 62077, at every poll while the compressor
  runs: half of the Carnot coefficient of performance between the two
  temperatures the pressures stand for, added up by time, with a defrost
  counting its time and no heat. Which temperature a pressure stands for
  depends on the refrigerant, which no register names. The integration reads
  it off the display's own pairs, *Förångning °C/bar* and *Kondensering
  °C/bar*, at the first harvest with the compressor running, and keeps it:
  R407C in an EcoAir 420, propane in an EcoAir 720M. Until then the
  attribute *reason* says the refrigerant has not been read yet. On an
  EcoAir 720M, which measures both heat and electricity, the method read
  2.62 against a measured 2.54 over 42 hours of running at -3 °C. The
  attributes say *method*, *refrigerant* and an *uncertainty* of ±20 %, and
  the figure is a coefficient only: without a meter there are no kilowatt
  hours. A heat pump with an inverter keeps the figure weighed by energy.
- On the CTC page the estimate stands in wherever a pump reports no figure of
  its own: in *COP per day* over the month and among the overview's key
  figures, as it already did in *COP over the last day*.

### Fixed

- **A supplied power of 65.5 kW is no power.** The controller holds 65 535 W
  where it has no value, and hands it on as 65.5 kW on Modbus 62331 and on
  the display's row *Tillförd effekt*; an EcoAir 420 reads it whenever the
  compressor runs. Both now read as no value. The integration's own sums of
  the display's two powers had taken the marker at its word, 950 kWh in
  fifteen hours on one installation: sums whose last reading was the marker
  start again from zero. A display row that reads the marker leaves nothing
  standing, where a row that is merely silent keeps its last value until it
  has gone stale, and a marker kept from before is dropped when the stored
  harvest comes back at a restart. The sums take the two powers of one
  harvest only.
- The tests of the estimate under a real Home Assistant no longer fail for
  half an hour a day. The day's sums are kept by the local day, the tests'
  Home Assistant keeps Pacific time, and a harvest half an hour on fell on
  the next day between 07:30 and 08:00 UTC. Their clock now stands at noon.

## 26.12.0 (2026-12-09)

### Changed
- **Calendar versions.** Releases are numbered `YY.M.N` from this one on:
  the year, the month and a running number that starts at 0 every month
  (see Releases in the README). HACS and Home Assistant rank it above 0.33.1,
  the last version numbered the old way.
- **Setup asks about the anonymous statistics.** The last step of setting up
  the integration asks whether to send the anonymous daily report, with the
  box unticked. The report helps us develop the integration and find and fix
  faults faster, so we would be glad if you tick it; it can be changed any
  time under Configure.

### Fixed
- **Ready for Home Assistant 2026.12.** Home Assistant 2026.12 noted in its
  log that the integration read and wrote the heat pump's device information
  the old way, which stops working in 2027.12. On 2026.12 the diagnostics
  download also came without its device section. Both are fixed; the device,
  its entities and their names are unchanged.

## 0.33.1 (2026-12-03)

### Fixed

- A temperature difference is unknown while either of its temperatures reads
  exactly zero, rather than only while either has never read anything else.
  The i550 Pro at PT reads 0.0 into and out of its heat pump while the heat
  pump is not talking to the controller, although both have read real
  temperatures before, and 0.33.0 showed 0.0 K across it. Water in a heating
  circuit is never at exactly 0 °C.

## 0.33.0 (2026-12-03)

### Added

- **The temperature differences across the heating system and across the heat
  pump** (GitHub issue 2), as two sensors: *Heating system temperature
  difference* (*Temperaturdifferens värmesystem*), Flow HS1 minus Return
  temperature, and *Heat pump temperature difference* (*Temperaturdifferens
  värmepump*), Heat pump out minus Heat pump in. In kelvin and without the
  temperature device class, since a difference is no temperature: Home
  Assistant would turn 5 °C into 41 °F for someone who reads Fahrenheit.
  Kept as statistics. A difference is unknown while either of its
  temperatures has never read anything but zero, CTC's answer for a sensor
  that is not fitted, so a unit without a heat pump connected shows no 0.0 K
  across one. On the CTC page each stands beside the temperatures it comes
  from, and the performance tab draws the two over the last day under the
  flow and its setpoint.
- **The outdoor temperature beside the energy a day** (GitHub issue 3), in the
  same chart on an axis of its own, as on the two charts of the coefficient
  of performance since 0.31.0: the energy in kWh on the left, a bar per
  counter and day, the day's mean outdoor temperature in °C on the right. The
  energy a day follows the house's need of heat, and the need follows the
  weather. The chart is now the integration's own card in place of Home
  Assistant's statistics graph, reading what each counter grew by that day
  as the statistics graph did.
- The daily report sends the count of failed register reads split in two as
  well, `line_errors` and `block_errors` beside the unchanged total: rounds
  that lost the connection, and register blocks that stayed silent while the
  rest answered. The two call for opposite answers and one total hid which it
  was. A block the model lacks is given up on after three rounds and then
  costs nothing, so it cannot reach three figures a day on its own, while a
  line that keeps dropping is counted again every round. *Download
  diagnostics* carries the same two counts.

## 0.32.0 (2026-11-22)

### Added

- The daily report says why an entry did not start, as a code from a closed
  list, never Home Assistant's own wording.

### Fixed

- The confirmation of a unit that turned up by itself no longer calls
  `_set_confirm_only`, which Home Assistant 2026.11 deprecated as a no-op
  whose flag was never read. Nothing changes in the form.
- The weekly smoke test against the newest Home Assistant starts again: since
  2026.11 the entity registry waits, while it loads, for the config entries,
  so the smoke test now loads the registries and the config entries side by
  side as Home Assistant's bootstrap does. It had stopped before testing
  anything on 9 and 16 November, which is also why the deprecation above was
  not reported.

## 0.31.0 (2026-11-22)

### Added

- **The outdoor temperature beside the coefficient of performance**, in the
  same chart on an axis of its own: the coefficient on the left, °C on the
  right. On an air to water heat pump the one follows the other closely, and
  the two are now read off one picture. Both charts of the coefficient of
  performance on the performance tab have it: *COP over the last day* draws
  the two as lines over 24 hours, and *COP per day* a bar a day over a month
  with the day's mean outdoor temperature as a line over the bars. Holding
  the pointer over a chart, or touching it, shows the moment's or the day's
  figures together.
- The charts are the integration's own card, custom:ctc-ecozenith-cop-chart
  in www/ctc-ecozenith-chart.js. Home Assistant's own graphs cannot draw two
  units in one chart: its history graph gives each unit a chart of its own,
  one under the other, and its statistics graph draws both on one axis with
  no unit. The card reads the figures as those graphs do, the history over
  the websocket for the day and the long term statistics for the month, and
  again every five minutes while the page is open.
- The outdoor temperature rides along and nothing more: a pump with no
  coefficient of performance gets no chart of the temperature alone, and the
  chart hides with its own lines. A temperature that moves a degree over a
  day keeps an axis at least 4 °C high, so a step of the sensor is not drawn
  as a change of weather.

## 0.30.0 (2026-11-13)

### Added

- **The coefficient of performance over the last day** on the performance
  tab, under the compressor's day: a line over 24 hours, as the graphs above
  it. On a heat pump whose energy counters give a coefficient of performance
  it is the pump's own figure for the last day; on one whose counters give
  none, an EcoAir 600M among them, it is the integration's estimate of the
  day in its place, under the estimate's own name, so the line says what it
  is. Never both: a pump that reports a figure is not drawn a second, rougher
  line beside it. Which of the two is read off the states as the page is
  built: any span of the counters' figure with a number makes it the pump's
  own.

## 0.29.1 (2026-10-28)

### Fixed

- The sensor *Last display harvest* now follows a live read that read
  nothing. Such a try leaves the data alone and so told the coordinator's
  listeners nothing, and the sensor kept the account of the last read that
  went through: on VSH, with the panel on the home screen after the live page
  was picked, it said no try had failed and gave no reason, while the
  diagnostics counted nine skips because the panel showed page 0. The
  coordinator now tells a channel of its own about such a try, and the sensor
  listens there; the integrators behind the coordinator's listeners still
  never meet the same reading twice.

## 0.29.0 (2026-10-26)

### Added

- **A live page.** One harvested page can be the page the panel rests on
  between two walks. The walk reads it last and ends on it instead of putting
  the panel back on the home screen, and the page is read off the panel every
  live interval, 60 seconds by default and never under 30, with two small GET
  requests and never a tap, for as long as the panel shows it. Its rows, and
  the estimated coefficient of performance built on the heat pump page's two
  powers, then follow the machine by the minute instead of by the half hour.
  Asked for on 2026-10-26, after taking *Driftinfo Värmepump* out of the
  harvested pages had only made the page's rows unavailable: a display page
  is read by walking the panel there, so a page nobody walks to is never
  read. Two new options, *Live page* and *Live interval*, under Configure and
  on the set-up form, where the heat pump's page, the one with the delivered
  heat and the supplied power, is offered already picked. An existing
  installation is not parked: its options hold no live page until one is
  picked. Choosing a page ticks it among the pages to read.
- The parking is the walk's own taps: the walk reads the live page last and
  finds the panel on it when it would put the panel back, so the only new
  activity on the display is that the walk ends on the live page rather than
  on the home screen. A live read presses nothing, so somebody at the panel is
  never interrupted; the reads pause until the next walk parks the panel
  again. A live read notes the page's alarm text too, which may open or
  confirm an alarm episode but never closes one; that stays with the walk,
  which reads every page that can print an alarm.
- The sensor *Last display harvest* says, with a live page, when it was last
  read without a press, which page the panel showed at the last try and why a
  try read nothing. The diagnostics download carries the same under
  `display.live`, with the number of reads and what `/vars/menu` answered, and
  the debug log has one line per read, so a read's moment can be set beside
  the panel's backlight. Whether a read lights the backlight is not known;
  the README says what to look for.
- The source line under a live page's row on the CTC page says that the row
  is read live, and how often.
