"""Element lists shown to outside agents (MCP `freefall_observe`).

The planner gets a numbered table of the app's buttons and fields with each
frame. An MCP agent gets the same kind of table from `freefall_observe` and
sends its id back with `freefall_act`, so `press #12` always means the 12 that
agent was shown, however many agents share the app and whatever is on screen
by then.

Two kinds of session:

- With a target app the client pushes its own tables and re-reads the element
  itself (`stale_target`), so the line goes out as it is.
- On the whole screen the client keeps no tables. The brain asks for the front
  app's elements (`ax.query`), numbers them here, and before each `#N` line
  asks again: the element must still be there and be the same one. The line
  then goes out as a click on its centre, through the same safety gate, which
  is told what the element is.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

from ..commands import NAME_KEYS, element_describe
from ..elements import ACTIONABLE, MAX_ELEMENTS, MAX_WIRE_ELEMENTS, SECURE_ROLES, ElementTable, parse_table

KEPT = 32  # shown tables remembered per session, oldest dropped first
NEAR_PX = 8  # an element within this many pixels has not moved


class StaleElement(ValueError):
    """The element the agent was shown is not there any more, or not surely."""

    def __init__(self, why: str):
        super().__init__(f"stale_target: {why}; call freefall_observe again")


@dataclass
class Shown:
    """One list as an agent got it. `native`: the client's own table, which
    the client resolves itself."""

    table: ElementTable
    app: str | None = None
    display: int | None = None
    native: bool = False


class ShownTables:
    def __init__(self) -> None:
        self._kept: OrderedDict[str, Shown] = OrderedDict()

    def put(self, shown: Shown) -> None:
        self._kept[shown.table.table] = shown
        self._kept.move_to_end(shown.table.table)
        while len(self._kept) > KEPT:
            self._kept.popitem(last=False)

    def get(self, table_id: str) -> Shown:
        shown = self._kept.get(table_id)
        if shown is None:
            raise ValueError(f"unknown elements_table {table_id[:64]!r}; call freefall_observe again")
        return shown


def number(table_id: str, frame_seq: int, size: list[int], elements: list[dict]) -> ElementTable:
    """An `ax.result` element list as a numbered table, in the client's own
    order (ElementOrdering): what is open on top first, then controls before
    text, each group in reading order."""

    def rank(e: dict) -> tuple:
        group = (0 if e.get("layer") else 2) + (0 if e.get("role") in ACTIONABLE else 1)
        x, y = e.get("x"), e.get("y")
        return group, y // 8 if type(y) is int else 0, x if type(x) is int else 0

    ordered = sorted((e for e in elements if isinstance(e, dict)), key=rank)[:MAX_WIRE_ELEMENTS]
    table = parse_table(
        dict(
            table=table_id,
            frame_seq=frame_seq,
            frame=size,
            elements=[{**e, "n": n} for n, e in enumerate(ordered, 1)],
        ),
        limit=MAX_WIRE_ELEMENTS,  # `lines` shows MAX_ELEMENTS; the rest helps tell rows apart
    )
    # The client stops at MAX_WIRE_ELEMENTS, so that many means there may be more.
    table.truncated = len(table) > MAX_ELEMENTS or len(elements) >= MAX_WIRE_ELEMENTS
    return table


def centre(el: dict) -> tuple[int, int]:
    return el["x"] + el["w"] // 2, el["y"] + el["h"] // 2


def _identity(el: dict) -> tuple:
    return (el["role"], *(el.get(k) for k in NAME_KEYS), el.get("ancestor"), el.get("dialog"))


def _in_place(a: dict, b: dict) -> bool:
    return all(abs(a[k] - b[k]) <= NEAR_PX for k in ("x", "y", "w", "h"))


def _row(table: ElementTable, el: dict) -> list[tuple]:
    """Everything level with `el`: what tells one row's Delete from the next."""
    top, bottom = el["y"], el["y"] + el["h"]
    return sorted(
        (
            repr((_identity(e), e.get("value"), e["x"] // NEAR_PX))
            for e in table.elements.values()
            if e["y"] < bottom and top < e["y"] + e["h"]
        ),
    )


def relocate(shown: Shown, n: int, now: Shown) -> dict:
    """Element `n` of `shown` as it is `now`. Raises StaleElement unless it is
    surely the same element: a name nothing else shares may have moved; one
    that repeats (a Delete in every row) must be in place in an unchanged row."""
    old = shown.table.elements[n]
    what = element_describe(old)
    if now.app != shown.app:
        raise StaleElement(f"another app is in front, so {what} is not what #{n} was")
    if now.display != shown.display or not now.table.fits(shown.table.width, shown.table.height):
        raise StaleElement("the captured screen changed")
    key = _identity(old)
    named = old["role"] not in SECURE_ROLES and any(old.get(k) for k in NAME_KEYS)
    alike = [e for e in now.table.elements.values() if _identity(e) == key]
    before = sum(_identity(e) == key for e in shown.table.elements.values())
    if len(alike) == 1 and before == 1 and (named or _in_place(old, alike[0])):
        found = alike[0]
    else:
        here = [e for e in alike if _in_place(old, e)]
        if len(here) != 1 or _row(shown.table, old) != _row(now.table, here[0]):
            raise StaleElement(f"{what} is gone, moved or no longer the only match")
        found = here[0]
    x, y = centre(found)
    for e in now.table.elements.values():
        # A menu or dialog that opened over it would take the click.
        if (
            e.get("layer")
            and not found.get("layer")
            and e["x"] <= x < e["x"] + e["w"]
            and e["y"] <= y < e["y"] + e["h"]
        ):
            raise StaleElement(f"{what} is covered by an open {e['layer']}")
    return found
