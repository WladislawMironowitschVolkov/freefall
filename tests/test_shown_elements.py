"""The numbered element list MCP agents get, on the whole screen (server/shown.py).

No Mac, no model, no OS input: the test plays the client over a socket.
"""

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from freefall.config import Config
from freefall.mcp import build
from freefall.server import Hub
from freefall.server.shown import KEPT, Shown, ShownTables, StaleElement, number, relocate

from brain_host import as_brain_host
from test_server import frame, send
from ws_test_server import socket_dir, ws_connection

SIZE = [128, 96]  # test_server.frame()


@pytest.fixture(autouse=True)
def _mac_brain(monkeypatch):
    as_brain_host(monkeypatch, "macos")


def el(role, x, y, w=30, h=12, **names):
    return dict(role=role, x=x, y=y, w=w, h=h, **names)


FIELD = el("AXTextField", 4, 10, w=60, placeholder="Search")
OPEN = el("AXButton", 90, 10, title="Open")
SEND = el("AXButton", 4, 60, title="Send")


def row(y, text):
    return [el("AXStaticText", 4, y, w=60, value=text), el("AXButton", 90, y, title="Delete")]


def shown(*els, app="Mail", display=7, size=SIZE):
    return Shown(number("t", 1, size, [dict(e) for e in els]), app, display)


def id_of(s, **want):
    return next(n for n, e in s.table.elements.items() if want.items() <= e.items())


class App:
    """The Mac app: answers element queries and commands, says `approve`."""

    def __init__(self, *els):
        self.els, self.name, self.approve = list(els), "Mail", True
        self.ran, self.asked = [], []

    async def play(self, ws):
        async for msg in ws:
            event = json.loads(msg)
            d = event["data"]
            match event["type"]:
                case "ax.query":
                    els = self.els if self.name else []
                    await send(
                        ws, "ax.result", query_id=d["query_id"], app=self.name, elements=els, windows=[], frame=SIZE
                    )
                case "confirm.request":
                    self.asked.append(d["summary"])
                    await send(ws, "confirm.reply", confirm_id=d["confirm_id"], approved=self.approve)
                case "computer.commands":
                    self.ran += [c["line"] for c in d["cmds"]]
                    results = [dict(cmd_id=c["cmd_id"], at=1, ok=True) for c in d["cmds"]]
                    await send(ws, "computer.command.results", results=results)


@asynccontextmanager
async def session(app):
    hub = Hub(Config(provider="fake", decider="local", stt="fake:search"))
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            modes = ["dry-run", "background"]
            await send(ws, "session.create", mode="background", modes=modes, capabilities=["ax.query"])
            player = asyncio.create_task(app.play(ws))
            try:
                async with asyncio.timeout(10):
                    await ws.send(frame())
                    await send(ws, "media.frame.meta", seq=17, display=7)
                    while not hub.sessions:
                        await asyncio.sleep(0.005)
                    s = next(iter(hub.sessions))
                    await s.ring.wait_first()
                    yield s
            finally:
                player.cancel()


def play(app, scenario):
    async def run():
        async with session(app) as s:
            return await scenario(s)

    return asyncio.run(run())


async def look(s):
    """observe, as (elements_table, id by a piece of its line)."""
    seen = await s.call("observe", elements=True)

    def n(text):
        return next(line.split()[0] for line in seen["elements"] if text in line)

    return seen["elements_table"], n


# ----------------------------------------------------------------- the list
def test_observe_lists_the_front_apps_elements():
    async def scenario(s):
        seen = await s.call("observe", elements=True)
        assert seen["elements_app"] == "Mail" and seen["elements_table"]
        assert seen["elements"][:2] == ['#1 textfield "Search" @34,16', '#2 button "Open" @105,16']
        assert (seen["width"], seen["height"]) == (128, 96)
        assert not {"elements", "elements_table"} & (await s.call("observe")).keys()

    play(App(SEND, FIELD, OPEN), scenario)


def test_what_is_open_on_top_and_controls_come_first():
    menu = el("AXMenuItem", 40, 70, title="Copy", layer="menu")
    text = el("AXStaticText", 0, 0, value="Inbox")
    t = number("t", 1, SIZE, [text, OPEN, menu])
    assert [e.get("title") or e["value"] for e in t.elements.values()] == ["Copy", "Open", "Inbox"]


