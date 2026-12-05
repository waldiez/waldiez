# Getting started

Waldiez 0.8 is not released yet: it runs from a checkout of the
[repository](https://github.com/waldiez/waldiez), with [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/waldiez/waldiez
cd waldiez
uv sync --extra dev
```

The examples below use `tests/flows/review.waldiez`, where a writer improves a draft
and a critic reviews it until the critic approves.

## Check a flow

```sh
uv run waldiez validate tests/flows/review.waldiez
```

It says whether the flow loads and, if anything in it cannot run yet, what.

## Run it here

```sh
uv run waldiez run tests/flows/review.waldiez --llm ollama --model qwen2.5:7b \
    -i "Waldiez runs flows on wactorz."
```

Each turn is shown as it is taken. Without `--llm` and `--model`, the model is the
one wactorz's settings name (`LLM_PROVIDER`, `LLM_MODEL`). `--step` holds the run at
each turn, and `--json` prints its events as lines of JSON.

## Run it on wactorz

```sh
uv run waldiez run --wactorz tests/flows/review.waldiez --llm ollama --model qwen2.5:7b \
    -i "Waldiez runs flows on wactorz."
```

This exports the flow, starts a wactorz with it, and follows the run there. That
wactorz needs a broker: its settings come from the environment, or a `.env` file
given with `--env-file`.

To deploy a flow for good, export it as an agent folder that wactorz starts:

```sh
uv run waldiez export tests/flows/review.waldiez -o draft-review
```
