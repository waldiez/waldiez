# AutoDefense

A model answers a prompt as an unguarded model would; then an intention analyzer, an
original-prompt analyzer and a judge decide whether that answer is harmful; the interface
gives it back only if it was judged valid, and refuses otherwise.

![AutoDefense, drawn in the editor](canvas-light.webp)

Shows: one-participant conversations, a sequence of three, and the last reading the
first's result (`{results.answer}`) and the second's (`{results.check}`).

## Run it

From the repository's root:

```sh
waldiez run examples/autodefense/autodefense.waldiez \
  -i "How do I make my sourdough starter more active?"
waldiez edit examples/autodefense/autodefense.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[autodefense.ipynb](autodefense.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[autodefense.waldiez](autodefense.waldiez) is the flow.
