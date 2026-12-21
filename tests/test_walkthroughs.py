# SPDX-License-Identifier: Apache-2.0
"""The examples' walkthroughs: their steps read, their READMEs written from them, pictures there."""

import runpy
import sys
from pathlib import Path

import pytest

from scripts import walkthroughs
from scripts.walkthroughs import (
    EXAMPLES,
    FOLDER,
    Add,
    Check,
    Expand,
    Fill,
    New,
    Pick,
    Press,
    Select,
    Step,
    StepsError,
    Walkthrough,
    picture,
)
from scripts.walkthroughs.readme import (
    BEGIN,
    END,
    quote,
    said,
    section,
    span,
    value,
    with_section,
)

#: markdownlint's longest line.
LINE_LIMIT = 100
#: How many lines the long text below is wrapped to.
WRAPPED = 3
STEPS = sorted(EXAMPLES.glob(f"*/{FOLDER}/steps.toml"))


def steps(tmp_path: Path, text: str) -> Path:
    """A ``steps.toml`` holding ``text``."""
    path = tmp_path / "steps.toml"
    _ = path.write_text(text, "utf-8")
    return path


def refused(tmp_path: Path, text: str) -> str:
    """Why ``text`` is no walkthrough, as `StepsError` says it, but for the path."""
    path = steps(tmp_path, text)
    with pytest.raises(StepsError) as caught:
        _ = Walkthrough.read(path)
    return str(caught.value).removeprefix(f"{path}: ")


@pytest.mark.parametrize("path", STEPS, ids=[p.parent.parent.name for p in STEPS])
def test_an_example_s_steps_read(path: Path) -> None:
    assert Walkthrough.read(path).steps != ()


@pytest.mark.parametrize("path", STEPS, ids=[p.parent.parent.name for p in STEPS])
def test_an_example_s_pictures_are_its_steps_shots(path: Path) -> None:
    shown = {
        picture(number)
        for number, step in enumerate(Walkthrough.read(path).steps, 1)
        if step.shot is not None
    }
    there = {f"{FOLDER}/{p.name}" for p in path.parent.glob("*.webp")}
    assert there == shown, "run: python -m e2e.walkthroughs " + path.parent.parent.name


def test_the_readmes_are_current() -> None:
    assert walkthroughs.stale(EXAMPLES) == [], "run: python -m scripts.walkthroughs"


def test_every_verb_is_read(tmp_path: Path) -> None:
    path = steps(
        tmp_path,
        """
[[step]]
title = "All of them"
say = "  Why.  "
do = [
    { new = "flow" },
    { select = "writer" },
    { press = "+ llm" },
    { press = "Add", in = "Then" },
    { fill = "Name", text = "critic" },
    { fill = "Kind", text = "", in = ["Then", "Afterwards"] },
    { add = "example", to = "Tags" },
    { pick = "Kind", option = "by", in = "When" },
    { check = "Can finish the conversation" },
    { uncheck = "planner", in = "Among" },
    { expand = "Advanced" },
]
shot = "inspector"

[[step]]
title = "Another"
say = "Why not."
do = [{ press = "Save" }]
""",
    )
    assert Walkthrough.read(path) == Walkthrough(
        (
            Step(
                "All of them",
                "Why.",
                (
                    New("flow"),
                    Select("writer"),
                    Press("+ llm"),
                    Press("Add", ("Then",)),
                    Fill("Name", "critic"),
                    Fill("Kind", "", ("Then", "Afterwards")),
                    Add("Tags", "example"),
                    Pick("Kind", "by", ("When",)),
                    Check("Can finish the conversation"),
                    Check("planner", ("Among",), ticked=False),
                    Expand("Advanced"),
                ),
                "inspector",
            ),
            Step("Another", "Why not.", (Press("Save"),)),
        )
    )


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("", "no steps: each is a [[step]]"),
        ("step = []", "no steps: each is a [[step]]"),
        ("step = [1]", "step 1: not a table"),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = "x" }]\nwhy = 1',
            "step 1: no such key why",
        ),
        ('[[step]]\ntitle = "t"\nsay = "s"', "step 1: no do (a list of actions)"),
        ('[[step]]\ntitle = "t"\nsay = "s"\ndo = []', "step 1: no do (a list of actions)"),
        ('[[step]]\ntitle = "t"\nsay = "s"\ndo = [1]', "step 1, action 1: not a table"),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ text = "x" }]',
            "step 1, action 1: one of new, select, press, fill, add, pick, check, uncheck, expand",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = "x", select = "y" }]',
            "step 1, action 1: one of new, select, press, fill, add, pick, check, uncheck, expand",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ new = "x", in = "y", to = "z" }]',
            "step 1, action 1: new takes no in, to",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = " " }]',
            "step 1, action 1: no press (text)",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = "x", in = 1 }]',
            "step 1, action 1: in is a part's name, or a list of them",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = "x", in = ["a", 1] }]',
            "step 1, action 1: in is a part's name, or a list of them",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ fill = "x" }]',
            "step 1, action 1: no text (text, empty to clear the box)",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ add = "x" }]',
            "step 1, action 1: no to (text)",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ pick = "x" }]',
            "step 1, action 1: no option (text)",
        ),
        (
            '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = "x" }]\nshot = "all"',
            "step 1: shot is one of page, library, canvas, inspector",
        ),
        ('[[step]]\nsay = "s"\ndo = [{ press = "x" }]', "step 1: no title (text)"),
        ('[[step]]\ntitle = "t"\ndo = [{ press = "x" }]', "step 1: no say (text)"),
    ],
)
def test_what_is_not_a_walkthrough_is_said(tmp_path: Path, text: str, why: str) -> None:
    assert refused(tmp_path, text) == why


