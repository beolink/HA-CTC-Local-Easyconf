"""The register of CTC's data sheets, and what is read out of it, without Home Assistant.

model_data.py holds every outdoor unit and cooling module CTC documents, with
its refrigerant, its kind of compressor and its published operating points;
models.py reads it. These tests hold the register to its own shape, so that a
figure typed wrong shows as a point out of line, and hold what is read out of
it: the refrigerant by model, which compressors are of fixed speed, and the
line of power against condensing temperature a data sheet gives, which for
PT's EcoAir 420 lies a tenth under what the house's meter showed.
"""

from __future__ import annotations

import re

import pytest

from conftest import load


@pytest.fixture(scope="module")
def data():
    return load("model_data")


@pytest.fixture(scope="module")
def models():
    return load("models")


# ------------------------------------------------------------ the register itself


def test_every_model_is_named_as_the_controller_names_it(data):
    for key in data.MODELS:
        code, _, variant = key.partition("@")
        assert re.fullmatch(r"(EA|EP)\d{3}M?", code), key
        # A variant is a supply, and only the 510M has two.
        assert not variant or code == "EA510M", key


def test_the_series_asked_for_are_all_there(data):
    codes = {key.partition("@")[0] for key in data.MODELS}
    assert {"EA105", "EA107", "EA109", "EA111", "EA115", "EA120", "EA125"} <= codes
    assert {"EA406", "EA408", "EA410", "EA415", "EA420"} <= codes
    assert {"EP406", "EP408", "EP410", "EP412", "EP414", "EP417"} <= codes
    assert {"EA510M", "EA520M", "EA610M", "EA614M", "EA622M"} <= codes
    assert {"EA708M", "EA712M", "EA720M", "EP612M", "EP616M"} <= codes


def test_every_entry_says_what_it_is_and_where_its_figures_stand(data):
    for key, entry in data.MODELS.items():
        assert entry["kind"] in ("air", "brine"), key
        assert entry["compressor"] in ("fixed", "inverter"), key
        assert entry["refrigerant"] in ("R407C", "R410A", "R290"), key
        assert entry["name"].startswith("CTC Eco"), key
        # An air unit is an EcoAir and a brine unit an EcoPart, as the codes say.
        assert key.startswith("EA") == (entry["kind"] == "air"), key
        for point in entry["points"]:
            name, mode, _rps, _heat, _power, _cop, source = point
            assert re.fullmatch(r"[AB]-?\d+/W\d+", name), (key, name)
            assert name[0] == ("A" if entry["kind"] == "air" else "B"), (key, name)
            assert source in data.SOURCES, (key, source)
            fixed = entry["compressor"] == "fixed"
            assert (mode is None) if fixed else (mode in ("max", "nominal", "min", None)), key
    for title, address, where in data.SOURCES.values():
        assert title and where and address.startswith("https://"), title
    assert set(data.SOURCES) >= data.THIRD_PARTY
    assert all("regulus" in data.SOURCES[key][1] for key in data.THIRD_PARTY)


def test_every_point_that_gives_all_three_is_one_point(data):
    """Heat over input is the printed COP, to the rounding of a table: a cell typed
    wrong, or read from the row above, shows here."""
    for key, entry in data.MODELS.items():
        for name, mode, _rps, heat, power, cop, source in entry["points"]:
            if None in (heat, power, cop):
                continue
            assert heat / power == pytest.approx(cop, rel=0.04), (key, name, mode, source)


def test_a_compressor_draws_more_the_higher_it_lifts(data):
    """At one source temperature the input grows with the flow temperature."""
    for key, entry in data.MODELS.items():
        if entry["compressor"] != "fixed":
            continue
        by_source: dict[str, list[tuple[int, float]]] = {}
        for name, _mode, _rps, _heat, power, _cop, _source in entry["points"]:
            if power is not None:
                source, flow = name.split("/W")
                by_source.setdefault(source, []).append((int(flow), power))
        for source, rows in by_source.items():
            rows.sort()
            assert [power for _flow, power in rows] == sorted(p for _f, p in rows), (key, source)


# ------------------------------------------------------------ what is read out of it


def test_the_code_is_read_as_the_controller_writes_it(models):
    assert models.code_of("EA420") == "EA420"
    assert models.code_of(" ea720m ") == "EA720M"
    for other in (None, "", "EcoAir 420", "EA42", 420, "EA4200"):
        assert models.code_of(other) is None


def test_the_refrigerant_by_model(models):
    assert models.refrigerant_of("EA420") == "R407C"
    assert models.refrigerant_of("EP412") == "R407C"
    # The 600M series is on R407C too, and the 700M on propane.
    assert models.refrigerant_of("EA622M") == "R407C"
    assert models.refrigerant_of("EA720M") == "R290"
    # The 510M is two machines, on R407C at 400 V and R410A at 230 V.
    assert models.refrigerant_of("EA510M") is None
    assert len(models.variants("EA510M")) == 2
    assert models.refrigerant_of("EA999") is None and models.variants("EA999") == []
    refrigerant = load("refrigerant")
    for code in ("EA420", "EA622M", "EA720M"):
        assert models.refrigerant_of(code) in refrigerant.CURVES