def test_no_list_still_gives_the_screenshot_and_says_why():
    app = App(OPEN)
    app.name = None  # a password manager in front, or no app

    async def scenario(s):
        seen = await s.call("observe", elements=True)
        assert seen["jpeg"] and seen["elements"] == [] and "password manager" in seen["elements_note"]
        assert "elements_table" not in seen

    play(app, scenario)


@pytest.mark.parametrize(("name", "why"), [("Mail", "use coordinates"), ("loginwindow", "screen is locked")])
def test_an_empty_list_says_why(name, why):
    app = App()
    app.name = name

    async def scenario(s):
        seen = await s.call("observe", elements=True)
        assert seen["elements"] == [] and why in seen["elements_note"]

    play(app, scenario)


def test_a_long_list_is_cut_and_says_so():
    t = number("t", 1, [1000, 1000], [el("AXButton", 1, 3 * i, title=f"b{i}") for i in range(200)])
    assert t.truncated and len(t.lines()) == 150 and len(t) == 200
    assert not number("t", 1, SIZE, [OPEN]).truncated


# ----------------------------------------------------------------- acting by number
def test_press_clicks_the_centre():
    app = App(FIELD, OPEN)

    async def scenario(s):
        table, n = await look(s)
        done = await s.call("act", lines=[f"press {n('Open')}"], table=table)
        assert done == [f"press {n('Open')} (ok)"]

    play(app, scenario)
    assert app.ran == ["click 105 16"] and app.asked == []


def test_an_element_that_moved_is_clicked_where_it_is_now():
    app = App(OPEN)

    async def scenario(s):
        table, n = await look(s)
        app.els = [{**OPEN, "x": 20, "y": 70}]
        await s.call("act", lines=[f"press {n('Open')}"], table=table)

    play(app, scenario)
    assert app.ran == ["click 35 76"]


def test_a_later_line_reads_the_screen_again():
    """The first press moved the second button: it is found where it went."""
    app = App(FIELD, OPEN)

    async def scenario(s):
        table, n = await look(s)
        reads = 0
        ax_reply = s.ax_reply

        async def moving():
            nonlocal reads
            reads += 1
            if reads == 2:
                app.els = [FIELD, {**OPEN, "y": 40}]
            return await ax_reply()

        s.ax_reply = moving
        await s.call("act", lines=[f"focus {n('Search')}", f"press {n('Open')}"], table=table)

    play(app, scenario)
    assert app.ran == ["click 34 16", "click 105 46"]


@pytest.mark.parametrize("change", ["gone", "app"])
def test_what_is_not_there_any_more_is_not_clicked(change):
    app = App(FIELD, OPEN)

    async def scenario(s):
        table, n = await look(s)
        if change == "gone":
            app.els = [FIELD]
        else:
            app.name = "Notes"
        return await s.call("act", lines=[f"press {n('Open')}", "press cmd+c"], table=table)

    done = play(app, scenario)
    assert len(done) == 1 and "stale_target" in done[0] and app.ran == []


def test_an_older_list_keeps_its_own_numbers():
    app = App(OPEN)

    async def scenario(s):
        table, n = await look(s)
        old = n("Open")
        app.els = [FIELD, OPEN]
        _, n = await look(s)
        assert n("Open") != old == n("Search")
        await s.call("act", lines=[f"press {old}"], table=table)

    play(app, scenario)
    assert app.ran == ["click 105 16"]


def test_type_clicks_the_field_first():
    app = App(FIELD, OPEN)

    async def scenario(s):
        table, n = await look(s)
        await s.call("act", lines=[f'type {n("Search")} "a \\"b\\""'], table=table)

    play(app, scenario)
    assert app.ran == ["click 34 16", 'type "a \\"b\\""']


@pytest.mark.parametrize("line", ['type {} "x"', "focus {}"])
def test_focus_and_type_never_press_a_button(line):
    app = App(OPEN)

    async def scenario(s):
        table, n = await look(s)
        return await s.call("act", lines=[line.format(n("Open"))], table=table)

    assert "not_a_text_field" in play(app, scenario)[0] and app.ran == []


