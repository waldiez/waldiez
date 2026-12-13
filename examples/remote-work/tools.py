# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The HR desk's tools: checking a request against the policy, and making the email.

The company is made up and kept here. A real desk would know who is asking from
their sign-in, read the policy from its own system, and send the email.
"""

from typing import NamedTuple, TypedDict


class Department(NamedTuple):
    """A department: who manages it, and how many remote days it allows."""

    name: str
    manager: str
    email: str
    max_days: int


class Request(TypedDict):
    """A request as checked: ``ok`` when the policy allows it, and why in ``answer``."""

    ok: bool
    answer: str
    username: str
    name: str
    department: str
    manager: str
    days: int


HR = Department("HR", "Mary Major", "mary.major@example.com", 4)
RND = Department("R&D", "Richard Roe", "richard.roe@example.com", 10)
EMPLOYEES = {
    "jane": ("Jane Doe", HR),
    "john": ("John Doe", RND),
}


def check_request(username: str, days: int) -> Request:
    """Check the days an employee asks for against their department's limit."""
    found = username.strip().lower()
    if found not in EMPLOYEES:
        return {
            "ok": False,
            "answer": f"There is no employee with the username '{found}'.",
            "username": "",
            "name": "",
            "department": "",
            "manager": "",
            "days": 0,
        }
    name, department = EMPLOYEES[found]
    ok = 1 <= days <= department.max_days
    limit = f"{department.name} allows from 1 to {department.max_days} remote days"
    return {
        "ok": ok,
        "answer": f"{limit}: {days} is {'allowed' if ok else 'not allowed'}.",
        "username": found,
        "name": name,
        "department": department.name,
        "manager": department.manager,
        "days": days,
    }


def make_email(username: str, subject: str, body: str) -> str:
    """Make the email from an employee to their own manager; it is not sent."""
    name, department = EMPLOYEES[username]
    return "\n".join(
        (
            f"From: {name} <{username}@example.com>",
            f"To: {department.manager} <{department.email}>",
            # A header is one line, whatever the model wrote.
            f"Subject: {' '.join(subject.split())}",
            "",
            body,
        )
    )
