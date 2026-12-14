# Travel planning

A planner drafts a trip; a local guide and a language expert each add to it; a summary
agent writes the final plan, day by day.

![Travel planning, drawn in the editor](canvas-light.webp)

Shows: a group taking turns in order (round robin), ending when a given participant has
spoken, a result from that participant.

## Run it

From the repository's root:

```sh
waldiez run examples/travel-planning/travel-planning.waldiez -i "Plan a three-day trip to Rome."
waldiez edit examples/travel-planning/travel-planning.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[travel-planning.ipynb](travel-planning.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[travel-planning.waldiez](travel-planning.waldiez) is the flow.
