# Redundant: three approaches, the best kept

A taskmaster states the task; three participants each solve it in a conversation of
their own, with their own approach (analytical, creative, thorough); an evaluator scores
the three and keeps the best.

![Redundant: three approaches, the best kept, drawn in the editor](canvas-light.webp)

Shows: sub-conversations chained with `return_to`, each writing its result into the
caller's context.

## Run it

From the repository's root:

```sh
waldiez run examples/redundant/redundant.waldiez \
  -i "Suggest a name and a one-line slogan for a neighbourhood tool-lending library."
waldiez edit examples/redundant/redundant.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[redundant.ipynb](redundant.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[redundant.waldiez](redundant.waldiez) is the flow.
