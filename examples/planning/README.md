# Planning a report

A planner breaks a report into steps, and a person (the admin) approves the plan or asks
for changes. Then a model picks who speaks next, the researcher or the writer, until the
writer ends the report with DONE.

![Planning a report, drawn in the editor](canvas-light.webp)

Shows: a person approving a step, transitions by speaker and by what was said, with a
priority, and a model choosing the speaker (`choose`, `by: model`).

## Run it

From the repository's root:

```sh
waldiez run examples/planning/planning.waldiez \
  -i "Write a short report on how heat pumps work and where they save the most energy."
waldiez edit examples/planning/planning.waldiez
```

Without `-i`, the run asks for its input. You are the admin: the run asks you, in the
terminal, to approve the plan or have it changed, and then what should change. `--llm fake`
tries the plan and its approval with no model or key, but not the choice of speaker, which
needs a model.
[planning.ipynb](planning.ipynb) runs it in a notebook (`pip install "waldiez[notebook]>=0.8.0a0"`),
drawn live in the cell; [planning.waldiez](planning.waldiez) is the flow.
