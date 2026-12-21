# End to end

What a person does with waldiez, done on the real thing: the installed `waldiez` command, a
browser, a broker, wactorz's own dashboard and JupyterLab. The unit tests say whether each part
is right; these say whether someone can use it.

## The journeys

```sh
make e2e-setup    # once: the extra, and a browser
make e2e
```

No model is called: they run on the `fake` one, with replies given in `stack.py`. They need
`mosquitto` installed, or docker. Nothing of yours is used: no `.env` is read, the ports are free
ones, and flows are copied to a throwaway folder.

| Journey | Where |
| --- | --- |
| `test_01_terminal` | a flow checked, run, answered, stepped, and run on a wactorz started for it |
| `test_02_editor` | `waldiez edit`: a first flow from nothing to a run, stepping by keyboard, a pattern |
| `test_03_dashboard` | the tab on wactorz's dashboard: a run started, stepped and stopped |
| `test_04_notebook` | JupyterLab: an example's notebook from top to bottom, then a run stepped |
| `test_05_static_page` | the static page: an example, a file, a change, a download |
| `test_06_walkthroughs` | each example built in `waldiez edit` from nothing, as its README's walkthrough says; held to its flow |

Each one fails on an error on the page's console too. Where it shows something new, the journey
calls `look`: it takes a picture in light and in dark (`out/`), and fails on what
[axe](https://github.com/dequelabs/axe-core) finds wrong in it: contrast, names, focus.

## The packages

`make package-check` builds what a release uploads, the wheel, the sdist and the npm package,
into `dist/`. It installs the wheel in an environment of its own, with the dependencies of the
day, and runs the command and the editor from it.

## The container image

`make image-check` builds the [image](../docs/containers.md) and does what its page says: runs a
flow of a folder, edits one, and starts wactorz with the tab. `CONTAINERS=podman` uses podman.

## The examples, on a real model

```sh
make try-examples                                  # all, on the model in .env
make try-examples EXAMPLES="planning purchases"
make try-examples LLM=ollama MODEL=qwen2.5:7b
make try-examples ENGINE=ag2                       # on AG2
```

This calls a paid model unless yours is local. `MOST_USD` (5 by default) is when it stops asking
the model to answer and judge; runs already going still finish.

Each example runs on the input its flow gives as an example. Where it asks a person, a model
answers from a brief, so a run goes to its end. A model then judges the run against what the
example's README promises.

`out/examples/report.html` is the report, and the command ends with its address. It has each
example's last run in full: what it should do, its input, every turn, what its person was asked
and answered, its output, its log, and what the judge doubts. Running some again leaves the others
in it. The judge can be wrong, so read what was said.

Some need the network, and `react-search` a `TAVILY_API_KEY`.
