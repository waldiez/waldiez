# ReAct: searching the web

A reasoner answers a question the ReAct way (reason, act, observe): it thinks, names
something to search for, reads what the search found, and goes round again until it can
answer.

![ReAct: searching the web, drawn in the editor](canvas-light.webp)

Shows: a reply with fields (`response_schema`) kept in the context (`writes`) and routed on
(`context_equals`), a tool as a participant, given one of those fields (`args`), a field of
the result as the output (`{result.answer}`), and a tool that reads a key (`needs`, in
[tools.py](tools.py)).

## Run it

The search is [Tavily](https://tavily.com)'s and needs a key, in the environment or in a
`.env` file (from `.env.example`, at the root). From the repository's root:

```sh
export TAVILY_API_KEY=...
waldiez run examples/react-search/react-search.waldiez \
  -i "Which country hosted the 2024 Summer Olympics, and what is its highest mountain?"
waldiez edit examples/react-search/react-search.waldiez
```

Without `-i`, the run asks for its input. It takes a real model: `--llm fake` cannot reply
with fields, so the run ends at the first turn.
[react-search.ipynb](react-search.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[react-search.waldiez](react-search.waldiez) is the flow.