@pytest.mark.parametrize("approve", [True, False])
def test_the_gate_is_told_what_is_pressed(approve):
    app = App(SEND)
    app.approve = approve

    async def scenario(s):
        table, n = await look(s)
        return await s.call("act", lines=[f"press {n('Send')}"], table=table)

    done = play(app, scenario)
    assert len(app.asked) == 1 and 'button "Send"' in app.asked[0]
    assert app.ran == (["click 19 66"] if approve else []) and ("denied" in done[0]) is not approve


def test_the_gate_judges_the_button_not_the_icon_in_it():
    app = App({**SEND, "w": 60}, el("AXImage", 30, 62, w=8, h=8, label="arrow"))

    async def scenario(s):
        table, n = await look(s)
        await s.call("act", lines=[f"press {n('Send')}"], table=table)

    play(app, scenario)
    assert len(app.asked) == 1 and "Send" in app.asked[0]


def test_a_pixel_click_after_a_numbered_line_is_not_judged_by_the_old_list():
    app = App(FIELD, SEND)

    async def scenario(s):
        table, n = await look(s)
        await s.call("act", lines=[f"focus {n('Search')}", "click 19 66"], table=table)

    play(app, scenario)
    assert app.ran == ["click 34 16", "click 19 66"] and app.asked == []


def test_numbers_need_the_list_they_came_from():
    app = App(OPEN)

    async def scenario(s):
        table, _ = await look(s)
        with pytest.raises(ValueError, match="elements_table"):
            await s.call("act", lines=["press #1"])
        with pytest.raises(ValueError, match="unknown elements_table"):
            await s.call("act", lines=["press #1"], table="nope")
        with pytest.raises(ValueError, match="line 2: no element #99"):
            await s.call("act", lines=["press #1", "press #99"], table=table)

    play(app, scenario)
    assert app.ran == []


def test_old_lists_are_dropped():
    kept = ShownTables()
    for i in range(KEPT + 1):
        kept.put(Shown(number(f"t{i}", 1, SIZE, [OPEN])))
    assert kept.get("t1") and kept.get(f"t{KEPT}")
    with pytest.raises(ValueError, match="observe again"):
        kept.get("t0")


# ----------------------------------------------------------------- the same element?
def test_a_repeated_name_must_be_in_an_unchanged_row():
    """Every mail has a Delete. When the list moves up one, the next mail's
    Delete is in the same place with the same name."""
    before = shown(*row(10, "From Ann"), *row(40, "From Bob"))
    ann = id_of(before, title="Delete", y=10)
    assert relocate(before, ann, shown(*row(10, "From Ann"), *row(40, "From Bob")))["y"] == 10
    with pytest.raises(StaleElement):
        relocate(before, ann, shown(*row(10, "From Bob"), *row(40, "From Cy")))
    with pytest.raises(StaleElement):  # one Delete left, and it is Bob's
        relocate(before, ann, shown(*row(10, "From Bob")))


def test_an_unnamed_element_must_not_have_moved():
    box = el("AXCheckBox", 10, 10, ancestor="Options")
    assert relocate(shown(box), 1, shown(box))
    with pytest.raises(StaleElement):
        relocate(shown(box), 1, shown({**box, "y": 60}))


def test_a_menu_over_it_takes_the_click():
    menu = el("AXMenuItem", 85, 5, w=40, h=30, title="Paste", layer="menu")
    before = shown(OPEN)
    with pytest.raises(StaleElement, match="covered by an open menu"):
        relocate(before, 1, shown(OPEN, menu))


def test_another_screen_or_size_is_stale():
    for now in (shown(OPEN, display=8), shown(OPEN, size=[200, 100])):
        with pytest.raises(StaleElement, match="screen changed"):
            relocate(shown(OPEN), 1, now)


# ----------------------------------------------------------------- MCP
def test_an_mcp_agent_reads_the_list_and_acts_on_it():
    app = App(FIELD, OPEN)

    async def scenario(s):
        async with create_connected_server_and_client_session(build(s)) as c:
            got = await c.call_tool("freefall_observe", {})
            seen = json.loads(got.content[0].text)
            assert got.content[1].type == "image" and '#2 button "Open" @105,16' in seen["elements"]
            args = {"lines": ["press #2"], "elements_table": seen["elements_table"]}
            assert not (await c.call_tool("freefall_act", args)).isError
            bare = json.loads((await c.call_tool("freefall_observe", {"elements": False})).content[0].text)
            assert "elements" not in bare

    play(app, scenario)
    assert app.ran == ["click 105 16"]
