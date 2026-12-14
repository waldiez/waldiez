# Standup comedians

Two comedians, Joe and Cathy, trade jokes, each building on the last. The show ends when
one says "I gotta go", or after six jokes.

![Standup comedians, drawn in the editor](canvas-light.webp)

Shows: a two-participant chat, round robin, a transition that ends the conversation on
what was said, a turn limit.

## Run it

From the repository's root:

```sh
waldiez run examples/standup-comedians/standup-comedians.waldiez \
  -i "Cathy, tell me a joke about programmers."
waldiez edit examples/standup-comedians/standup-comedians.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[standup-comedians.ipynb](standup-comedians.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[standup-comedians.waldiez](standup-comedians.waldiez) is the flow.