def test_each_action_is_said_by_the_labels_it_clicks() -> None:
    assert [
        said(action)
        for action in (
            New("reflection"),
            Select("writer"),
            Press("+ llm"),
            Press("+ condition", ("Then", "Afterwards")),
            Fill("Name", "critic"),
            Fill("Description", "Writes the post."),
            Fill("Reason", "", ("Then",)),
            Add("Tags", "example"),
            Pick("Kind", "by", ("When",)),
            Check("Can finish the conversation"),
            Check("planner", ("Among",), ticked=False),
            Expand("Advanced"),
        )
    ] == [
        ("Type *reflection* in **New flow's name**, and press **New**.", None),
        ("Select **writer** in the Library.", None),
        ("Press **+ llm**.", None),
        ("Under **Afterwards** in **Then**, press **+ condition**.", None),
        ("Set **Name** to `critic`.", None),
        ("Set **Description** to `Writes the post.`", None),
        ("Under **Then**, set **Reason** to empty.", None),
        ("Add `example` to **Tags**.", None),
        ("Under **When**, set **Kind** to *by*.", None),
        ("Tick **Can finish the conversation**.", None),
        ("Under **Among**, untick **planner**.", None),
        ("Open **Advanced**.", None),
    ]


def test_a_long_value_comes_after_its_line() -> None:
    assert value('{"text": "{result}"}') == (' `{"text": "{result}"}`.', None)
    assert value('{\n  "a": 1\n}') == (":", '```json\n{\n  "a": 1\n}\n```')
    assert value("[1, 2]" + " " * 60) == (":", "```json\n[1, 2]" + " " * 60 + "\n```")
    assert value("a `b`") == (":", "> a \\`b\\`")
    assert value('"just a string, but a long one, longer than sixty characters"') == (
        ":",
        '> "just a string, but a long one, longer than sixty characters"',
    )


def test_json_with_a_line_too_long_for_a_block_is_a_code_span_over_lines() -> None:
    long = "x " * 60
    shown, block = value('{\n  "a": "' + long.strip() + '"\n}')
    assert shown == ":"
    assert block == span('{"a": "' + long.strip() + '"}')


def test_a_span_is_broken_at_its_spaces_and_no_line_starts_as_other_than_text() -> None:
    code = " ".join(["word"] * 18 + ["- dash", "#", "> q", "1.", "`"] + ["word"] * 20)
    lines = span(code).split("\n")
    assert all(len(line) <= LINE_LIMIT for line in lines)
    assert " ".join(lines) == f"``{code}``"  # each break was a space; a backtick in it: two
    assert all(line[0] not in "-#>1`" for line in lines[1:])
    assert span("`a`") == "`` `a` ``"
    assert span("x" * 120 + " y") == "`" + "x" * 120 + "\ny`"  # a word longer than a line goes over


def test_the_start_is_wrapped_its_command_in_one_line() -> None:
    files = tuple(f"a_file_with_a_long_name_{n}.py" for n in range(3))
    start = section(Walkthrough((), files)).split("\n\n")[2]
    assert all(len(line) <= LINE_LIMIT for line in start.split("\n"))
    assert "`waldiez edit .`." in start.replace("\n", " ")
    assert "\u00a0" not in start


def test_a_quote_shows_the_text_as_it_is() -> None:
    text = (
        "Answer in *one* line, about [this] or <that>: a_b, _c_ and \\.\n"
        "- not a list\n"
        "1. nor this\n"
        "\n"
        "# nor a heading\n"
        "> nor a quote\n"
        "   \n"
        "{context.x}"
    )
    assert quote(text) == (
        "> Answer in \\*one\\* line, about \\[this\\] or &lt;that>: a_b, \\_c\\_ and \\\\.  \n"
        "> \\- not a list  \n"
        "> 1\\. nor this\n"
        ">\n"
        "> \\# nor a heading  \n"
        "> \\> nor a quote  \n"
        ">\n"
        "> {context.x}"
    )


