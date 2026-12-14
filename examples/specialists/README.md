# Ask a specialist

Four specialists (technology, finance, health, general) behind one router. It reads each
question, passes it to the right one, and asks what you mean when it could be for several:
"tell me about benefits" may be about a job, a diet or a state allowance.

![Ask a specialist, drawn in the editor](canvas-light.webp)

Shows: routing on a field of a model's reply (`response_schema` with an `enum`, `writes`,
`context_equals`), asking back when there is no good choice, and routing that remembers:
the router's prompt reads where the last question went (`{context.route.to}`), so "and if I
leave after a year?" goes back to finance.

The router never answers; it writes the question out in full, and the specialist's prompt is
given that (`{context.route.question}`), not "and that one?". To add a specialist, add a
participant, its name to the `enum` and the router's prompt, and a transition to it.

Two other ways to pick who speaks: the model names one with no reply of its own (`choose`,
in [Planning a report](../planning/README.md)), or each agent hands over to the next
(`handoffs`, in [Order desk](../order-desk/README.md)).

## Run it

From the repository's root:

```sh
waldiez run examples/specialists/specialists.waldiez \
  -i "Can you tell me about benefits? I want to make the right decision."
waldiez edit examples/specialists/specialists.waldiez
```

Say "bye" to end it; the result lists what was asked and who answered. Without `-i`, the run
asks for its input. It takes a real model: `--llm fake` cannot reply with fields, so the run
ends at the first turn. The answers are a model's, from memory: for money or health, check
them.
[specialists.ipynb](specialists.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[specialists.waldiez](specialists.waldiez) is the flow.
