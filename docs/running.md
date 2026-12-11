# Running

A flow runs in your terminal, in a notebook, or on wactorz as an agent of its own. It is
the same flow and the same engine each time: what differs is who answers a person's
questions, and how long the flow stays.

## The model

A flow's `system` model is the one wactorz's settings name:

| Variable | Is |
| --- | --- |
| `LLM_PROVIDER` | `anthropic`, `openai`, `gemini`, `nim`, `ollama`, or `fake` (not on wactorz) |
| `LLM_MODEL` | the model, as the provider names it |
| `LLM_API_KEY` | its key (Ollama takes none) |

They are read from the environment, or a `.env` file, whose values the environment's own
win over. `--llm` and `--model` name them for one run. The `fake` provider answers every
turn itself, so a flow can be tried with no model and no key (in the terminal, the editor
and notebooks; wactorz has no such provider). A flow's other models read
their provider's own key (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`…).

## In the terminal

```sh
waldiez run examples/reflection/reflection.waldiez -i "Write a short post about bees."
waldiez run examples/onboarding/onboarding.waldiez --llm fake
```

- `-i` is the run's input: a JSON object, or text, which is given as `{"text": ...}`. It
  is checked against the flow's `agent.input_schema` before anything runs. Without it,
  what the flow needs is asked for.
- Each turn is printed as it is taken; a person in the flow is asked in the terminal,
  with their options listed.
- `--json` prints each event as a line of JSON instead, as a flow agent publishes them.
- `--env-file` names the `.env` to read (by default, one in the working folder).
- Module tools are imported from the flow's folder.

### Step by step

```sh
waldiez run examples/reflection/reflection.waldiez --llm fake --step
```

`--step` holds the run at every stop: a conversation's start, before each turn, a
transition taken, a conversation's end. At each, step to the next stop, go on to the end,
view where the run is (each open conversation, its context and history), or quit.

## In a notebook

```sh
pip install "waldiez[notebook]"
```

```python
import waldiez

running = waldiez.start("reflection.waldiez", "Write a short post about bees.")
```

`waldiez.start` draws the flow in the cell and runs it in the background: each turn shows
as it is taken, a person answers in the view, and Stop in the view ends the run. Then:

```python
outcome = await running   # how it ended; StoppedError if it was stopped
outcome.output
```

`running.stop()` stops it from code. `waldiez.run(...)` is the plain version: it prints
each turn in the cell, asks a person in the notebook's input box, and returns the outcome
when awaited. Both take `llm=` and `model=`, and `ask=`, a function answering a person's
questions in their place (for a notebook run by no one, as in CI).

Each [example](https://github.com/waldiez/waldiez/tree/main/examples/) comes with a
notebook that runs it.

## On wactorz

On wactorz, a flow is an agent: it starts a run for each message on the topics it
`subscribes` to, publishes each run's output, takes tasks, and is listed, followed and
answered on the dashboard. There are three ways to get it there.

### Try it: `--wactorz`

```sh
waldiez run examples/reflection/reflection.waldiez --wactorz --llm ollama --model qwen2.5:7b
```

exports the flow, starts a wactorz for the run with the flow's agent in it, runs it there,
and follows it in the terminal (`--step` steps it through wactorz). That wactorz is a
guest on your MQTT broker: it needs the broker's address (`MQTT_HOST`, `MQTT_PORT`, and
TLS settings if it uses TLS), writes none of its files, and keeps its topics under a
namespace of its own. The `fake` model is not wactorz's: try a flow with it here. A
flow whose `agent` participants ask actors needs those actors
running on that wactorz.

### Deploy it: export

```sh
waldiez export examples/reflection/reflection.waldiez -o reflection-agent
```

writes a folder wactorz starts as one of its agents: a Python module holding the flow,
the modules its module tools import, `requirements.txt`, `.env.example` (each variable the
flow needs) and a README with the command that starts it. The folder is build output:
change the `.waldiez` file and export it again. wactorz moves the agent to a node with
its module, so the flow goes too.

### Send it as data: the flow runner

A running wactorz with waldiez installed has a flow runner, `waldiez-flow-runner`: spawned
with `{"flow": {...}}` in its options, it runs that flow. A spawn may be written by a
model, so on this path a flow is data only: no module tools, no programs started, only
the actors, models and MCP servers the deployment allows, within its limits:

| Variable | Says |
| --- | --- |
| `WALDIEZ_ALLOWED_ACTORS` | the actors an `agent` participant may ask (comma separated; `*`: any but wactorz's own) |
| `WALDIEZ_ALLOWED_MODELS` | models other than the system's (`provider` or `provider:model`; `*`: any with a key) |
| `WALDIEZ_MAX_TURNS` | the most turns a conversation may take |
| `WALDIEZ_MAX_DEPTH` | how deep sub-conversations may nest |
| `WALDIEZ_MAX_RUN_TURNS` | the most turns a run may take |
| `WALDIEZ_MAX_CONCURRENCY` | the most runs a flow may have going at once |
| `WALDIEZ_MIN_SCHEDULE_S` | the fewest seconds between scheduled runs |

Each unset one keeps the strict default (no actors, no other models); one that cannot be
read stops the runner from being built, naming it. `waldiez validate --data` loads a flow
as the runner would:

```sh
waldiez validate examples/reflection/reflection.waldiez --data
```

### Settings for wactorz

| Variable | Is |
| --- | --- |
| `WACTORZ_EXTENSIONS` | names `waldiez` for its dashboard tab, and the packages whose registered tools flows may use |
| `WALDIEZ_MCP_SERVERS` | the file listing the MCP servers flows may name (see [Tools](tools.md)) |

## How a run ends

A run ends when its last conversation does: at a `terminate`, when no route is left, at
`max_turns` or `timeout_s` (those are successes), or when something fails: a turn the
model or a tool could not make, a reply that does not match its `response_schema`, a
`terminate` with `"outcome": "failure"`. Its outcome says which, and its output is the
flow's `agent.output`, rendered from the result.
