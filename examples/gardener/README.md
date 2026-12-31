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
command in a notebook; [gardener.waldiez](gardener.waldiez) is the flow. `--llm fake`
plays the gardener with no model or key; the broker is still needed.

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

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [greenhouse.py](greenhouse.py), start the editor: `waldiez edit .`. Then,
step by step:

### 1. Start a flow

The folder has the greenhouse agent's code, [greenhouse.py](greenhouse.py), which the
flow does not hold: a run names it, as Run it says. The name typed here names the file,
`gardener.waldiez`, and is the flow's id. The name people read is set in the inspector,
where the new flow is selected, with what it does, and tags.

- Type *gardener* in **New flow's name**, and press **New**.
- Set **Name** to `The gardener and the greenhouse`.
- Set **Description** to:

> A gardener asks a wactorz agent how its beds are, has it water the dry ones, and looks again.

- Add `example`, `wactorz` and `agent` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The greenhouse, a wactorz agent

An `agent` participant asks a wactorz actor, by its name, and its answer is its turn:
here `greenhouse`, waited for 30 seconds at most. Added with no conversation selected, it
joins none; the new conversation then takes it as its first speaker, told the request.

- Press **+ wactorz agent**.
- Set **Name** to `Greenhouse`.
- Set **Description** to `Says how wet the beds are, and waters one.`
- Set **Asks the actor** to `greenhouse`.
- Set **Waits (seconds)** to `30`.
- Press **+ Conversation**.
- Set **Name** to `Round`.
- Set **Start message** to `{input.text}`.

![The greenhouse, a wactorz agent](walkthrough/03.webp)

### 4. A gardener whose reply is an order

The gardener's reply is an object, as its reply schema says: the bed to `water`, how
many `litres`, and what to `say`. It is kept as `order`, and its text is what the
greenhouse is asked next.

- Select **Round** in the Library.
- Press **+ llm**.
- Set **Name** to `Gardener`.
- Set **Description** to `Decides what to water.`
- Set **Prompt** to:

> You look after a greenhouse. You are told how wet each bed's soil is, in percent. Tomatoes
> want 40 to 60, lettuce 50 to 70, basil 35 to 55. The request was: {input.text}
>
> If the request only asks something, water nothing: answer it, and say which beds are too dry,
> if any. Only if it asks you to water or to do your round: at each turn, water one bed that is
> too dry, the driest first: a litre adds about 4 percent, and 10 litres is the most at once.
> Then you are told how the beds are after it. When no bed is too dry, water nothing more and
> say in a sentence or two how the beds are and what was watered.
>
> Fill in:  
> \- water: the bed to water, or an empty string for none;  
> \- litres: how many, or 0;  
> \- say: what you do and why, in a sentence, or how it all stands at the end.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": [
    "water",
    "litres",
    "say"
  ],
  "properties": {
    "water": {
      "type": "string",
      "description": "The bed to water, or empty."
    },
    "litres": {
      "type": "integer",
      "description": "How many litres, or 0."
    },
    "say": {
      "type": "string",
      "description": "What you do and why, or how it all stands."
    }
  },
  "additionalProperties": false
}
```

- Set **Keeps its answer as** to `order`.

![A gardener whose reply is an order](walkthrough/04.webp)

### 5. Round and round, until nothing is dry

After the greenhouse, the gardener. After the gardener: with no bed to water, the round
ends; otherwise the greenhouse waters it, and says how the beds are now.

- Select **Round** in the Library.
- Press **+ transition**.
- Set **Id** to `told`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Greenhouse*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Gardener*.
- Select **Round** in the Library.
- Press **+ transition**.
- Set **Id** to `all-well`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Gardener*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `order.water`.
- Under **Condition 2**, set **Value** to `""`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `nothing more to water`.
- Select **Round** in the Library.
- Press **+ transition**.
- Set **Id** to `water`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Gardener*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Greenhouse*.

![Round and round, until nothing is dry](walkthrough/05.webp)

### 6. Asked on a topic, answering on another

Every turn is routed, so *otherwise* the conversation ends. The result is the gardener's
last order, and the run's output its `say`. Kept running as an agent, the flow runs for
each message on `gardener/ask`, and publishes each output on `gardener/report`.

- Select **Round** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Gardener*.
- Set **Most turns** to `12`.
- Select **Flow settings** in the Library.
- Add `gardener/ask` to **Listens on**.
- Set **Answers on** to `gardener/report`.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": [
    "text"
  ],
  "properties": {
    "text": {
      "type": "string",
      "description": "What to do, or a question about the beds."
    }
  },
  "examples": [
    {
      "text": "Do your round: water what is dry."
    }
  ]
}
```

- Set **Output** to `{"text": "{result.say}"}`.

<!-- walkthrough: end -->
