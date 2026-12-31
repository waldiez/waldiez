# Currency chart

A model writes a short Python program that draws a chart of exchange rates. A person reads the
program before it runs: they let it run, have it changed, or stop. It runs in a container of its
own, and when it fails its error goes back to the model, which writes it again.

![Currency chart, drawn in the editor](canvas-light.webp)

Shows: code a model wrote, run by a tool of the flow's own (waldiez runs none by itself); a
person approving each version of it; and a loop that repairs what went wrong, at most a few times
(`max_turns`).

[tools.py](tools.py) runs the program only when the person's answer is `run`, whatever the model
says. The container has no network and none of your files, and limits on its memory and time: it is
sent the program and the rates, and sends back a picture. That is a strong fence, not a
perfect one, so do read the program.

## Run it

It needs [docker](https://docs.docker.com/get-started/get-docker/) or
[podman](https://podman.io). The first run makes the container's image, which takes a minute or
two. From the repository's root:

```sh
waldiez run examples/currency-chart/currency-chart.waldiez
waldiez edit examples/currency-chart/currency-chart.waldiez
```

It asks for what to draw, the currency to compare with (`base`), the `currencies`, and how many
`days` back. The chart is saved in a `charts` folder, where you started it. The rates are the
European Central Bank's, from [Frankfurter](https://frankfurter.dev), which takes no key.

`--llm fake` cannot write the program. [currency-chart.ipynb](currency-chart.ipynb) runs it in a
notebook (`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[currency-chart.waldiez](currency-chart.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the tools' code, [tools.py](tools.py), beside the flow. The name typed
here names the file, `currency-chart.waldiez`, and is the flow's id. The name people read
is set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *currency-chart* in **New flow's name**, and press **New**.
- Set **Name** to `Currency chart`.
- Set **Description** to:

> A model writes a program that draws a chart, a person approves it, and it runs in a container
> of its own.

- Add `example`, `tools`, `human` and `code` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. What a run takes: four fields

A run is given what to draw, a base currency, the currencies to compare with it, and
how many days back, as the input schema says. Setting it first lets the editor offer
`{input.base}` and the others, and check them, in the steps that follow. The output is
the chart, a field of the result.

- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text", "base", "currencies", "days"],
  "properties": {
    "text": { "type": "string", "description": "What to draw." },
    "base": { "type": "string", "description": "The currency to compare with, by its code." },
    "currencies": {
      "type": "array",
      "items": { "type": "string" },
      "description": "The currencies to compare, by their codes."
    },
    "days": {
      "type": "integer",
      "minimum": 7,
      "maximum": 1000,
      "description": "How many days back."
    }
  },
  "examples": [{
    "text": "Each currency's change since the first day, in percent, with its highest day marked.",
    "base": "EUR",
    "currencies": ["USD", "GBP", "JPY"],
    "days": 90
  }]
}
```

- Set **Output** to `{"chart": "{result.chart}"}`.

### 4. Two tools: the rates, and a sandbox

A tool's id need not be its function's name: `rates` is `tools.py`'s `exchange_rates`,
which fetches the rates as a CSV; `draw` runs a program in a container of its own, with
no network, and gives back the picture. Code runs where the flow is exported or run with
`waldiez run`; the flow runner refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `rates`.
- Set **Function** to `tools:exchange_rates`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.
- Press **+ Python function**.
- Set **Id** to `draw`.
- Set **Function** to `tools:draw`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.

### 5. The rates first

The rates are a `function` participant: its turn calls `rates` with the run's input, and
keeps what it returns as `rates`. Added with no conversation selected, it joins none; the
new conversation then takes it as its first speaker. The context starts with every field
the routing and the others read.

- Press **+ function**.
- Set **Name** to `Rates`.
- Set **Description** to `Fetches the exchange rates.`
- Set **With** to:

```json
{"base": "{input.base}", "currencies": "{input.currencies}", "days": "{input.days}"}
```

- Set **Keeps its answer as** to `rates`.
- Press **+ Conversation**.
- Set **Name** to `Chart`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "answer": "",
  "draft": {
    "code": "",
    "say": ""
  },
  "drawn": {
    "problem": "",
    "chart": ""
  },
  "rates": {
    "problem": "",
    "csv": ""
  }
}
```

![The rates first](walkthrough/05.webp)

### 6. A coder whose reply is a program

The coder's reply is an object, as its reply schema says: the whole program, as `code`,
and what it shows, as `say`. It is kept as `draft`.

- Select **Chart** in the Library.
- Press **+ llm**.
- Set **Name** to `Coder`.
- Set **Description** to `Writes the program that draws the chart.`
- Set **Prompt** to:

> You write a short Python program that draws one chart. What is asked for:
>
> {input.text}
>
> The rates are in rates.csv, beside the program: a date column, then one column per currency,
> each what one {input.base} was worth that day. Read them from the file, not from what you were
> shown.
>
> The program may use the standard library, pandas and matplotlib, and has no network. It saves
> one picture, chart.png, with a title, labelled axes and a legend.
>
> When the program fails, or its reader asks for a change, write the whole program again with
> that put right, and nothing else changed.
>
> Fill in:  
> \- code: the whole program, with no Markdown around it;  
> \- say: what the chart shows, or what you changed, in a sentence.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": [
    "code",
    "say"
  ],
  "additionalProperties": false,
  "properties": {
    "code": {
      "type": "string",
      "description": "The whole program, in Python."
    },
    "say": {
      "type": "string",
      "description": "What the chart shows, or what changed, in a sentence."
    }
  }
}
```

- Set **Keeps its answer as** to `draft`.

![A coder whose reply is a program](walkthrough/06.webp)

### 7. A reader, who approves the program

Nothing runs that a person has not read: the reader is shown the program and picks run,
change or stop, kept as `answer`. What to change is asked as a turn of its own, of a
second participant; its id is set under Advanced.

- Select **Chart** in the Library.
- Press **+ human**.
- Set **Name** to `Reader`.
- Set **Description** to `Reads the program before it runs.`
- Set **Asks** to:

> {context.draft.say}
>
> {context.draft.code}
>
> Run it, have it changed, or stop?

- Add `run`, `change` and `stop` to **Options**.
- Set **Keeps its answer as** to `answer`.
- Select **Chart** in the Library.
- Press **+ human**.
- Set **Name** to `Reader's change`.
- Set **Description** to `Says what to change.`
- Set **Asks** to `What should change?`
- Open **Advanced**.
- Set **Id** to `changes`.

### 8. The sandbox

The sandbox calls `draw` with the program, the rates, and the reader's answer, which
the tool checks again before it runs anything. What it gives back is kept as `drawn`: the
chart, or the problem.

- Select **Chart** in the Library.
- Press **+ function**.
- Set **Name** to `Sandbox`.
- Set **Description** to `Runs the program in a container.`
- Set **Calls** to *draw*.
- Set **With** to:

```json
{"code": "{context.draft.code}", "csv": "{context.rates.csv}", "answer": "{context.answer}"}
```

- Set **Keeps its answer as** to `drawn`.

![The sandbox](walkthrough/08.webp)

### 9. Rates, a program, a reading

Transitions are tried in their order, and the first that holds wins. With rates, the
coder writes; without, the run fails. The reader reads each program: "run" runs it,
"change" asks what to change and goes back to the coder, anything else stops it.

- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `fetched`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Rates*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `rates.problem`.
- Under **Condition 2**, set **Value** to `""`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Coder*.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `no-rates`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Rates*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `there are no exchange rates to draw`.
- Under **Then**, set **Outcome** to *failure*.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `written`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Coder*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Reader*.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `run`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Reader*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `run`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Sandbox*.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `change`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Reader*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `change`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Reader's change*.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `stop`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Reader*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `its reader stopped it`.
- Under **Then**, set **Outcome** to *failure*.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `changed`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Reader's change*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Coder*.

![Rates, a program, a reading](walkthrough/09.webp)

### 10. Drawn, or back to the coder

A program that drew the chart ends the run; one that failed goes back to the coder, with
what went wrong as the turn it reads. Every turn is routed, so *otherwise* the
conversation ends. Twenty turns at most, and out of them the run has failed: there is no
chart. The result is what the sandbox gave back.

- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `drawn`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Sandbox*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `drawn.problem`.
- Under **Condition 2**, set **Value** to `""`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the chart is drawn`.
- Select **Chart** in the Library.
- Press **+ transition**.
- Set **Id** to `failed`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Sandbox*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Coder*.
- Select **Chart** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Sandbox*.
- Set **Most turns** to `20`.
- Set **Out of turns** to *failure*.

<!-- walkthrough: end -->
