# Waldiez

[![Tests](https://github.com/waldiez/waldiez/actions/workflows/test.yaml/badge.svg?branch=dev)](https://github.com/waldiez/waldiez/actions/workflows/test.yaml)
[![Coverage](https://coveralls.io/repos/github/waldiez/waldiez/badge.svg?branch=dev)](https://coveralls.io/github/waldiez/waldiez?branch=dev)

Design multi-agent flows on a canvas, and run them in your terminal, in a notebook, or as a
[wactorz](https://github.com/waldiez/wactorz) agent that stays up.

<!-- Markdown has no picture that follows the reader's theme. -->
<!-- markdownlint-disable MD033 -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/editor/done-dark.webp">
  <img src="docs/assets/editor/done-light.webp"
       alt="A chat run in the editor, its turns and output beside the canvas">
</picture>
<!-- markdownlint-enable MD033 -->

A flow is one `.waldiez` file, plain JSON: who takes part (models, people, tools, other
agents), what each is told, who speaks next, and when it is done.

> **0.8 is a pre-release, and a rewrite.** It does not open flows made with 0.7, which stays
> what `pip install waldiez` gives you. Coming from 0.7? Read what changed, in the
> [changelog](CHANGELOG.md), first.

## Install

Python 3.11 or newer:

```sh
pip install "waldiez[llm]>=0.8.0a0"
```

`llm` brings the clients for Anthropic, OpenAI and Gemini. Ollama needs none of them. The version
is what makes pip take a pre-release.

## Your first flow

Try it with no model and no key. This opens the editor in your browser, for the flows in this
folder:

```sh
waldiez edit --llm fake
```

1. Type `support desk` in "New flow's name" and press **New**. You get a chat between you and an
   assistant.
2. Press **Save**, then **Run**, then **Start**. The `fake` model makes up the assistant's turns.
   Say `bye` to end.

For real answers, put your model in a file named `.env` in the same folder, and leave `--llm fake`
out:

```sh
LLM_PROVIDER=anthropic
LLM_MODEL=claude-sonnet-5-5
LLM_API_KEY=your-key
```

The same file runs in the terminal:

```sh
waldiez run support-desk.waldiez
```

## What a flow can do

- Let a chat, a group, or a chain of conversations work on something, with
  [rules or a model](docs/patterns.md) choosing who speaks next.
- Stop for [a person](docs/flows.md): to answer, approve, or send the work back.
- Use [tools](docs/tools.md): your own Python functions, or an MCP server's.
- Run [step by step](docs/running.md#step-by-step), or live in a
  [notebook's cell](docs/running.md#in-a-notebook).
- [Stay up on wactorz](docs/running.md), taking its input from a topic, a schedule or another
  agent.
- Run on wactorz's own engine, on [AG2](docs/running.md#on-ag2) or on
  [LangGraph](docs/running.md#on-langgraph), and be [exported](docs/running.md#as-code-export)
  as code for any of them.

The [examples](examples/README.md) put most of these to work, each with a notebook and how to
build it in the editor, step by step; the pages linked above show the rest (MCP servers, stepping,
and the other engines).

## Read more

- [Getting started](docs/getting-started.md), the [editor](docs/editor.md), and running it
  [in a container](docs/containers.md)
- [What is in a flow file](docs/flows.md)
- [`@waldiez/react`](frontend/react/README.md): the canvas and the editor, for your own page
- [What Waldiez guards, and what it leaves to you](SECURITY.md): a flow you run can be code
- [Contributing](CONTRIBUTING.md)

Waldiez is under the [Apache 2.0 licence](LICENSE).
