# SPDX-License-Identifier: Apache-2.0
"""The report of the examples' runs on a real model: one page, with all each run said.

`e2e.try_examples` keeps each example's last run as a `Record`, so running a few again
leaves the others as they were. The page (``e2e/out/examples/report.html``) has them
all, in one file that needs nothing beside it. ``python -m e2e.examples_report`` writes
it again without running anything.
"""

import base64
import hashlib
import html
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import cast

from e2e import stack

REPORT = stack.OUT / "examples"
PAGE = REPORT / "report.html"
#: A longer text is folded, its beginning shown.
LONG = 900
#: How much of it is shown.
SHOWN = 160


@dataclass
class Asked:
    """A question the run asked its person, and what they answered."""

    question: str
    answer: str


@dataclass
class Record:
    """One example's last run: what it was given, all it said, and what the judge made of it."""

    name: str
    #: The model and the engine it ran on, and when it began.
    model: str
    engine: str
    when: str
    #: The flow it ran (`flow_hash`).
    flow: str
    given: str
    #: The command that runs it the same.
    command: str
    events: list[dict[str, object]] = field(default_factory=list[dict[str, object]])
    #: What the command printed besides the events: questions, warnings, errors.
    printed: str = ""
    asked: list[Asked] = field(default_factory=list[Asked])
    outcome: str = "did not end"
    reason: str = ""
    usd: float = 0.0
    seconds: float = 0.0
    #: The judge's verdict; None when it was not asked.
    judged: bool | None = None
    #: The pictures it drew, whose files its output names, as data URIs.
    pictures: list[str] = field(default_factory=list[str])
    #: What was wrong: how it ended, or what the judge doubts.
    problems: list[str] = field(default_factory=list[str])

    @property
    def good(self) -> bool:
        """Whether it ended well, and was judged to have."""
        return self.outcome == "success" and self.judged is True

    @property
    def turns(self) -> list[dict[str, object]]:
        """Its turns, in order."""
        return [event for event in self.events if event.get("event") == "turn"]

    def save(self) -> None:
        """Keep it, in place of the example's run before it on this engine."""
        text = json.dumps(asdict(self), indent=2, ensure_ascii=False)
        _ = (REPORT / f"{self.name}.{self.engine}.json").write_text(text, "utf-8")


def flow_of(name: str) -> Path:
    """The flow of the example ``name``."""
    return next((stack.EXAMPLES / name).glob("*.waldiez"))


def flow_hash(flow: Path) -> str:
    """What tells one version of a flow from the next."""
    return hashlib.sha256(flow.read_bytes()).hexdigest()[:12]


def picture(path: Path, kind: str) -> str:
    """The picture at ``path`` as an address that holds it."""
    return f"data:image/{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"


def promise(folder: Path) -> str:
    """What the example's README says before how to run it."""
    return (folder / "README.md").read_text("utf-8").split("## Run it")[0]


def records() -> list[Record]:
    """Each example's last run on each engine, but those of examples no longer there."""
    found: list[Record] = []
    for path in sorted(REPORT.glob("*.*.json")):
        kept = cast("dict[str, object]", json.loads(path.read_text("utf-8")))
        asked = [Asked(**each) for each in cast("list[dict[str, str]]", kept.pop("asked"))]
        record = Record(**kept, asked=asked)  # type: ignore[arg-type]  # as `save` wrote it
        if (stack.EXAMPLES / record.name).is_dir():
            found.append(record)
    return found


# ── the page ──────────────────────────────────────────────────────────────────

STYLE = """
:root { color-scheme: light dark; --line: light-dark(#d8dee4, #3a424b);
  --soft: light-dark(#f6f8fa, #1b2027); --good: light-dark(#1a7f37, #57c46c);
  --bad: light-dark(#b42318, #ff8a7a); --quiet: light-dark(#57606a, #a3adb8); }
body { font: 16px/1.5 system-ui, sans-serif; max-width: 62rem; margin: 0 auto; padding: 1.5rem;
  background: light-dark(#fff, #12161b); color: light-dark(#1f2328, #e6eaee); }
h2 { margin-top: 3.5rem; padding-top: 1rem; border-top: 2px solid var(--line); }
h3 { margin: 1.75rem 0 .5rem; font-size: 1.05rem; }
a { color: light-dark(#0a58ca, #7fb2ff); }
table { border-collapse: collapse; width: 100%; } .wide { overflow-x: auto; }
th, td { text-align: left; padding: .35rem .6rem; border-bottom: 1px solid var(--line);
  vertical-align: top; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; margin: .25rem 0; font: .875rem/1.5
  ui-monospace, monospace; }
pre.box { background: var(--soft); padding: .75rem; border-radius: 6px; }
img { max-width: 100%; height: auto; }
summary { cursor: pointer; } .quiet { color: var(--quiet); }
.when { white-space: nowrap; }
.good { color: var(--good); font-weight: 600; } .bad { color: var(--bad); font-weight: 600; }
.turn { border-left: 3px solid var(--line); padding: .1rem 0 .1rem .9rem; margin: .9rem 0; }
.person { border-left-color: light-dark(#8250df, #b794f6); }
"""


