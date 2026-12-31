# Weather travel tips

Say where you are going, for how many days from today, and what for. The forecast is
fetched before anyone speaks; a safety advisor speaks only when a day calls for care; and a
guide plans the days around the weather.

![Weather travel tips, drawn in the editor](canvas-light.webp)

Shows: an input of several fields (`input_schema`, `{input.place}`), a tool that takes the
first turn, its answer kept in the context (`writes`), and a step taken only when it is
needed (`context_equals` on `forecast.careful`).

Nothing is left to a model that the tool can decide: the forecast is always fetched, and
what counts as dangerous (heat, cold, wind, storms) is written in [tools.py](tools.py), where
you can change it. An unknown place, or a service that is out, is a `problem` in the
forecast, which the guide tells you instead of a plan.

The weather is [Open-Meteo](https://open-meteo.com)'s: no key, and free for non-commercial
use.

## Run it

It needs a network connection, and no key but the model's. From the repository's root:

```sh
waldiez run examples/weather-tips/weather-tips.waldiez \
  -i '{"place": "Athens, Greece", "days": 3, "plans": "the Acropolis and a day at the sea"}'
waldiez edit examples/weather-tips/weather-tips.waldiez
```

Without `-i`, the run asks for each field. `--llm fake` tries it with no model or key, on
the real forecast.
[weather-tips.ipynb](weather-tips.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[weather-tips.waldiez](weather-tips.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the forecast tool's code, [tools.py](tools.py), beside the flow. The name
typed here names the file, `weather-tips.waldiez`, and is the flow's id. The name people
read is set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *weather-tips* in **New flow's name**, and press **New**.
- Set **Name** to `Weather travel tips`.
- Set **Description** to:

> A place's forecast, fetched before anyone speaks; a safety advisor only when the weather calls
> for one; and a guide who plans the days around it.

- Add `example` and `tools` to **Tags**.

### 2. What a run takes: three fields

A run is given where, for how many days, and what for, as the input schema says; each field
is read as `{input.place}`, `{input.days}` and `{input.plans}`. Setting it first lets the
editor offer those names, and check them, in the steps that follow.

- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["place", "days", "plans"],
  "properties": {
    "place": {
      "type": "string",
      "description": "Where to: a town, with its country after a comma when there are several."
    },
    "days": {
      "type": "integer",
      "minimum": 1,
      "maximum": 7,
      "description": "How many days, from today."
    },
    "plans": { "type": "string", "description": "What the trip is for." }
  },
  "examples": [
    { "place": "Athens, Greece", "days": 3, "plans": "the Acropolis and a day at the sea" }
  ]
}
```

- Set **Output** to `{"text": "{result}"}`.

### 3. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 4. The forecast, a tool that speaks first

The tool is `tools.py`'s `get_forecast`, as `module:function`. The weather is a `function`
participant: its turn calls the tool, with the run's place and days as arguments, and what
the tool returns is kept as `forecast` in the context. Added with no conversation selected,
it joins none yet.

- Press **+ Python function**.
- Set **Id** to `get_forecast`.
- Set **Function** to `tools:get_forecast`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.
- Press **+ function**.
- Set **Name** to `Weather`.
- Set **Description** to `Fetches the forecast.`
- Set **With** to `{"place": "{input.place}", "days": "{input.days}"}`.
- Set **Keeps its answer as** to `forecast`.

![The forecast, a tool that speaks first](walkthrough/04.webp)

### 5. The conversation, started by the weather

A new conversation takes a participant that is in none as its first speaker: the weather.
Its context starts with an empty forecast, which says what the forecast's fields are, for
the prompts and transitions to read.

- Press **+ Conversation**.
- Set **Name** to `Tips`.
- Set **Start message** to `{input.plans}`.
- Set **Starting context** to:

```json
{
  "forecast": { "place": "", "careful": false, "days": [] }
}
```

### 6. The safety advisor and the guide

Two models, each told where the trip is and what for, and given the forecast as the turn
before theirs.

- Select **Tips** in the Library.
- Press **+ llm**.
- Set **Name** to `Safety`.
- Set **Description** to `Says what to be careful of.`
- Set **Prompt** to:

> You advise travellers on dangerous weather. Someone goes to {context.forecast.place}, for:
> {input.plans}. From the forecast given, take the days that have warnings, and for each say in
> one or two sentences what the danger is for these plans, and what to do: avoid it, move it to
> other hours, or prepare. Use only the forecast's numbers.

- Select **Tips** in the Library.
- Press **+ llm**.
- Set **Name** to `Guide`.
- Set **Description** to `Plans the days around the weather.`
- Set **Prompt** to:

> You are a travel guide. Someone goes to {context.forecast.place}, for: {input.plans}. From the
> forecast given, write them a short plan: one line for each day, with its weather and what
> suits it best, then what to pack, in one line. Temperatures are in Celsius. When a safety
> advisor has spoken, follow the advice, and put what matters most of it first.
>
> When the forecast says there is a problem, say only what it is and what to try instead: give
> no weather.

![The safety advisor and the guide](walkthrough/06.webp)

### 7. The advisor only when it is needed

After the weather's turn, the forecast decides: when it says to be careful, the safety
advisor speaks, then the guide; otherwise straight to the guide. After the guide, the
conversation ends. Transitions are tried in their order, so `careful` comes before `calm`.

- Select **Tips** in the Library.
- Press **+ transition**.
- Set **Id** to `careful`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Weather*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `forecast.careful`.
- Under **Condition 2**, set **Value** to `true`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Safety*.
- Select **Tips** in the Library.
- Press **+ transition**.
- Set **Id** to `calm`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Weather*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Guide*.
- Select **Tips** in the Library.
- Press **+ transition**.
- Set **Id** to `advised`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Safety*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Guide*.
- Select **Tips** in the Library.
- Press **+ transition**.
- Set **Id** to `planned`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Guide*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the plan is ready`.

![The advisor only when it is needed](walkthrough/07.webp)

### 8. Four turns at most, the guide's plan the answer

Every turn is routed by a transition, so *otherwise* the conversation ends. The result is
the guide's plan.

- Select **Tips** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Guide*.
- Set **Most turns** to `4`.

<!-- walkthrough: end -->
