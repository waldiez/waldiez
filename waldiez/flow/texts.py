# SPDX-License-Identifier: Apache-2.0
"""What a turn's text matches, whichever engine took the turn.

A transition can hold on what the turn that just ended said: ``text_contains``
when the text appears anywhere in it, ``text_equals`` when it is the whole of
it ("bye" ends a chat; "I can't find the exit" does not end one on "exit").
For ``text_equals`` the whitespace and punctuation around both texts are left
out (`bare`), so "Bye!" and " quit. " match "bye" and "quit"; what is inside is
compared as it is. Both compare case-insensitively (Unicode case folding)
unless ``case_sensitive``. Decided here once, so every engine, and the editor's
port of it, match alike.
"""

import unicodedata

from .model import TextContains, TextEquals


def bare(text: str) -> str:
    """``text`` without the whitespace and punctuation (Unicode ``P*``) around it."""
    start, end = 0, len(text)
    while start < end and _edge(text[start]):
        start += 1
    while end > start and _edge(text[end - 1]):
        end -= 1
    return text[start:end]


def _edge(char: str) -> bool:
    return char.isspace() or unicodedata.category(char).startswith("P")


def says(text: str, cond: TextContains | TextEquals) -> bool:
    """Whether a turn that said ``text`` meets ``cond``."""
    if isinstance(cond, TextEquals):
        said, wanted = bare(text), bare(cond.text)
        return said == wanted if cond.case_sensitive else said.casefold() == wanted.casefold()
    if cond.case_sensitive:
        return cond.text in text
    return cond.text.casefold() in text.casefold()


__all__ = ["bare", "says"]
