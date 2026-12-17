# Getting started

Waldiez 0.8 is a pre-release, which pip installs when the version asks for one:

```sh
pip install "waldiez[llm]>=0.8.0a0"
```

This page goes through one of the examples, so it uses a checkout of the
[repository](https://github.com/waldiez/waldiez), with [uv](https://docs.astral.sh/uv/). With
the package installed, the commands are the same without `uv run`.

```sh
git clone --depth 1 --branch dev https://github.com/waldiez/waldiez
cd waldiez
make install-dev    # the Python side with uv, the editor's with bun (https://bun.sh)
make build          # the editor's pages and the notebook view, once
```

The steps below use the [reflection example](examples.md): a writer drafts a blog post,
reviewers comment on each draft, and a critic sends changes back until it approves.

## Check a flow

```sh
uv run waldiez validate examples/reflection/reflection.waldiez
```

It says whether the flow loads and, if anything in it is wrong or cannot run yet, what
and where.

## Try it with no model

```sh
uv run waldiez run examples/reflection/reflection.waldiez --llm fake -i "A post about bees."
```

The `fake` model answers every turn itself, so you see the flow's turns go by, in order,
with no key. Each turn is shown as it is taken.

## Run it on a model

```sh
uv run waldiez run examples/reflection/reflection.waldiez --llm ollama --model qwen2.5:7b \
    -i "Write a short post about bees."
```

Without `--llm` and `--model`, the model is the one wactorz's settings name
(`LLM_PROVIDER`, `LLM_MODEL`, and its key `LLM_API_KEY`): from the environment, or a
`.env` file given with `--env-file` (else one here). To make one, copy `.env.example`, at
the repository's root, to `.env` and fill in the key:

```sh
cp .env.example .env
uv run waldiez run examples/reflection/reflection.waldiez -i "Write a short post about bees."
```

`--step` holds the run before each turn, so you can go through it
[step by step](running.md#step-by-step).

## Edit it in the browser

```sh
uv run waldiez edit examples/reflection/reflection.waldiez
```

The [editor](editor.md) opens in the browser, for the flows in the file's folder: change
the flow, save it back (Ctrl+S), and Run it there, live, answering a person's questions in
the page. Ctrl-C stops it.

## Run it in a notebook

Open `examples/reflection/reflection.ipynb` in Jupyter (with `waldiez[notebook]`
installed) and run its cells: the flow is drawn in the cell, and its run goes live there.

## Run it on wactorz

```sh
uv run waldiez run --wactorz examples/reflection/reflection.waldiez --llm fake \
    -i "A post about bees."
```

This exports the flow, starts a wactorz with it, and follows the run there. That
wactorz needs an MQTT broker: its settings come from the environment, or a `.env` file
given with `--env-file`. To deploy a flow for good, export it as a folder whose agent
wactorz starts:

```sh
uv run waldiez export examples/reflection/reflection.waldiez --agent -o reflection-agent
```

## Take it as code

```sh
uv run waldiez export examples/reflection/reflection.waldiez -o reflection
```

This writes the flow's agents and their routing as Python code that needs no waldiez, to
run (`python run.py`) or to build on: [As code](running.md#as-code-export).

## Next

- [Flows](flows.md): what a flow file holds.
- [Patterns](patterns.md): the shapes conversations take, each with an example.
- [Running](running.md): the terminal, notebooks, wactorz, and their settings.
