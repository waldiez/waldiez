# Waldiez

Waldiez describes a multi-agent flow in one file, a `.waldiez` document, and runs it
on [wactorz](https://docs.waldiez.io/wactorz/) as an agent of its own: it takes its
input from a topic or a task, has its participants talk until the flow says it is
done, and publishes the result.

> This is the documentation of Waldiez 0.8, a rewrite in progress. Waldiez 0.7, which
> runs flows on AG2, is on the
> [0.7.x branch](https://github.com/waldiez/waldiez/tree/0.7.x).

## What is here

- **[Getting started](getting-started.md)**: check a flow, run it in your terminal, and
  run it on wactorz.
- **[Flows](flows.md)**: what a `.waldiez` file holds: participants, conversations,
  routing, context and templates, and the flow as an agent.
- **[Patterns](patterns.md)**: chats, group chats, reflection, handoffs, nested chats, a
  model picking the speaker, sequences; each with an example.
- **[Tools](tools.md)**: registered, module and MCP tools, and where each may run.
- **[Running](running.md)**: in the terminal, step by step, in a notebook, and on wactorz;
  the settings each reads.
- **[In a container](containers.md)**: one image with waldiez and wactorz, for docker and podman.
- **[The editor](editor.md)**: `waldiez edit`, the dashboard tab, and the static page.
- **[Examples](examples.md)**: flows to start from, each with a notebook.
- **[Python API](api/python/waldiez.html)**: the `waldiez` package, from the flow
  format to the wactorz agent.
- **[React API](api/react/index.html)**: `@waldiez/react`, the canvas that shows a
  flow and its runs.
- **[Flow schema](schema/flow/1.json)**: the JSON Schema a `.waldiez` file is checked
  against (schema 1).
