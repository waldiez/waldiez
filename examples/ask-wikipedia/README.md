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
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[ask-wikipedia.waldiez](ask-wikipedia.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the tools' code, [tools.py](tools.py), beside the flow. The name typed here
names the file, `ask-wikipedia.waldiez`, and is the flow's id. The name people read is set
in the inspector, where the new flow is selected, with what it does, and tags.

- Type *ask-wikipedia* in **New flow's name**, and press **New**.
- Set **Name** to `Ask Wikipedia`.
- Set **Description** to:

> An assistant that looks things up on Wikipedia before it answers, and takes follow-up
> questions.

- Add `example`, `tools` and `human` to **Tags**.

![Start a flow](walkthrough/01.webp)

### 2. Two tools: search, then read

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `search_wikipedia`, which finds pages, and
`read_page`, which reads one, section by section. Code runs where the flow is exported or
run with `waldiez run`; the flow runner refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `search_wikipedia`.
- Set **Function** to `tools:search_wikipedia`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.
- Press **+ Python function**.
- Set **Id** to `read_page`.
- Set **Function** to `tools:read_page`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.

### 3. The chat becomes the questions

A new flow is already a chat between a person, `you`, and an `assistant`: this flow is one
too, so it keeps them. Its conversation is renamed; a name does not change an id the flow
already had, so the id is set under Advanced. The assistant speaks first here, on the
question the run is given: taken out of the conversation and added again, the person comes
after it in turn.

- Select **chat** in the Library.
- Set **Name** to `Questions`.
- Open **Advanced**.
- Set **Id** to `questions`.
- Press **Take you out**.
- Set **Add a participant** to *you*.
- Set **Who speaks first** to *assistant*.
- Set **Start message** to `{input.text}`.

### 4. An assistant that looks things up

A model with tools may call them, as often as it needs, before it answers: here, a search,
then the page that should have the answer.

- Select **assistant** in the Library.
- Set **Name** to `Assistant`.
- Set **Description** to `Looks things up, then answers.`
- Set **Prompt** to:

> You answer questions from Wikipedia. Search it before you answer anything about the world,
> even when you think you know, then read the page that should have the answer: a search gives
> only how pages start, and a long page is read by section. When it does not have it, read
> another, or search again with other words. Search in the language where the subject is best
> covered, and answer in the language of the question.
>
> Answer in a few sentences, from what you found only, and end with the address of each page you
> used. When they do not have the answer, say so.
>
> You do not see again what you looked up for your earlier answers. They came from the pages
> they name: do not take them back, and look things up again when you need more from them.

- Set **Add a tool** to *search_wikipedia*.
- Set **Add a tool** to *read_page*.

![An assistant that looks things up](walkthrough/04.webp)

### 5. You, asked again

A person is asked what their participant **Asks**: here, the answer, and whether there is
more.

- Select **you** in the Library.
- Set **Name** to `You`.
- Set **Description** to `Asks, and asks again.`
- Set **Asks** to:

> {last.text}
>
> Ask something else, or say "bye".

### 6. Answers and questions, until bye

The new flow's chat ended when the person said bye, quit or exit; this one ends on bye
alone, after an answer. Take its transition out, and route each turn: after an answer, the
person; after the person, the end when they said just "bye" (*says only* leaves out the
spaces and punctuation around it), else the assistant again. Tried in their order, the
first that holds wins.

- Select **Questions** in the Library.
- Press **Transition bye**.
- Press **Delete transition**.
- Select **Questions** in the Library.
- Press **+ transition**.
- Set **Id** to `answered`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Assistant*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *You*.
- Select **Questions** in the Library.
- Press **+ transition**.
- Set **Id** to `bye`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *You*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `bye`.
- Under **Then**, set **Reason** to `no more questions`.
- Select **Questions** in the Library.
- Press **+ transition**.
- Set **Id** to `asks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *You*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Assistant*.
- Select **Questions** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.

![Answers and questions, until bye](walkthrough/06.webp)

### 7. What a run takes and gives

The chat already gave the assistant's last answer, in twenty turns at most. A run's input
is the first question, as `text`; its output, the last answer.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "Your question." }
  },
  "examples": [{ "text": "Why is the sky blue?" }]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
