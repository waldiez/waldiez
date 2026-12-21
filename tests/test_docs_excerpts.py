# SPDX-License-Identifier: Apache-2.0
"""What a page quotes of a file is what the file says.

A fenced block that quotes a file says so on the line before it, in a comment
neither GitHub nor the site shows::

    <!-- excerpt: reflection.waldiez#/conversations/write/routing -->

The path is from the page's folder; after ``#``, a JSON pointer into the file.
A ``json`` block is that part of the file, but may leave out an object's keys
(never change a value, nor leave out an item of a list); any other block is
lines of the file, as they are there but for their indentation. What an
example's README quotes of its flow and its tools says what it quotes, but for
its walkthrough's section, which its steps write.
"""

import json
import re
import textwrap
from pathlib import Path
from typing import cast

import pytest

from scripts.walkthroughs.readme import BEGIN, END

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted((ROOT / "docs").glob("*.md"))
READMES = sorted((ROOT / "examples").glob("*/README.md"))
#: The comment naming what the next block quotes, then the block: its language and text.
EXCERPT = re.compile(
    r"^<!-- excerpt: (?P<path>[^#\s]+)(?P<pointer>(?:#\S*)?) -->\n"
    r"(?:```(?P<language>\w+)\n(?P<text>.*?)^```$)?",
    re.MULTILINE | re.DOTALL,
)
#: A fenced block and its language.
FENCE = re.compile(r"^```(\w*)\n.*?^```$", re.MULTILINE | re.DOTALL)
#: What an example's walkthrough quotes, and so must say it quotes.
QUOTED = {"json", "python"}


def resolve(document: object, pointer: str) -> object:
    """The part of ``document`` at ``pointer`` (RFC 6901); KeyError when there is none."""
    found = document
    for raw in pointer.split("/")[1:]:
        part = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(found, dict):
            found = cast("dict[str, object]", found)[part]
            continue
        items = cast("list[object]", found) if isinstance(found, list) else []
        if not part.isdigit() or int(part) >= len(items):
            raise KeyError(pointer)
        found = items[int(part)]
    return found


def within(quoted: object, whole: object) -> bool:
    """Whether ``quoted`` is ``whole``, but for keys left out of its objects."""
    if isinstance(quoted, dict) and isinstance(whole, dict):
        mine, theirs = cast("dict[str, object]", quoted), cast("dict[str, object]", whole)
        return all(key in theirs and within(value, theirs[key]) for key, value in mine.items())
    if isinstance(quoted, list) and isinstance(whole, list):
        mine_items, their_items = cast("list[object]", quoted), cast("list[object]", whole)
        if len(mine_items) != len(their_items):
            return False
        return all(within(a, b) for a, b in zip(mine_items, their_items, strict=True))
    # As JSON writes them, so that 1, 1.0 and true differ.
    return json.dumps(quoted) == json.dumps(whole)


def lines_of(text: str, whole: str) -> bool:
    """Whether ``text`` is lines of ``whole`` in a row, as they are there but for indentation."""
    wanted = textwrap.dedent(text).splitlines()
    have = whole.splitlines()
    return any(
        textwrap.dedent("\n".join(have[at : at + len(wanted)])).splitlines() == wanted
        for at in range(len(have) - len(wanted) + 1)
    )


def excerpt_problems(page: Path) -> list[str]:
    """What the page's excerpts say that their files do not."""
    text = page.read_text("utf-8")
    problems: list[str] = []
    for found in EXCERPT.finditer(text):
        path, pointer = found.group("path"), found.group("pointer")
        language, block = cast("str | None", found.group("language")), found.group("text")
        source = page.parent / path
        if language is None:
            problems.append(f"{path}: no fenced block right after the comment")
        elif not source.is_file():
            problems.append(f"{path}: no such file")
        elif language == "json":
            problems.extend(_json_problems(path + pointer, block, source))
        elif pointer != "":
            problems.append(f"{path}{pointer}: a pointer is only for a json block")
        elif not lines_of(block, source.read_text("utf-8")):
            problems.append(f"{path}: not lines of the file")
    return problems


