# Examples

Flows in waldiez's format (schema 1), each in a folder of its own with a README saying
what it shows, and a notebook that runs it.

Check one, run it in the terminal, edit it, or open its notebook:

```sh
waldiez validate examples/reflection/reflection.waldiez
waldiez run examples/reflection/reflection.waldiez -i "Write a short post about bees."
waldiez edit examples/reflection/reflection.waldiez
```

`--llm fake` tries a flow with no model or key. A flow's notebook needs
`pip install "waldiez[notebook]>=0.8.0a0"`, and draws the run live in the cell.

To have one as Python code, to read, run or build on, export it:

```sh
cd examples/reflection
waldiez export reflection.waldiez -o exported/wactorz
waldiez export reflection.waldiez --engine ag2 -o exported/ag2
waldiez export reflection.waldiez --engine langgraph -o exported/langgraph
```

In a clone, `make export-examples` does it for every example (`EXAMPLES=reflection` for one,
`ENGINE=langgraph` for one engine).

Each folder is whole, a project of its own: its README says how to run it, use its agents and
change it. [As code](../docs/running.md#as-code-export) says more. Git ignores `exported/` here:
export to a folder outside the repository to keep your changes.

| Example | Shows |
| --- | --- |
| [Standup comedians](standup-comedians/) | a two-participant chat, ending on what is said |
| [Customer on-boarding](onboarding/) | conversations in sequence, a person answering |
| [Reflection: a blog post](reflection/) | a sub-conversation of reviewers on each draft |
| [Planning a report](planning/) | a person approving a plan, a model picking the speaker |
| [AutoDefense](autodefense/) | a sequence whose last step reads the first two |
| [Travel planning](travel-planning/) | a group taking turns in order |
| [Redundant: three approaches](redundant/) | sub-conversations chained, the best kept |
| [Chess with tools](chess-game/) | two players with a tool, a tool as a participant, routing on what it returns |
| [ReAct: searching the web](react-search/) | reasoning and searching in a loop, a reply with fields, a tool with a key |
| [Order desk](order-desk/) | agents handing over to one another, a person, sign-in before anything else |
| [Remote work request](remote-work/) | a form filled in over several turns, a policy no model can bend, a person approving an email |
| [Research ideas](research-ideas/) | a live search with no key, an idea checked by a second agent and sent back when it has been done |
| [Weather travel tips](weather-tips/) | a tool that speaks first, an advisor called only when the weather is dangerous, an input of several fields |
| [Ask Wikipedia](ask-wikipedia/) | one assistant with two tools, searching then reading, in a chat with a person |
| [Ask a specialist](specialists/) | a router passing each question to one of four, or asking what is meant |
| [A report by two teams](team-report/) | a hierarchy: teams as sub-conversations, each with its manager, and a section sent back once |
| [The gardener and the greenhouse](gardener/) | a wactorz agent taking turns in a flow: asked, told what to do, and asked again |
| [The morning paper](morning-paper/) | a flow on a schedule, which publishes what it made only once a checker has compared it with its source |
| [Purchase requests](purchases/) | a person approving a step, only when it is needed, for as long as it takes; requests taken from a topic |
| [Currency chart](currency-chart/) | a program a model writes, approved by a person and run in a container, its errors sent back |

## Add an example

1. Make a folder here, with the flow (`<name>/<name>.waldiez`; the flow's `id` is `<name>` too)
   and, if it has module tools, their `tools.py`. Give the flow's `input_schema` an example: the
   notebook and the tests start from it.
2. Write its `README.md`: what it shows, and how to run it.
3. List it in the table above, in `docs/examples.md`, and in `docs/nav.toml`.
4. `python -m scripts.notebooks` writes its notebook. Run it again after each change to the flow.
5. Take its pictures for the README (`canvas-light.webp`, `canvas-dark.webp`) with
   `docs/screenshots.py <name>`, as the top of that file says.
6. Say how to build it in the editor, step by step, in `<name>/walkthrough/steps.toml` (see
   [reflection's](reflection/walkthrough/steps.toml)): each step's title, why it is done, what to
   do by the labels the editor shows, and whether to show the page after it.
   `python -m scripts.walkthroughs` writes the README's "Build it in the editor" from it;
   `uv run --with pillow python -m e2e.walkthroughs <name>` does the steps in the editor, takes
   the pictures (in light; rewriting only those that show something new, so retaking them all
   after a change to the editor commits only what moved), and fails unless what it built is the
   example's flow. `make e2e` builds them too, without pictures.
7. `make py-test` says what is missing. `make try-examples EXAMPLES=<name>` runs it on a real
   model, which costs; a person in the flow needs their answers in `e2e/try_examples.py`.
