"""The heat pump's model is not read off a screen the display has not written.

PT's display, an i550 Pro, was read on 2026-12-15 just after it had started,
before anyone had opened the compressor page. The outdoor unit's model came
back as "Driftinfo Värmepump", the page's heading, and took the place of EA420
in the options, on the device and in what the estimated power takes from CTC's
data sheet.

The compressor page lays its rows out by its own variables: each row's height
is one of them, and so is which of forty entries the model's caption shows. A
screen the display has not filled answers zeros, so every row stands at the
top of the page, on the heading, and the heading shows the first of its own
alternatives. The reading took the caption nearest to the right of "Model" on
the same row, and that was the heading.

These run the real client and decoder over the screen as it was captured from
that display (tests/fixtures/wp_138.js and vars_138.txt, see
test_widget_golden.py), written and blank. The blank reading is the capture
with every variable at zero: the one reading that gives the heading its first
alternative and puts the row on it, which is what was stored.
"""

from __future__ import annotations

import asyncio
import gzip

from conftest import FIXTURES
from fake_panel import DisplaySession

SCREEN = 138
#: The catalogue entries the reading goes by, as the display answers them.
ENGLISH = {1544: "Model", 990: "Software HP PCB", 305: "Operation data Heatpump"}
SWEDISH = {
    1544: "Modell",
    990: "Programversion VP-styrkort",
    305: "Driftinfo Värmepump",
    306: "Kompressor VP1",
    1958: "EA420",
    559: "EcoPart",
}
FIRMWARE = "20140605"


def run(coro):
    return asyncio.run(coro)


def written() -> list[str]:
    return (FIXTURES / f"vars_{SCREEN}.txt").read_text(encoding="utf-8").strip().split("|")


def blank() -> list[str]:
    return ["0" if field else field for field in written()]


def display(web_api, values: list[str]):
    """The captured screen with ``values``, on a display set to Swedish."""
    definition = gzip.compress((FIXTURES / f"wp_{SCREEN}.js").read_bytes())

    def answer(method, path, body):
        if path == f"/wp/{SCREEN}":
            return 200, definition
        if path == f"/vars/{SCREEN}":
            return 200, "|".join(values).encode()
        if path == "/vars/glob":
            return 200, (FIXTURES / "vars_glob.txt").read_bytes()
        if path == "/sm/all":
            return 200, f"0:1|{SCREEN}|".encode()
        if path.startswith("/txt/"):
            _, _, language, text_id = path.split("/")
            words = ENGLISH if language == "0" else SWEDISH
            return 200, words.get(int(text_id), f"T{text_id}").encode()
        return 404, b""

    session = DisplaySession(answer)
    return web_api.CtcWebClient(session, "192.0.2.10"), session


def read(identity, client):
    found = identity.Identity()
    ok = run(identity._async_read_heatpump_screen(client, SCREEN, found))
    return ok, found


def test_the_capture_is_a_written_screen_and_a_blank_one_is_not(identity):
    assert identity.is_written_heatpump_screen([int(v) for v in written() if v])
    assert not identity.is_written_heatpump_screen([int(v) for v in blank() if v])
    assert not identity.is_written_heatpump_screen([])
    # A truth value is no firmware, and neither is a number written as text.
    assert not identity.is_written_heatpump_screen([True, FIRMWARE])


def test_the_written_screen_gives_the_model_and_the_firmware(identity, web_api):
    client, session = display(web_api, written())
    ok, found = read(identity, client)
    assert ok
    assert found.heatpump_model == "EA420"
    assert found.heatpump_firmware == FIRMWARE
    assert session.count(f"/vars/{SCREEN}") == 1, "the check and the rows are one reading"


def test_the_blank_screen_draws_the_model_row_on_the_heading(web_api):
    # What the old reading met: Model at the top of the page, and to its right
    # on that row, nearest, the heading with its first alternative.
    client, _session = display(web_api, blank())
    widgets = {w.index: w for w in run(client.async_widgets(SCREEN))}
    heading, label, model = widgets[1], widgets[4], widgets[5]
    assert (heading.y, heading.label) == (4, "Driftinfo Värmepump")
    assert (label.y, label.label) == (0, "Modell")
    assert (model.y, model.label) == (0, "EcoPart")
    assert label.x < heading.x < model.x


def test_the_blank_screen_gives_nothing(identity, web_api):
    client, session = display(web_api, blank())
    ok, found = read(identity, client)
    assert not ok
    assert found.is_empty, "neither the heading nor the list's first entry is a model"
    assert session.count("/wp/") == 0, "a blank screen is not even laid out"


def test_a_blank_reading_leaves_the_stored_model_alone(identity, web_api):
    client, _session = display(web_api, blank())
    _ok, found = read(identity, client)
    stored = identity.Identity(heatpump_model="EA420", heatpump_firmware=FIRMWARE)
    merged = stored.merged_with(found)
    assert (merged.heatpump_model, merged.heatpump_firmware) == ("EA420", FIRMWARE)


def test_a_written_reading_puts_the_model_back_over_a_stored_heading(identity, web_api):
    # What the options of a unit that was read blank hold, and the first start
    # that finds the screen written.
    client, _session = display(web_api, written())
    _ok, found = read(identity, client)
    stored = identity.Identity(heatpump_model="Driftinfo Värmepump", heatpump_firmware=FIRMWARE)
    assert stored.merged_with(found).heatpump_model == "EA420"


def test_the_header_is_no_row_even_on_a_screen_that_carries_a_firmware(identity, web_api):
    # The firmware written and the rows not yet: the screen passes for
    # written, and the model's row still stands on the heading. No row stands
    # in the page header, so nothing is read for the model. The firmware is a
    # number that must be a date, and is taken wherever its row stands.
    values = blank()
    values[written().index(FIRMWARE)] = FIRMWARE
    client, _session = display(web_api, values)
    ok, found = read(identity, client)
    assert found.heatpump_model is None
    assert ok and found.heatpump_firmware == FIRMWARE


def test_the_firmware_is_read_off_a_row_the_page_does_not_show(identity, web_api):
    # The i550 Pro parks "Software HP PCB" above the page, at -28, with every
    # other row it does not show, and fills it all the same.
    client, _session = display(web_api, written())
    caption = "Programversion VP-styrkort"
    parked = [w for w in run(client.async_widgets(SCREEN)) if w.label == caption]
    assert [w.y for w in parked] == [-28]
    _ok, found = read(identity, client)
    assert found.heatpump_firmware == FIRMWARE


def test_a_model_row_the_page_does_not_show_is_not_read(identity, web_api):
    # Parked with the others, the nearest caption to its right would be some
    # other row's. Variable 4 is the height of the model's row.
    values = written()
    assert values[4] == "83"
    values[4] = "-28"
    client, _session = display(web_api, values)
    ok, found = read(identity, client)
    assert found.heatpump_model is None
    assert ok and found.heatpump_firmware == FIRMWARE


def test_a_known_blank_screen_is_read_and_kept_but_gives_nothing(identity, web_api):
    client, _session = display(web_api, blank())
    screens = identity.IdentityScreens(heatpump=SCREEN)
    found = run(identity.async_read_identity(client, screens, need_system=False))
    assert found.is_empty
    assert screens.heatpump == SCREEN, "the screen is still the heat pump's"
