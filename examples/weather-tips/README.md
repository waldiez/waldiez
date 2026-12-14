# Weather travel tips

Say where you are going, for how many days from today, and what for. The forecast is
fetched before anyone speaks; a safety advisor speaks only when a day calls for care; and a
guide plans the days around the weather.

![Weather travel tips, drawn in the editor](canvas-light.webp)

Shows: an input of several fields (`input_schema`, `{input.place}`), a tool that takes the
first turn, its answer kept in the context (`writes`), and a step taken only when it is
needed (`context_equals` on `forecast.careful`).

Nothing is left to a model that the tool can decide: the forecast is always fetched, and
what counts as dangerous (heat, cold, wind, storms) is written in [tools.py](tools.py), where
you can change it. An unknown place, or a service that is out, is a `problem` in the
forecast, which the guide tells you instead of a plan.

The weather is [Open-Meteo](https://open-meteo.com)'s: no key, and free for non-commercial
use.

## Run it

It needs a network connection, and no key but the model's. From the repository's root:

```sh
waldiez run examples/weather-tips/weather-tips.waldiez \
  -i '{"place": "Athens, Greece", "days": 3, "plans": "the Acropolis and a day at the sea"}'
waldiez edit examples/weather-tips/weather-tips.waldiez
```

Without `-i`, the run asks for each field. `--llm fake` tries it with no model or key, on
the real forecast.
[weather-tips.ipynb](weather-tips.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[weather-tips.waldiez](weather-tips.waldiez) is the flow.
