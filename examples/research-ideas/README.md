# Research ideas

Give a topic. A researcher finds the newest papers on it on [arXiv](https://arxiv.org), an
inventor proposes an idea from what they leave open, and a reviewer searches for whether it
has been done. An idea that has goes back to the inventor, twice at most.

![Research ideas, drawn in the editor](canvas-light.webp)

Shows: one tool offered to two participants, who call it as they see fit and for different
ends (newest, then closest), a live search that takes no key, and a loop on what a reviewer
says (`text_contains`), bounded by `max_turns`.

A participant sees what the others said, not the searches they made. So the researcher
reports each paper with its link, and the inventor may name only those.

The search ([tools.py](tools.py)) asks [DataCite](https://datacite.org), where arXiv
registers its papers: arXiv's own search turns many requests away when it is busy. It looks
in titles and abstracts, so "new" means that no abstract it found already does it. Look
further before you rely on it.

## Run it

It needs a network connection, and no key but the model's. The search is a public service,
and may be out for some minutes: the agents then say so, and name no papers. From the
repository's root:

```sh
waldiez run examples/research-ideas/research-ideas.waldiez -i "Swarm robots in farming"
waldiez edit examples/research-ideas/research-ideas.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key; it
searches for nothing.
[research-ideas.ipynb](research-ideas.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[research-ideas.waldiez](research-ideas.waldiez) is the flow.
