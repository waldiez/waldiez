# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The office's shop: what it sells, what an order costs, and placing it.

The rule is here, where no model can bend it: an order over ``LIMIT`` is placed only with a
person's "approve". The catalogue is made up, and nothing is bought: a real `settle` would
send the order to the supplier.
"""

import uuid

from typing_extensions import TypedDict  # pydantic reads `Item`, and needs this one before 3.12

#: The most an order may cost, in euros, with nobody asked.
LIMIT = 100
#: What can be ordered, with its price in euros.
CATALOGUE = {
    "paper": ("Printer paper, 5 reams", 24),
    "pens": ("Pens, box of 20", 9),
    "lamp": ("Desk lamp", 35),
    "headset": ("Headset", 59),
    "chair": ("Office chair", 189),
    "monitor-24": ("Monitor, 24 inch", 139),
    "monitor-32": ("Monitor, 32 inch", 329),
    "laptop": ("Laptop, 14 inch", 1150),
}


class Item(TypedDict):
    """Something to order, by its id in the catalogue."""

    item: str
    quantity: int


class Quote(TypedDict):
    """What an order costs, ``costly`` when a person must approve it; or the ``problem``."""

    problem: str
    lines: str
    total: int
    costly: bool


class Settled(TypedDict):
    """How a request ended (``ordered``, ``declined``, ``nothing to order``); the clerk's note."""

    status: str
    order: str
    lines: str
    total: int
    note: str


def catalogue() -> str:
    """List what can be ordered: each item's id, name and price."""
    listed = [f"- {item}: {name}, {price} euros" for item, (name, price) in CATALOGUE.items()]
    return "\n".join(["The catalogue:", *listed])


def quote(items: list[Item]) -> Quote:
    """Price an order, and say whether a person must approve it."""
    unknown = [each["item"] for each in items if each["item"] not in CATALOGUE]
    if unknown != []:
        return _problem(f"not in the catalogue: {', '.join(unknown)}")
    if any(each["quantity"] < 1 for each in items):
        return _problem("a quantity is 1 or more")
    priced = [(each["quantity"], *CATALOGUE[each["item"]]) for each in items]
    total = sum(quantity * price for quantity, _, price in priced)
    lines = [f"- {quantity} x {name}: {quantity * price} euros" for quantity, name, price in priced]
    return {"problem": "", "lines": "\n".join(lines), "total": total, "costly": total > LIMIT}


def settle(items: list[Item], answer: str, note: str) -> Settled:
    """Place an order, if it needs no approval or the person's answer is "approve"."""
    priced = quote(items)
    status = "ordered"
    if items == [] or priced["problem"] != "":
        status = "nothing to order"
    elif priced["costly"] and answer != "approve":
        status = "declined"
    order = f"PO-{uuid.uuid4().hex[:8]}" if status == "ordered" else ""
    return {
        "status": status,
        "order": order,
        "lines": priced["lines"],
        "total": priced["total"],
        "note": note,
    }


def _problem(said: str) -> Quote:
    return {"problem": said, "lines": "", "total": 0, "costly": False}