def _e(text: object) -> str:
    return html.escape(str(text))


def _laid_out(text: str) -> str:
    """``text``, indented when it is JSON, its strings' lines on lines of their own."""
    if text.lstrip().startswith(("{", "[")):
        try:
            laid_out = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            return laid_out.replace("\\n", "\n")
        except ValueError:
            return text
    return text


def _text(text: str) -> str:
    """What was said, folded when it is long."""
    text = _laid_out(text)
    if len(text) <= LONG:
        return f"<pre>{_e(text)}</pre>"
    start = _e(" ".join(text[:SHOWN].split()))
    return (
        f"<details><summary>{start}… <span class=quiet>({len(text):,} characters)</span>"
        f"</summary><pre>{_e(text)}</pre></details>"
    )


def _folded(title: str, inside: str) -> str:
    return f"<details><summary>{_e(title)}</summary>{inside}</details>"


def _picture(folder: Path) -> str:
    """The flow on the canvas, light or dark as the page is."""
    light, dark = (
        picture(folder / f"canvas-{scheme}.webp", "webp") for scheme in ("light", "dark")
    )
    return (
        f'<picture><source srcset="{dark}" media="(prefers-color-scheme: dark)">'
        f'<img src="{light}" alt="The flow on the canvas"></picture>'
    )


def _verdict(record: Record) -> str:
    if record.good:
        return '<span class="good">good</span>'
    doubted = record.outcome == "success"
    return f'<span class="bad">{"doubted" if doubted else "failed"}</span>'


def _participants(document: dict[str, object]) -> dict[str, dict[str, object]]:
    return cast("dict[str, dict[str, object]]", document["participants"])


def _conversation(record: Record, document: dict[str, object]) -> str:
    """Every turn, each sub-conversation further in."""
    people = {pid for pid, p in _participants(document).items() if p["kind"] == "human"}
    lines: list[str] = []
    for event in record.events:
        inset = f"margin-left:{2 * cast('int', event.get('depth') or 0)}rem"
        where = event.get("conversation")
        if event.get("event") == "turn":
            kind = "turn person" if event.get("speaker") in people else "turn"
            cost = cast("float", event.get("cost_usd") or 0.0)
            spent = f", ${cost:.4f}" if cost else ""
            lines.append(
                f'<div class="{kind}" style="{inset}"><b>{_e(event.get("speaker"))}</b>'
                f" <span class=quiet>{_e(where)}, turn {_e(event.get('turn'))}{spent}</span>"
                f"{_text(str(event.get('text')))}</div>"
            )
        elif event.get("event") == "end":
            lines.append(
                f'<p class="quiet" style="{inset}">{_e(where)} ended:'
                f" {_e(event.get('reason'))} ({_e(event.get('outcome'))})</p>"
            )
    return "\n".join(lines) or "<p>No turn was taken.</p>"


def _notes(record: Record, flow: Path, document: dict[str, object]) -> list[str]:
    """What can be said of the run without asking a model."""
    spoke = {turn.get("speaker") for turn in record.turns}
    silent = sorted(set(_participants(document)) - spoke)
    notes = [f"Never spoke: {', '.join(silent)}."] if silent else []
    if record.flow != flow_hash(flow):
        notes.append("The flow has changed since this run: run it again.")
    if record.judged is None:
        notes.append("No judge has read it.")
    return notes


