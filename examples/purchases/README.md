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

`--llm fake` cannot play the clerk, whose reply has fields.
[purchases.ipynb](purchases.ipynb) runs it in a notebook (`pip install "waldiez[notebook]>=0.8.0a0"`),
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