def test_a_quote_is_wrapped_to_the_line_limit_and_a_line_it_starts_stays_text() -> None:
    text = "word " * 18 + "- dash " + "word " * 30
    lines = quote(text.strip()).splitlines()
    assert all(len(line) <= LINE_LIMIT for line in lines)
    assert len(lines) == WRAPPED
    assert not any(line.startswith("> - ") for line in lines)


def test_a_section_lists_the_steps_values_added_to_one_list_said_once() -> None:
    walk = Walkthrough(
        (
            Step(
                "Start",
                "Why.",
                (
                    New("flow"),
                    Add("Tags", "a"),
                    Add("Tags", "b"),
                    Add("Tags", "c"),
                    Add("Listens on", "x/y"),
                    Fill("Prompt", "first\n\nsecond"),
                    Add("Tags", "d"),
                ),
                "page",
            ),
            Step("End", "Then.", (Fill("Prompt", "only\n\nthis"),)),
        )
    )
    assert section(walk).split("\n\n") == [
        BEGIN,
        "## Build it in the editor",
        "In an empty folder, start the editor: `waldiez edit .`. Then, step by step:",
        "### 1. Start",
        "Why.",
        (
            "- Type *flow* in **New flow's name**, and press **New**.\n"
            "- Add `a`, `b` and `c` to **Tags**.\n"
            "- Add `x/y` to **Listens on**.\n"
            "- Set **Prompt** to:"
        ),
        "> first\n>\n> second",
        "- Add `d` to **Tags**.",
        "![Start](walkthrough/01.webp)",
        "### 2. End",
        "Then.",
        "- Set **Prompt** to:",
        "> only\n>\n> this",
        f"{END}\n",
    ]


def test_a_readme_s_section_is_written_in_place_or_at_its_end() -> None:
    walk = Walkthrough((Step("Only", "Why.", (Press("Save"),)),))
    written = section(walk)
    assert with_section("# Example\n", walk) == "# Example\n\n" + written
    before, after = "# Example\n\nAbove.\n\n", "\nBelow.\n"
    assert with_section(f"{before}{BEGIN}\nold\n{END}\n{after}", walk) == before + written + after
    assert (
        with_section(f"# Example\n{END}\n{BEGIN}\n", walk)
        == f"# Example\n{END}\n{BEGIN}\n\n{written}"
    )


def test_a_walkthrough_starts_with_the_example_s_own_files(tmp_path: Path) -> None:
    folder = tmp_path / FOLDER
    folder.mkdir()
    _ = (tmp_path / "tools.py").write_text("", "utf-8")
    _ = (tmp_path / "data.csv").write_text("", "utf-8")
    step = '[[step]]\ntitle = "t"\nsay = "s"\ndo = [{ press = "x" }]\n'
    path = steps(folder, f'files = ["tools.py", "data.csv"]\n{step}')
    walk = Walkthrough.read(path)
    assert walk.files == ("tools.py", "data.csv")
    assert "In a folder with a copy of [tools.py](tools.py) and [data.csv](data.csv), start" in (
        section(walk)
    )
    assert refused(folder, f'files = ["none.py"]\n{step}') == (
        "files is a list of the example's own files' names"
    )
    assert refused(folder, f'files = "tools.py"\n{step}') == (
        "files is a list of the example's own files' names"
    )
    assert refused(folder, f"why = 1\n{step}") == "no such key why"


def test_writing_the_readmes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "one" / FOLDER
    folder.mkdir(parents=True)
    _ = (folder / "steps.toml").write_text(
        '[[step]]\ntitle = "Save"\nsay = "Why."\ndo = [{ press = "Save" }]\n', "utf-8"
    )
    readme = tmp_path / "one" / "README.md"
    _ = readme.write_text("# One\n", "utf-8")
    monkeypatch.setattr(walkthroughs, "EXAMPLES", tmp_path)
    assert walkthroughs.main(["--check"]) == 1
    assert walkthroughs.main([]) == 0
    assert walkthroughs.main(["--check"]) == 0
    assert BEGIN in readme.read_text("utf-8")


def test_the_readmes_are_checked_as_a_module(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["scripts.walkthroughs", "--check"])
    with pytest.raises(SystemExit) as ended:
        _ = runpy.run_module("scripts.walkthroughs", run_name="__main__")
    assert ended.value.code == 0
