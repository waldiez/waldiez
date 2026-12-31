# Purchase requests

Someone needs something for the office. A clerk, a model, makes an order of it from a
catalogue, and a till prices it. Up to 100 euros it is placed at once; above that it waits for
the manager, who approves it, declines it, or has it changed.

![Purchase requests, drawn in the editor](canvas-light.webp)

Shows: a person approving a step (`human`, with `options` and a `timeout_s`), asked only when
it is needed; and a flow that takes its requests from a topic (`subscribes`), several at once
(`concurrency`), so one that waits does not hold up the others.

No model decides what needs approval, or can get round it. [tools.py](tools.py) has the prices
and the limit, and places a costly order only when the manager's answer is `approve`, whatever
the request or the clerk says. What is placed is the order the manager saw. The catalogue is
made up, and nothing is bought.

A question has buttons or a box to type in, not both: `change` is a third button,
and what to change is a second question, with no `options`.

## Run it

From the repository's root, where you are asked in the terminal:

```sh
waldiez run examples/purchases/purchases.waldiez \
  -i '{"who": "Jane Doe", "text": "We are out of printer paper, and I need a bigger monitor."}'
waldiez edit examples/purchases/purchases.waldiez
```

`--llm fake` tries it with no model or key: made-up replies, but the whole way round.
[purchases.ipynb](purchases.ipynb) runs it in a notebook (`pip install "waldiez[notebook,llm]>=0.8.0a0"`),
drawn live in the cell; [purchases.waldiez](purchases.waldiez) is the flow.

## Let it wait

Export it, and keep a wactorz running with it, which needs an MQTT broker:

```sh
waldiez export examples/purchases/purchases.waldiez --agent -o purchases
PYTHONPATH=$PWD/purchases WACTORZ_AGENTS=purchases:Agent WACTORZ_EXTENSIONS=waldiez \
  wactorz --minimal --llm anthropic
```

Requests come on `purchases/new`, and how each ended on `purchases/done`:

```sh
mosquitto_sub -t purchases/done &
mosquitto_pub -t purchases/new -m '{"who": "Jane Doe", "text": "A box of pens."}'
mosquitto_pub -t purchases/new -m '{"who": "John Doe", "text": "A 32 inch monitor."}'
```

The pens are ordered. The monitor waits on wactorz's dashboard (<http://localhost:8888>) for
the manager, also when wactorz is restarted. With no answer in a day, nothing is ordered, and
`purchases/done` gets an `{"error": …}`.

`who` is what the request says: anyone who may publish on that topic can give any name, and
anyone who may open the dashboard can approve.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the tools' code, [tools.py](tools.py), beside the flow. The name typed
here names the file, `purchases.waldiez`, and is the flow's id. The name people read is
set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *purchases* in **New flow's name**, and press **New**.
- Set **Name** to `Purchase requests`.
- Set **Description** to:

> A request becomes an order: placed at once when it is small, and only with a person's approval
> when it is not.

- Add `example`, `human` and `approval` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. Three tools: the catalogue, a quote, an order

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `catalogue`, which lists what can be ordered; `quote`,
which prices an order and says whether it is costly; and `settle`, which places it, or
not, as the manager answered. Code runs where the flow is exported or run with `waldiez
run`; the flow runner refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `catalogue`.
- Set **Function** to `tools:catalogue`.
- Press **+ Python function**.
- Set **Id** to `quote`.
- Set **Function** to `tools:quote`.
- Press **+ Python function**.
- Set **Id** to `settle`.
- Set **Function** to `tools:settle`.

### 4. The catalogue first

A `function` participant takes its turn by calling a tool: the catalogue, with no
arguments, `{}`. Added with no conversation selected, it joins none; the new conversation
then takes it as its first speaker. The context starts with every field the routing
reads.

- Press **+ function**.
- Set **Name** to `Catalogue`.
- Set **Description** to `Says what can be ordered.`
- Set **With** to `{}`.
- Press **+ Conversation**.
- Set **Name** to `Purchase`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "answer": "",
  "asked_again": false,
  "request": {
    "items": [],
    "say": ""
  },
  "quote": {
    "problem": "",
    "lines": "",
    "total": 0,
    "costly": false
  }
}
```

### 5. A clerk who makes the order

The clerk reads the catalogue and the request, and replies with the order, as its reply
schema says: the items, each with its id and quantity, and what to tell the manager. It
is kept as `request`.

- Select **Purchase** in the Library.
- Press **+ llm**.
- Set **Name** to `Clerk`.
- Set **Description** to `Turns a request into an order.`
- Set **Prompt** to:

> You turn a request for office supplies into an order from the catalogue. {input.who} asks:
>
> {input.text}
>
> Order only what is asked for, and one of each unless the request says how many. When more than
> one item would do, take the cheapest that does. Leave out what the catalogue does not have. If
> the till finds a problem, or the manager asks for a change, make the order again with that put
> right.
>
> Fill in:  
> \- items: each with its id in the catalogue and the quantity; none, if nothing in the catalogue
> will do;  
> \- say: for the manager, in a sentence or two, what each item is for, and what was asked for
> and is left out, if anything is. Do not give prices, or a reason that was not given.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": [
    "items",
    "say"
  ],
  "additionalProperties": false,
  "properties": {
    "items": {
      "type": "array",
      "description": "What to order.",
      "items": {
        "type": "object",
        "required": [
          "item",
          "quantity"
        ],
        "additionalProperties": false,
        "properties": {
          "item": {
            "type": "string",
            "description": "Its id in the catalogue."
          },
          "quantity": {
            "type": "integer",
            "description": "How many."
          }
        }
      }
    },
    "say": {
      "type": "string",
      "description": "What each is for, and what is left out."
    }
  }
}
```