def _json_problems(where: str, block: str, source: Path) -> list[str]:
    """What the ``json`` block says that the file at ``where`` (``path#pointer``) does not."""
    whole = cast("object", json.loads(source.read_text("utf-8")))
    try:
        part = resolve(whole, where.partition("#")[2])
    except KeyError:
        return [f"{where}: nothing there"]
    quoted = cast("object", json.loads(block))
    return [] if within(quoted, part) else [f"{where}: not what the file says"]


def unsaid(page: Path) -> list[str]:
    """The languages of the page's blocks that quote its example and do not say so.

    Not those of its walkthrough's section: written from its steps, which the
    driver holds to the example's flow (``e2e/walkthroughs.py``).
    """
    text = page.read_text("utf-8")
    start, end = text.find(BEGIN), text.find(END)
    if start != -1 and end > start:
        text = text[:start] + text[end:]
    said = {
        found.start("language") - 3
        for found in EXCERPT.finditer(text)
        if found.group("language") is not None
    }
    return [
        found.group(1)
        for found in FENCE.finditer(text)
        if found.group(1) in QUOTED and found.start() not in said
    ]


@pytest.mark.parametrize(
    "page",
    [*PAGES, *READMES],
    ids=[*(p.stem for p in PAGES), *(p.parent.name for p in READMES)],
)
def test_a_page_s_excerpts_are_what_their_files_say(page: Path) -> None:
    assert excerpt_problems(page) == []


@pytest.mark.parametrize("page", READMES, ids=[p.parent.name for p in READMES])
def test_an_example_says_what_each_of_its_blocks_quotes(page: Path) -> None:
    assert unsaid(page) == []


def test_an_excerpt_that_drifted_is_said(tmp_path: Path) -> None:
    flow = {"a": {"b": [1, {"c": "x", "d": True}], "e/f": 2}}
    _ = (tmp_path / "f.waldiez").write_text(json.dumps(flow), "utf-8")
    _ = (tmp_path / "tools.py").write_text("def f():\n    return 1\n\n\nx = 2\n", "utf-8")
    page = tmp_path / "README.md"
    _ = page.write_text(
        """<!-- excerpt: f.waldiez#/a/b/1 -->
```json
{"c": "x"}
```

<!-- excerpt: f.waldiez#/a/e~1f -->
```json
2
```

<!-- excerpt: tools.py -->
```python
    return 1
```

<!-- excerpt: f.waldiez#/a/b -->
```json
[1]
```

<!-- excerpt: f.waldiez#/a/b/1 -->
```json
{"d": 1}
```

<!-- excerpt: f.waldiez#/a/b/7 -->
```json
1
```

<!-- excerpt: f.waldiez#/a/b/1/c/x -->
```json
1
```

<!-- excerpt: f.waldiez#/a/z -->
```json
1
```

<!-- excerpt: none.waldiez -->
```json
{}
```

<!-- excerpt: tools.py#/a -->
```python
x = 2
```

<!-- excerpt: tools.py -->
```python
x = 3
```

<!-- excerpt: tools.py -->

```python
def f():
```
""",
        "utf-8",
    )
    assert excerpt_problems(page) == [
        "f.waldiez#/a/b: not what the file says",
        "f.waldiez#/a/b/1: not what the file says",
        "f.waldiez#/a/b/7: nothing there",
        "f.waldiez#/a/b/1/c/x: nothing there",
        "f.waldiez#/a/z: nothing there",
        "none.waldiez: no such file",
        "tools.py#/a: a pointer is only for a json block",
        "tools.py: not lines of the file",
        "tools.py: no fenced block right after the comment",
    ]
    assert unsaid(page) == ["python"]