def _section(record: Record) -> str:
    """One example's run, whole."""
    flow = flow_of(record.name)
    document = cast("dict[str, object]", json.loads(flow.read_text("utf-8")))
    notes = [*record.problems, *_notes(record, flow, document)]
    done = record.events[-1] if record.events else {}
    output = json.dumps(done.get("output"), indent=2, ensure_ascii=False)
    asked = "".join(
        f"<pre class=box>{_e(each.question)}\n\n→ {_e(each.answer)}</pre>" for each in record.asked
    )
    raw = "\n".join(json.dumps(event, ensure_ascii=False) for event in record.events)
    prompts = "".join(
        f"<h4>{_e(pid)} <span class=quiet>{_e(part['kind'])}</span></h4>"
        f"<pre class=box>{_e(_prompt(part))}</pre>"
        for pid, part in _participants(document).items()
    )
    told = promise(flow.parent).split("\n", 1)[1].split("![")[0].strip()
    drawn = "".join(f'<img src="{_e(each)}" alt="What it drew">' for each in record.pictures)
    turns = f"{len(record.turns)} turn{'' if len(record.turns) == 1 else 's'}"
    told_by = f"{_e(record.engine)} · {_e(record.model)} · {_e(record.when)}"
    facts = f"{told_by} · {turns} · {record.seconds:.0f} s · ${record.usd:.3f}"
    parts = [
        f'<h2 id="{_anchor(record)}">{_e(document["name"])}</h2>',
        f"<p>{_verdict(record)} · {facts}</p>",
        "<ul>" + "".join(f"<li>{_e(note)}</li>" for note in notes) + "</ul>" if notes else "",
        f"<h3>What it should do</h3><pre class=box>{_e(told)}</pre>",
        _folded("The flow", _picture(flow.parent) + prompts),
        f"<h3>What it was given</h3><pre class=box>{_e(_laid_out(record.given))}</pre>",
        f"<h3>What was said</h3>{_conversation(record, document)}",
        f"<h3>What it gave back</h3><pre class=box>{_e(output)}</pre>{drawn}",
        f"<h3>How it ended</h3><p>{_e(record.outcome)}: {_e(record.reason)}</p>",
        _folded("What its person was asked, as it was shown to them", asked) if asked else "",
        _folded(
            "The log", f"<pre class=box>{_e(record.printed or 'nothing else')}\n\n{_e(raw)}</pre>"
        ),
        f"<p class=quiet>Run it yourself:</p><pre class=box>{_e(record.command)}</pre>",
    ]
    return "\n".join(part for part in parts if part)


def _prompt(part: dict[str, object]) -> str:
    """What a participant is told, or else what it is."""
    prompt = part.get("prompt")
    if isinstance(prompt, list):
        return "\n".join(cast("list[str]", prompt))
    if isinstance(prompt, str):
        return prompt
    return json.dumps({k: v for k, v in part.items() if k not in {"kind", "name"}}, indent=2)


def _anchor(record: Record) -> str:
    return f"{record.name}-{record.engine}"


def page(runs: list[Record]) -> str:
    """The report: a table of all the runs, then each one."""
    ran = {record.name for record in runs}
    missing = sorted(folder.parent.name for folder in stack.EXAMPLES.glob("*/*.waldiez"))
    missing = [name for name in missing if name not in ran]
    rows = "\n".join(
        f'<tr><td><a href="#{_anchor(r)}">{_e(r.name)}</a></td><td>{_verdict(r)}</td>'
        f"<td>{_e(r.reason)}</td><td>{_e(r.engine)}</td><td class=n>{len(r.turns)}</td>"
        f"<td class=n>{r.seconds:.0f} s</td><td class=n>${r.usd:.3f}</td>"
        f"<td class=when>{_e(r.when)}</td></tr>"
        for r in sorted(runs, key=lambda r: (r.good, r.name, r.engine))
    )
    good = sum(record.good for record in runs)
    unrun = f"<p>Not run: {_e(', '.join(missing))}.</p>" if missing else ""
    sections = "\n".join(_section(record) for record in runs)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The examples on a real model</title>
<style>{STYLE}</style>
</head>
<body>
<h1>The examples on a real model</h1>
<p><b>{good} of {len(runs)} good.</b> Each is its last run, whole. “Good” is a model's reading of
the run against the example's README, so it can be wrong either way: what was said is below. A
tool an agent calls inside its turn is not shown on its own, and the judge sees no picture.</p>
{unrun}
<div class="wide"><table>
<tr><th>Example</th><th>Verdict</th><th>Ended</th><th>Engine</th><th class=n>Turns</th>
<th class=n>Took</th><th class=n>Cost</th><th>When</th></tr>
{rows}
</table></div>
{sections}
</body>
</html>
"""


def write() -> Path:
    """Write the page from the runs kept; where it is."""
    REPORT.mkdir(parents=True, exist_ok=True)
    _ = PAGE.write_text(page(records()), "utf-8")
    return PAGE


if __name__ == "__main__":
    _ = sys.stdout.write(f"{write().as_uri()}\n")
