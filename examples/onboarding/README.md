# Customer on-boarding

A new customer is on-boarded in three conversations, one after the other: the first asks
their name and location, the second their interests, and the third entertains them with
something on those topics, until they say bye. The customer is a person, who answers each
question.

![Customer on-boarding, drawn in the editor](canvas-light.webp)

Shows: `agent.then` (conversations run in order), `{previous.result}` and
`{results.<conversation>}`, a person in the flow, results from a participant and from a
summary.

## Run it

From the repository's root:

```sh
waldiez run examples/onboarding/onboarding.waldiez -i "A new customer has signed up."
waldiez edit examples/onboarding/onboarding.waldiez
```

Without `-i`, the run asks for its input. You are the customer: the run asks you each
question in the terminal. `--llm fake` tries it with no model or key.
[onboarding.ipynb](onboarding.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[onboarding.waldiez](onboarding.waldiez) is the flow.
