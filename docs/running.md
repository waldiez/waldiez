# Running

A flow runs in your terminal, in a notebook, or on wactorz as an agent of its own. It is
the same flow and the same engine each time: what differs is who answers a person's
questions, and how long the flow stays. It may also run on [AG2](#on-ag2) or on
[LangGraph](#on-langgraph).

| | native | [AG2](#on-ag2) | [LangGraph](#on-langgraph) |
| --- | --- | --- | --- |
| Install | `waldiez` | `waldiez[ag2]` | `waldiez[langgraph]` |
| In the terminal, a notebook or the editor | yes | yes | yes |
| [Step by step](#step-by-step) | yes | no | yes |
| [On wactorz](#on-wactorz) | yes | yes | yes |
| On wactorz, recorded and resumed after a restart | yes | no | yes |
| [As code](#as-code-export), with no waldiez | wactorz's | AG2's | LangGraph's |
| `agent` participants | on wactorz | on wactorz, not as code | on wactorz, not as code |
| Traced in LangSmith | no | no | with `LANGSMITH_TRACING` |

The native engine is wactorz's own, and the one a flow that names none runs on. Each takes the
same route through a flow, and gives the same output.

## The model

A flow's `system` model is the one wactorz's settings name:

| Variable | Is |
| --- | --- |
| `LLM_PROVIDER` | `anthropic`, `openai`, `gemini`, `nim`, `ollama`, or `fake` |
| `LLM_MODEL` | the model, as the provider names it |
| `LLM_API_KEY` | its key (Ollama takes none) |

They are read from the environment, or a `.env` file, whose values the environment's own
win over. `--llm` and `--model` name them for one run. A flow's other models read their
provider's own key (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`…).

The `fake` provider answers every turn itself, for every model the flow names, so a flow can
be tried with no model and no key, here or on wactorz: nothing is called, whatever keys are
set. It answers a pick of who speaks next with each candidate in turn, and a reply that must
match a JSON Schema with the simplest object it takes. The costs it reports are made up, so
that a run's total can be seen to move. Its tools still run, so a flow whose tool reads the
network or a key does that.

## In the terminal

```sh
waldiez run examples/reflection/reflection.waldiez -i "Write a short post about bees."
waldiez run examples/onboarding/onboarding.waldiez --llm fake
```

- `-i` is the run's input: a JSON object, or text, which is given as `{"text": ...}`. It
  is checked against the flow's `agent.input_schema` before anything runs. Without it,
  what the flow needs is asked for.
- The model it may call is said first, before anything is asked or called (`model: ollama
  qwen2.5:7b`), and any other the flow's participants name.
- Each turn is printed as it is taken; a person in the flow is asked in the terminal,
  with their options listed.
- `--json` prints each event as a line of JSON instead, as a flow agent publishes them, and
  nothing else: questions, and what tools print, go to the error output.
- `--env-file` names the `.env` to read (by default, one in the working folder; no other
  is looked for). `waldiez edit` takes `WALDIEZ_MCP_SERVERS` only from a file named so, as it
  starts programs.
- Module tools are imported from the flow's folder.

### Step by step

```sh
waldiez run examples/reflection/reflection.waldiez --llm fake --step
```

`--step` holds the run at every stop: a conversation's start, before each turn, a
transition taken, a conversation's end. At each, step to the next stop, go on to the end,
view where the run is (each open conversation, its context and history), or quit. The
[editor's page](editor.md) and wactorz's dashboard step a run on the canvas.

### On AG2

```sh
pip install "waldiez[ag2,llm]>=0.8.0a0"
waldiez run examples/standup-comedians/standup-comedians.waldiez --engine ag2 --llm fake
```

`--engine ag2` runs the flow on [AG2](https://docs.ag2.ai)'s own workflow, its turns
routed by AG2's transition graph; a flow whose `engine` is `"ag2"` runs there without
it, and `--engine wactorz` runs such a flow on the native engine. It takes the same
route, ends the same way, and gives the same output as on the native engine, with the same
models. What a model is shown of the conversation is AG2's own view of it: each turn under
its speaker's name (`[critic]: …`), so a run costs a little more or less than natively.

`waldiez export --engine ag2` writes the flow out [as AG2 code](#as-code-export), and
`waldiez export --engine ag2 --agent` as an [agent for wactorz](#deploy-it-as-an-agent)
that runs the flow on AG2 (its `requirements.txt` asks for `waldiez[ag2]`).
`waldiez run --wactorz --engine ag2` runs it there once. A flow with `agent` participants
needs wactorz, as on the native engine.

A run on AG2 is not held step by step (`--step`), and on wactorz it is neither recorded
to replay nor resumed: one that was going when its agent stopped is told as stopped when
the agent starts again, and the questions it asked are closed. Take the native engine,
or LangGraph, for a flow whose person may answer days later.

### On LangGraph

```sh
pip install "waldiez[langgraph,llm]>=0.8.0a0"
waldiez run examples/standup-comedians/standup-comedians.waldiez --engine langgraph --llm fake
```

`--engine langgraph`, or `"engine": "langgraph"` in the flow, runs each conversation as a
[LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) `StateGraph`: a node
for each participant, which takes its turn and goes to the next speaker's. A
sub-conversation is a graph run inside the node that called it. Everything else is as on
the native engine: the route, what each model is shown, the output and the cost. So are
`--step`, and on wactorz the recorded runs and those resumed after a restart.

What it adds is LangGraph's own tools. With `LANGSMITH_TRACING=true` and a
`LANGSMITH_API_KEY`, each run is traced in LangSmith, node by node: that sends LangSmith
all that was said in it. LangChain's older `LANGCHAIN_TRACING_V2=true` turns the same on, even
beside `LANGSMITH_TRACING=false`: unset it, if another project left it set. With neither,
nothing is sent.

`waldiez export --engine langgraph --agent` writes an
[agent for wactorz](#deploy-it-as-an-agent) that runs the flow on LangGraph; without
`--agent` it writes [LangGraph code](#as-code-export), which needs no waldiez.

## As code: export

```sh
waldiez export examples/reflection/reflection.waldiez -o reflection
```

writes the flow out as Python code of its own, to run as it is or to build on. It needs no
waldiez. The code is for the flow's engine, or the one `--engine` names: on
[wactorz](https://pypi.org/project/wactorz/), with `--engine ag2`
[AG2](https://docs.ag2.ai)'s, or with `--engine langgraph`
[LangGraph](https://docs.langchain.com/oss/python/langgraph/overview)'s. The folder has:

| File | Holds |
| --- | --- |
| `agents.py` | the agents: their prompts, models and tools |
| `flow.py` | the conversations, and who speaks after each turn |
| `run.py` | a script that runs the flow once |
| `workflow/` | what the flow needs beyond its framework |
| `flow.waldiez` | the flow it was made from |

with the Python files of its module tools, `requirements.txt`, `.env.example` (each
variable the flow needs) and a README. To run it, `pip install -r requirements.txt`, put
the keys in `.env`, and:

```sh
python run.py "A short post about bees."
```

To work with it, import an agent into code of yours (`from agents import writer`, then
`await writer.ask("...")`), change its prompt, model or tools, or change who speaks next in
`flow.py`. With AG2 an agent is a plain `ag2.Agent`, and the turns are routed by AG2's
`TransitionGraph`. On wactorz and LangGraph who speaks next is a Python function:

```python
def next_in_write(turn: Turn) -> Next:
    """Who speaks after each turn in write."""
    if turn.by == "writer":
        return Call("reviews", message="{last.text}", writes="reviews", then="critic")
    if turn.by == "critic" and turn.says("APPROVED"):
        return End("approved")
    return "writer"
```

`run.py` stops before anything runs when the key of one of the models is not set. An MCP
server is connected to once in a run, as waldiez does; in a LangGraph graph of your own
(`FLOW.graph()`), which may stop and go on elsewhere, once for each call, so one started by
a command keeps nothing between them.

A tool's file is imported there by its own name, so one named as a module of Python's or of
a package the code needs (`calendar.py`, `openai.py`) is refused: rename it.

On wactorz the folder has `agent.py` too, the flow as an agent of wactorz; the README says how
to start it. Every such folder's is named `agent`, so one wactorz runs only one of them; an
`--agent` folder's is named for its agent, and any number run together. waldiez does not read
changed code back, and exporting again with `--force` writes over it. A file of an earlier
export that this one does not write (another engine's) is left, and named, for you to remove.

On LangGraph the agents are LangChain's (`create_agent`, so asked with
`await writer.ainvoke({"messages": [...]})`), and the flow is a compiled graph too, `GRAPH`
in `flow.py`: a node for a graph of your own, or what `langgraph dev` serves from the
folder's `langgraph.json`. In the graph a person is asked with LangGraph's `interrupt()`: the
run stops, kept by its checkpointer, and goes on when it is resumed with the answer, days
later or in another process. Nothing done before is done again. A `timeout_s` does not run
out while it is stopped; run with `run.py`, which waits for the answer, it does.

A flow whose `agent` participants ask wactorz agents runs through `agent.py` alone, and is
refused as AG2 or LangGraph code. An MCP server named by a deployment is refused in all: give the
tool the server's `url` or `command`, or export the flow with `--agent`.

## In a notebook

```sh
pip install "waldiez[notebook,llm]>=0.8.0a0"
```

```python
import waldiez

running = waldiez.start("reflection.waldiez", "Write a short post about bees.")
```

`waldiez.start` draws the flow in the cell and runs it in the background: each turn shows
as it is taken, a person answers in the view, and Stop in the view ends the run. Then:

```python
outcome = await running  # how it ended; StoppedError if it was stopped
outcome.output
```

`running.stop()` stops it from code, and so does running its cell again: the cell's earlier
run stops as the new one starts. (Where the notebook does not say which cell runs, the
earlier run goes on: stop it first.) A kernel older than ipykernel 7.4 hears nothing from a
view while a cell runs. If a cell awaits a run that asks a person there, it says so:
interrupt it (the run goes on), answer in the view, and run it again. `waldiez.run(...)` is
the plain version: it prints each turn in the cell, asks a person in the notebook's input
box, and returns the outcome when awaited. Both take `llm=` and `model=`, `engine=` (`"ag2"`
or `"langgraph"`, as `--engine`), and `ask=`, a function answering a person's questions in
their place (for a notebook run by no one, as in CI).

Both take `step=True` too, to go through a run [step by step](#step-by-step). With
`waldiez.start` the view shows where the run is paused, with Step, Go on and Pause beside
it; before ipykernel 7.4, await `running` once the run is over. With `waldiez.run` you type
what next in the input box, as in the terminal.

Each [example](examples.md) comes with a notebook that runs it.

### In JupyterLab

```sh
waldiez lab flows/
```

This is `jupyter lab` with the package `waldiez-jupyter` in it: a `.waldiez` file opens in a tab of
its own, to design it and run it in a kernel. What follows `waldiez lab` is given to Lab as it
is, and Lab's own settings hold. Without the package, the command says what to install. It has
to be the one for 0.8: `waldiez-jupyter` 0.7 brings waldiez 0.7 back.

## On wactorz

On wactorz, a flow is an agent: it starts a run for each message on the topics it
`subscribes` to, publishes each run's output, takes tasks, and is listed, followed and
answered on the dashboard. A run that was going when its agent stopped, or that waits on a
person, goes on when the agent starts again: turns already taken are not taken again, and the
person is not asked twice. The turn it was in the middle of is taken again from its beginning,
the tools it had called included: give a tool that orders or pays something to know a repeated
call by. This holds after a crash too, as each turn is on the disk before the next. A run is
told as stopped instead when its flow was changed (moving its boxes, or its description,
changes nothing), and when another flow asked for it, as that one goes on and asks again.

A message that is JSON is the run's input; one that is text is `{"text": ...}`, as with `-i`.
There are three ways to get a flow there.

### Try it: `--wactorz`

```sh
waldiez run examples/reflection/reflection.waldiez --wactorz --llm fake -i "A post about bees."
```

exports the flow, starts a wactorz for the run with the flow's agent in it, runs it there, and
follows it in the terminal (`--step` steps it through wactorz). That wactorz is a guest on your
MQTT broker: it needs the broker's address (`MQTT_HOST`, `MQTT_PORT`, and TLS settings if it
uses TLS), writes none of its files, and keeps its topics under a namespace of its own. It is
one run: the flow's schedule and its topics (`subscribes`, `publishes`) are left out, so the
agent deployed beside it is not disturbed. A flow whose `agent` participants ask actors needs
those actors running on that wactorz.

### Deploy it as an agent

```sh
waldiez export examples/reflection/reflection.waldiez --agent -o reflection-agent
```

writes a folder whose agent runs the flow with waldiez: its runs go on after a restart, and
the dashboard draws them, neither of which [code of its own](#as-code-export) does. It
holds the flow as `flow.waldiez`, `run.py`, a Python module holding the flow for wactorz,
the modules its module tools import, `requirements.txt`, `.env.example` (each variable the
flow needs) and a README. Unzipped somewhere else, `pip install -r requirements.txt`, the
keys in `.env`, and `python run.py "the input"` runs it once, as `waldiez run` does, with no
wactorz or broker (not a flow that asks wactorz agents). The README's other command starts
it as one of wactorz's agents. To change it, change `flow.waldiez` and export it again into
the same folder (`waldiez export flow.waldiez --agent -o . --force`). wactorz moves the
agent to a node with its module, so the flow goes too.

### Send it as data: the flow runner

A running wactorz with waldiez installed has a flow runner, `waldiez-flow-runner`: spawned
with `{"flow": {...}}` in its options, it runs that flow. A spawn may be written by a
model, so on this path a flow is data only: no module tools, no programs started, only
the actors, models and MCP servers the deployment allows, within its limits:

| Variable | Says | Unset |
| --- | --- | --- |
| `WALDIEZ_ALLOWED_ACTORS` | the actors an `agent` participant may ask (comma separated; `*`: any but wactorz's own) | none |
| `WALDIEZ_ALLOWED_MODELS` | models other than the system's (`provider` or `provider:model`, comma separated; `*`: any with a key) | none |
| `WALDIEZ_MAX_TURNS` | the most turns a conversation may take | 25 |
| `WALDIEZ_MAX_DEPTH` | how deep sub-conversations may nest | 3 |
| `WALDIEZ_MAX_RUN_TURNS` | the most turns a run may take; a turn that calls tools asks its model up to 10 times | 250 |
| `WALDIEZ_MAX_CONCURRENCY` | the most runs a flow may have going at once | 4 |
| `WALDIEZ_MAX_RUNS_PER_HOUR` | the most runs a flow may start in an hour, whatever starts them (`none`: any number) | 120 |
| `WALDIEZ_MIN_SCHEDULE_S` | the fewest seconds between scheduled runs (`none`: no floor) | 300 |

One that cannot be read stops the runner from being built, naming it. Each limit is for
one flow: how many flows are spawned is wactorz's to say.

The runner takes up after a restart only the runs it kept itself: it seals them with a key,
made in wactorz's state folder (`waldiez-state.key`). An agent moved to another machine keeps
its unfinished runs only if both have the same `WALDIEZ_STATE_KEY` (32 characters or more);
otherwise they are dropped, and the log says so.

`waldiez validate --data` loads a flow as the runner would:

```sh
waldiez validate examples/reflection/reflection.waldiez --data
```

### On a schedule

A flow whose `agent` has a `schedule` starts its own runs once it is deployed, either way:

```json
"schedule": { "type": "daily", "at": "09:00", "tz": "Europe/Athens" },
"schedule_input": { "text": "What changed since yesterday?" }
```

| `type` | Runs |
| --- | --- |
| `interval` | every `seconds` |
| `daily` | at `at` (`HH:MM`) |
| `weekly` | at `at` on each of `days` (`mon` to `sun`) |
| `once` | at the moment `at` (`2027-01-31T18:00`) |
| `cron` | when the expression `expr` says; export only |

All but `interval` may name a `tz`; without one, it is the machine's. Each run takes
`schedule_input` (`{}` without one) and its output goes to `publishes`. A scheduled run
that finds `concurrency` runs going waits its turn, and while one waits others are skipped.
A time missed while wactorz was down is not made up for, but a `once` missed by no more
than a few minutes still runs.

`waldiez run` ignores the schedule, here and with `--wactorz`: it is one run, now.

### Settings for wactorz

| Variable | Is |
| --- | --- |
| `WACTORZ_EXTENSIONS` | names `waldiez` for its dashboard tab, and the packages whose registered tools flows may use |
| `WALDIEZ_MCP_SERVERS` | the file listing the MCP servers flows may name (see [Tools](tools.md)) |

## How a run ends

A run ends when its last conversation does: at a `terminate`, when no route is left, at
`max_turns` or `timeout_s` (those are successes), or when something fails: a turn the
model or a tool could not make, a reply that still does not match its `response_schema`
once asked for again, a person who did not answer in time (a turn, or a pick of who speaks
next), the run's `max_run_turns`
reached, a `terminate` with `"outcome": "failure"`. Its outcome says which, and its output
is the flow's `agent.output`, rendered from the result.