def test_which_compressors_are_of_fixed_speed(models, data):
    assert models.compressor_of("EA420") == "fixed"
    assert models.compressor_of("EP417") == "fixed"
    assert models.compressor_of("EA622M") == "inverter"
    assert models.compressor_of("EA510M") == "inverter"
    assert models.compressor_of("EA999") is None
    # The M is the inverter, on every model of the register.
    for key, entry in data.MODELS.items():
        code = key.partition("@")[0]
        assert code.endswith("M") == (entry["compressor"] == "inverter"), key


def test_the_data_sheets_line_for_pts_ecoair_420(models):
    """5.1 kW at a condensing temperature of 55 °C and 1.4 per cent a degree, where the
    house's meter showed 5.7 kW and 1.36 per cent: the slope agrees, the height is a tenth low."""
    line = models.datasheet_line("EA420")
    assert line.level == pytest.approx(5.13, abs=0.03)
    assert line.slope == pytest.approx(0.014, abs=0.001)
    assert line.level / 5.71 == pytest.approx(0.90, abs=0.02)
    # The points above a flow of 35 °C are the distributor's, and the line says so.
    assert line.third_party is True


def test_a_brine_unit_has_ctcs_own_points_at_three_flow_temperatures(models):
    line = models.datasheet_line("EP412")
    # 2.55, 3.07 and 3.71 kW at B0 and flows of 35, 45 and 55 °C.
    assert line.level == pytest.approx(3.4, abs=0.05)
    assert line.third_party is False
    assert 0.014 < line.slope < 0.019


def test_every_compressor_of_fixed_speed_with_an_input_power_has_a_line(models, data):
    for key, entry in data.MODELS.items():
        line = models.datasheet_line(key)
        if entry["compressor"] != "fixed":
            assert line is None, key
            continue
        has_power = any(point[4] is not None for point in entry["points"]) or "modules" in entry
        assert (line is not None) == has_power, key
        if line is not None:
            # Within the rated power the manual gives, where it gives one, and no toy.
            if entry["rated_kw"] is not None:
                assert 0.5 * line.level < entry["rated_kw"] < 2.5 * line.level, key
            assert 0.005 <= line.slope <= 0.04, key


def test_the_oldest_series_is_read_at_the_one_water_temperature_its_manuals_give(models, data):
    """The EcoAir 100 series: the compressor's figures at 50 °C water for 105 to 111, at
    8 °C out where the later series are given at 7, and at 45 °C water for 115 to 125."""
    assert data.MODELS["EA105"]["series"] == "EcoAir 100"
    assert data.MODELS["EA105"]["name"] == "CTC EcoAir 105"
    # 1.9 kW at A8/W50, a condensing temperature of 55 °C: the reference itself.
    assert models.datasheet_line("EA105").level == pytest.approx(1.9)
    assert models.datasheet_line("EA111").level == pytest.approx(3.4)
    # 5.5 kW at A7/W45, brought up to the reference at two per cent a degree.
    assert models.datasheet_line("EA120").level == pytest.approx(5.5 / 0.9)
    for code in ("EA105", "EA107", "EA109", "EA111", "EA115", "EA120", "EA125"):
        assert models.refrigerant_of(code) == "R407C"
        assert models.compressor_of(code) == "fixed"
        line = models.datasheet_line(code)
        assert line.slope == load("power_model").DEFAULT_SLOPE and not line.third_party
        # No coefficient of performance is printed in those manuals.
        assert all(point[5] is None for point in data.MODELS[code]["points"])


def test_a_unit_of_two_modules_is_the_sum_of_them(models):
    both = models.datasheet_line("EP425")
    parts = [models.datasheet_line(code) for code in ("EP417", "EP408")]
    assert both.level == pytest.approx(sum(part.level for part in parts))
    assert min(p.slope for p in parts) <= both.slope <= max(p.slope for p in parts)


def test_no_line_for_an_inverter_an_unknown_model_or_one_without_input_power(models):
    assert models.datasheet_line("EA622M") is None
    assert models.datasheet_line("EA510M") is None
    assert models.datasheet_line("EA999") is None
    assert models.datasheet_line(None) is None
    # The EcoPart XL's manual gives the heat of each point and no input.
    assert models.datasheet_line("EP424") is None


def test_what_the_diagnostics_say_of_a_model(models):
    assert models.section("EA999") is None
    section = models.section("EA420")
    assert section["code"] == "EA420" and section["names"] == ["CTC EcoAir 420"]
    assert section["compressor"] == "fixed" and section["refrigerant"] == "R407C"
    assert section["datasheet_power_at_reference_kw"] == pytest.approx(5.13, abs=0.03)
    inverter = models.section("EA720M")
    assert inverter["datasheet_power_at_reference_kw"] is None
