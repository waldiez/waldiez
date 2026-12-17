# Currency chart

A model writes a short Python program that draws a chart of exchange rates. A person reads the
program before it runs: they let it run, have it changed, or stop. It runs in a container of its
own, and when it fails its error goes back to the model, which writes it again.

![Currency chart, drawn in the editor](canvas-light.webp)

Shows: code a model wrote, run by a tool of the flow's own (waldiez runs none by itself); a
person approving each version of it; and a loop that repairs what went wrong, at most a few times
(`max_turns`).

[tools.py](tools.py) runs the program only when the person's answer is `run`, whatever the model
says. The container has no network and none of your files, and limits on its memory and time: it is
sent the program and the rates, and sends back a picture. That is a strong fence, not a
perfect one, so do read the program.

## Run it

It needs [docker](https://docs.docker.com/get-started/get-docker/) or
[podman](https://podman.io). The first run makes the container's image, which takes a minute or
two. From the repository's root:

```sh
waldiez run examples/currency-chart/currency-chart.waldiez
waldiez edit examples/currency-chart/currency-chart.waldiez
```

It asks for what to draw, the currency to compare with (`base`), the `currencies`, and how many
`days` back. The chart is saved in a `charts` folder, where you started it. The rates are the
European Central Bank's, from [Frankfurter](https://frankfurter.dev), which takes no key.

`--llm fake` cannot write the program. [currency-chart.ipynb](currency-chart.ipynb) runs it in a
notebook (`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[currency-chart.waldiez](currency-chart.waldiez) is the flow.
