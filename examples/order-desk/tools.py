# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The order desk's tools: signing a customer in, and starting a return.

The shop is made up and kept here. A real desk would ask its database, and for
more than a username.
"""

import re
from typing import TypedDict


class Order(TypedDict):
    """An order, as the desk may tell its customer."""

    order: str
    product: str
    status: str


class SignedIn(TypedDict):
    """Who the customer is, with their own orders and nobody else's; ``ok`` when they are known."""

    ok: bool
    username: str
    name: str
    orders: list[Order]


NAMES = {"jane": "Jane Doe", "john": "John Doe"}
ORDERS: dict[str, list[Order]] = {
    "jane": [
        {"order": "TR13845", "product": "mattress", "status": "shipped"},
        {"order": "TR29384", "product": "bed frame", "status": "delivered"},
    ],
    "john": [{"order": "TR14234", "product": "pillow", "status": "delivered"}],
}


def sign_in(said: str) -> SignedIn:
    """Sign in the customer whose username is in what they said."""
    known = [word for word in re.findall(r"\w+", said.lower()) if word in NAMES]
    if len(set(known)) != 1:
        return {"ok": False, "username": "", "name": "", "orders": []}
    username = known[0]
    return {"ok": True, "username": username, "name": NAMES[username], "orders": ORDERS[username]}


def start_return(username: str, said: str, handled: str) -> str:
    """Start the return of the order named in ``said``: the customer's own, delivered, and once.

    ``username`` is who signed in and ``handled`` what this answered before on the visit: the
    flow gives both, so no model can name another customer, or start a return again.
    """
    numbers = set(re.findall(r"TR\d+", said.upper()))
    if len(numbers) != 1:
        return "One order at a time, please: which one is it?"
    number = numbers.pop()
    if f"Return R-{number} started" in handled:
        return f"The return of {number} is started already: its label is on its way."
    found = next((o for o in ORDERS.get(username, []) if o["order"] == number), None)
    if found is None:
        return f"{username} has no order {number}."
    if found["status"] != "delivered":
        return f"{number} is {found['status']}: it can be returned once it is delivered."
    return f"Return R-{number} started for the {found['product']}: a label is on its way by email."
