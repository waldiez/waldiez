# The gardener and the greenhouse

A greenhouse is a wactorz agent: it knows how wet its beds are, and can water them. A
gardener, a model, asks it how they are, has the driest bed watered, looks again, and goes on
until none is dry. Ask only a question, and nothing is watered.

![The gardener and the greenhouse, drawn in the editor](canvas-light.webp)

Shows: a wactorz agent as a participant (`agent`), and a reply with fields
(`response_schema`) that is an order to it and decides what comes next.

The greenhouse is [greenhouse.py](greenhouse.py), one function with `@wactorz.agent`, and
knows nothing of flows. The gardener's turn reaches it as a task holding the turn's text,
and what it answers is its turn. It keeps its own rule: 10 litres at once at most, whatever
a model asks for. Its beds are made up, and it only counts the water: a real one would read
sensors and open a valve.

## Run it

It runs on wactorz, not in the terminal's own process: `--wactorz` starts one for the run,
which needs an MQTT broker (for one on this machine, `mosquitto -p 1883`). `WACTORZ_AGENTS`
names the greenhouse, for that wactorz to run it too. From the repository's root:

```sh
export PYTHONPATH=$PWD/examples/gardener WACTORZ_AGENTS=greenhouse:greenhouse
waldiez run --wactorz examples/gardener/gardener.waldiez -i "Do your round: water what is dry."
waldiez run --wactorz examples/gardener/gardener.waldiez -i "How is the basil doing?"
```

Each run starts a new wactorz, so the beds start over. With the same two settings,
`waldiez edit` runs it from the editor, and [gardener.ipynb](gardener.ipynb) runs the same
command in a notebook; [gardener.waldiez](gardener.waldiez) is the flow. `--llm fake` cannot
play the gardener, whose reply has fields.

## Keep it running

Export the flow, and start wactorz with both agents:

```sh
waldiez export examples/gardener/gardener.waldiez --agent -o gardener-agent
export PYTHONPATH=$PWD/gardener-agent:$PWD/examples/gardener
export WACTORZ_AGENTS=gardener:Agent,greenhouse:greenhouse
wactorz --minimal --llm anthropic
```

Now the beds are remembered, also after a restart. A sensor says how wet one is on
`greenhouse/moisture`, the gardener is asked on `gardener/ask`, and it answers on
`gardener/report`:

```sh
mosquitto_sub -t gardener/report &
mosquitto_pub -t greenhouse/moisture -m '{"bed": "lettuce", "moisture": 30}'
mosquitto_pub -t gardener/ask -m '{"text": "Do your round: water what is dry."}'
```
