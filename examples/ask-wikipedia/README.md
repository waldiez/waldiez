# Ask Wikipedia

An assistant that looks things up on [Wikipedia](https://www.wikipedia.org) before it
answers, says which pages it used, and takes follow-up questions until you say "bye".

![Ask Wikipedia, drawn in the editor](canvas-light.webp)

Shows: the smallest flow with tools, to start yours from. Two tools of its own
([tools.py](tools.py)) are offered to one participant (`tools`), who calls them as often as
it needs within a turn: one finds pages, the other reads one. They refuse what they cannot
do with a message the model can act on, such as the sections a page does have.

A model sees what was said before, not what it looked up. Asked "are you sure?", it may
take back a good answer because it sees no search behind it; the prompt says why, so it
looks again instead.

It searches any language's Wikipedia, so ask in yours. Tables are not in the text it reads:
a population given only in one is not found.

## Run it

It needs a network connection, and no key but the model's. From the repository's root:

```sh
waldiez run examples/ask-wikipedia/ask-wikipedia.waldiez -i "Why is the sky blue?"
waldiez edit examples/ask-wikipedia/ask-wikipedia.waldiez
```

Wikipedia asks programs to say who runs them, and may turn one away that does not: for more
than a try, put your name and contact in `HEADERS`, in `tools.py`.

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key; it
looks nothing up.
[ask-wikipedia.ipynb](ask-wikipedia.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[ask-wikipedia.waldiez](ask-wikipedia.waldiez) is the flow.
