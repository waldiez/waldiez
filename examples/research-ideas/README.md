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
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[research-ideas.waldiez](research-ideas.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the search tool's code, [tools.py](tools.py), beside the flow. The name
typed here names the file, `research-ideas.waldiez`, and is the flow's id. The name people
read is set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *research-ideas* in **New flow's name**, and press **New**.
- Set **Name** to `Research ideas`.
- Set **Description** to:

> A researcher reads the newest papers on a topic, an inventor proposes an idea from them, and a
> reviewer searches for whether it has been done.

- Add `example` and `tools` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. A tool to search papers

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `search_papers`, which searches arXiv and needs no key.
Code runs where the flow is exported or run with `waldiez run`; the flow runner refuses it,
as the editor says.

- Press **+ Python function**.
- Set **Id** to `search_papers`.
- Set **Function** to `tools:search_papers`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.

### 4. The researcher, who searches

A model with a tool may call it, as often as it needs, before it answers. What the search
returns goes back to the model, not to the others: its prompt asks it to report what it
found, as the others see only its reply.

- Press **+ Conversation**.
- Set **Name** to `Ideas`.
- Set **Start message** to `{input.text}`.
- Select **llm-1** in the Library.
- Set **Name** to `Researcher`.
- Set **Description** to `Finds the newest papers on the topic.`
- Set **Prompt** to:

> Find the newest papers on the topic given, with search_papers: two or three plain words,
> sorted by newest. When little on the topic is found, search once more with fewer or other
> words.
>
> Then report three papers at most, for a colleague who cannot see the search: each one's title,
> date and link, what it does, and what it leaves open. Report only what the search returned. If
> the search failed, say so, and name no papers.

- Set **Add a tool** to *search_papers*.

![The researcher, who searches](walkthrough/04.webp)

### 5. The inventor and the reviewer

The inventor proposes an idea from the papers; the reviewer searches, with the same tool,
for whether it has been done, and ends on a verdict the routing reads.

- Select **Ideas** in the Library.
- Press **+ llm**.
- Set **Name** to `Inventor`.
- Set **Description** to `Proposes an idea from the papers.`
- Set **Prompt** to:

> Propose one idea for research that follows from what the papers found leave open. Give it a
> title, the question it asks, why it matters, how to test it in three steps at most, and the
> papers it builds on, with their links. Name only papers that the others have given.
>
> When the reviewer says it has been done, change the idea so that it is new, or propose
> another. Write the whole idea out each time, and only the idea: no notes on what changed.
> Always propose one: when there is little or nothing to build on, say so under the papers.

- Select **Ideas** in the Library.
- Press **+ llm**.
- Set **Name** to `Reviewer`.
- Set **Description** to `Checks whether the idea has been done.`
- Set **Prompt** to:

> Check whether the idea just proposed has been done. Search with search_papers for its core,
> two or three plain words, sorted by relevance; search again, with fewer or other words, up to
> three times.
>
> Then name the closest paper found, with its link, and say in two or three sentences what the
> idea adds to it. End with one line: VERDICT: NEW when no paper found already does it, or
> VERDICT: DONE when one does. If the search failed, say that it could not be checked, and end
> with VERDICT: UNCHECKED.

- Set **Add a tool** to *search_papers*.

### 6. Papers, an idea, a review

The researcher, then the inventor, then the reviewer, each by a transition.

- Select **Ideas** in the Library.
- Press **+ transition**.
- Set **Id** to `papers`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Researcher*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Inventor*.
- Select **Ideas** in the Library.
- Press **+ transition**.
- Set **Id** to `idea`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Inventor*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Reviewer*.

### 7. Back to the inventor when it has been done

After the review: when the verdict is that it has been done, the inventor tries again;
otherwise the idea is reviewed, and the conversation ends. The verdict is matched in its
own case, so that "done" in a sentence does not count. Tried in their order, the first
that holds wins.

- Select **Ideas** in the Library.
- Press **+ transition**.
- Set **Id** to `done-before`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Reviewer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `VERDICT: DONE`.
- Under **Condition 2**, tick **Match case**.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Inventor*.
- Select **Ideas** in the Library.
- Press **+ transition**.
- Set **Id** to `reviewed`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Reviewer*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the idea is reviewed`.

![Back to the inventor when it has been done](walkthrough/07.webp)

### 8. Seven turns at most, the last idea the answer

Every turn is routed by a transition, so *otherwise* the conversation ends. Seven turns
give the inventor three tries; out of them, the run has failed, as every idea had been done.
The result is the inventor's last idea.

- Select **Ideas** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Inventor*.
- Set **Most turns** to `7`.
- Set **Out of turns** to *failure*.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "The topic." }
  },
  "examples": [{ "text": "Swarm robots in farming" }]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