- Set **Keeps its answer as** to `request`.

![A clerk who makes the order](walkthrough/05.webp)

### 6. The till prices it

The till calls `quote` with the clerk's items, and keeps the quote: its lines, total,
any problem, and whether it is costly, over 100 euros.

- Select **Purchase** in the Library.
- Press **+ function**.
- Set **Name** to `Till`.
- Set **Description** to `Prices the order.`
- Set **Calls** to *quote*.
- Set **With** to `{"items": "{context.request.items}"}`.
- Set **Keeps its answer as** to `quote`.

### 7. The manager, who may take a day

A person, asked to pick one of three options, and waited for a day at most (86400
seconds). The answer is kept as `answer`, for the order. What to change is asked as a turn
of its own, of a second participant; its id is set under Advanced.

- Select **Purchase** in the Library.
- Press **+ human**.
- Set **Name** to `Manager`.
- Set **Description** to `Approves what costs more than 100 euros.`
- Set **Asks** to:

> {input.who} asks: {input.text}
>
> {context.request.say}
>
> {context.quote.lines}  
> Total: {context.quote.total} euros
>
> Approve it, decline it, or have it changed?

- Add `approve`, `decline` and `change` to **Options**.
- Set **Waits (seconds)** to `86400`.
- Set **Keeps its answer as** to `answer`.
- Select **Purchase** in the Library.
- Press **+ human**.
- Set **Name** to `Manager's change`.
- Set **Description** to `Says what to change.`
- Set **Asks** to `What should change in the order?`
- Set **Waits (seconds)** to `86400`.
- Open **Advanced**.
- Set **Id** to `changes`.

![The manager, who may take a day](walkthrough/07.webp)

### 8. Orders, which settles it

The last calls `settle` with the items, the manager's answer, and the note.

- Select **Purchase** in the Library.
- Press **+ function**.
- Set **Name** to `Orders`.
- Set **Description** to `Places the order, if it may.`
- Set **Calls** to *settle*.
- Set **With** to:

```json
{"items": "{context.request.items}", "answer": "{context.answer}", "note": "{context.request.say}"}
```

### 9. From the catalogue to the till

Transitions are tried in their order, and the first that holds wins. The catalogue goes
to the clerk, the clerk to the till. After the till: a costly order goes to the manager;
one with no problem is placed; a problem goes back to the clerk once, noted in the context
by **Sets**, and the second time the run ends as a failure.

- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `listed`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Catalogue*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Clerk*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `order`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Clerk*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Till*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `costly`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Till*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `quote.costly`.
- Under **Condition 2**, set **Value** to `true`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Manager*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `priced`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Till*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `quote.problem`.
- Under **Condition 2**, set **Value** to `""`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Orders*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `problem`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Till*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `asked_again`.
- Under **Condition 2**, set **Value** to `false`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Clerk*.
- Set **Sets** to:

```json
{
  "asked_again": true
}
```

- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `no-order`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Till*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the clerk made no order that can be priced`.
- Under **Then**, set **Outcome** to *failure*.

![From the catalogue to the till](walkthrough/09.webp)

### 10. The manager's answer

Approved or declined, the order is settled, placed or not; anything else is a change,
asked for, then back to the clerk. Once settled, the request ends.

- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `approve`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Manager*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `approve`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Orders*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `decline`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Manager*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `decline`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Orders*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `change`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Manager*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Manager's change*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `changed`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Manager's change*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Clerk*.
- Select **Purchase** in the Library.
- Press **+ transition**.
- Set **Id** to `settled`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Orders*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the request is settled`.

### 11. Requests from a topic, ten at once

Every turn is routed, so *otherwise* the conversation ends; the result is what `settle`
returned. Out of turns, the run has failed: nothing was settled. A run starts for each
message on `purchases/new`, its input the message; ten run at once, as many people ask, and
the manager may take a day. Each run's output is published on `purchases/done`.

- Select **Purchase** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Orders*.
- Set **Most turns** to `30`.
- Set **Out of turns** to *failure*.
- Select **Flow settings** in the Library.
- Set **Runs at once** to `10`.
- Add `purchases/new` to **Listens on**.
- Set **Answers on** to `purchases/done`.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": [
    "who",
    "text"
  ],
  "properties": {
    "who": {
      "type": "string",
      "description": "Who asks."
    },
    "text": {
      "type": "string",
      "description": "What they need."
    }
  },
  "examples": [
    {
      "who": "Jane Doe",
      "text": "We are out of printer paper, and I need a bigger monitor."
    }
  ]
}
```

- Set **Output** to:

```json
{
  "who": "{input.who}",
  "status": "{result.status}",
  "order": "{result.order}",
  "items": "{result.lines}",
  "total": "{result.total}",
  "note": "{result.note}"
}
```

![Requests from a topic, ten at once](walkthrough/11.webp)

<!-- walkthrough: end -->
