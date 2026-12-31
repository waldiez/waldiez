# ReAct: searching the web

A reasoner answers a question the ReAct way (reason, act, observe): it thinks, names
something to search for, reads what the search found, and goes round again until it can
answer.

![ReAct: searching the web, drawn in the editor](canvas-light.webp)

Shows: a reply with fields (`response_schema`) kept in the context (`writes`) and routed on
(`context_equals`), a tool as a participant, given one of those fields (`args`), a field of
the result as the output (`{result.answer}`), and a tool that reads a key (`needs`, in
[tools.py](tools.py)).

## Run it

The search is [Tavily](https://tavily.com)'s and needs a key, in the environment or in a
`.env` file (from `.env.example`, at the root). From the repository's root:

```sh
export TAVILY_API_KEY=...
waldiez run examples/react-search/react-search.waldiez \
  -i "Which country hosted the 2024 Summer Olympics, and what is its highest mountain?"
waldiez edit examples/react-search/react-search.waldiez
```

Without `-i`, the run asks for its input. It needs the search's
key even with `--llm fake`, which tries it with no model.
[react-search.ipynb](react-search.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[react-search.waldiez](react-search.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the search tool's code, [tools.py](tools.py), beside the flow. The name
typed here names the file, `react-search.waldiez`, and is the flow's id. The name people
read is set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *react-search* in **New flow's name**, and press **New**.
- Set **Name** to `ReAct: searching the web`.
- Set **Description** to:

> A reasoner thinks, searches the web, reads what was found, and goes round again until it can
> answer.

- Add `example`, `tools` and `react` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The search tool

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `web_search`, which needs `aiohttp`, installed with an
export. Code runs where the flow is exported or run with `waldiez run`; the flow runner
refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `web_search`.
- Set **Function** to `tools:web_search`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.

### 4. A reasoner whose reply has fields

The reasoner's reply is an object, as its reply schema says: a thought, a query and an
answer, one of the last two empty. A reply that does not match is asked for again. Its
answer is kept as `step` in the context, so that its fields can be read
(`{context.step.query}`) and routed on.

- Press **+ Conversation**.
- Set **Name** to `Steps`.
- Set **Start message** to `{input.text}`.
- Select **llm-1** in the Library.
- Set **Name** to `Reasoner`.
- Set **Description** to `Thinks, then searches or answers.`
- Set **Prompt** to:

> You answer the question by reasoning and searching the web, one step at a time.
>
> At each step give:  
> \- thought: what you know so far, and what is still missing;  
> \- query: one thing to search the web for, when something is missing; else an empty string;  
> \- answer: the final answer in a sentence or two, once the searches support it; else an empty
> string.
>
> Give a query or an answer, never both. What a search finds comes as the next message. Rely on
> it rather than on memory, and answer after four searches at most. Nobody can answer you back,
> so ask nothing: given a topic instead of a question, search for what it is and what is new in
> it.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": ["thought", "query", "answer"],
  "properties": {
    "thought": { "type": "string", "description": "What is known, and what is missing." },
    "query": { "type": "string", "description": "What to search for, or empty." },
    "answer": { "type": "string", "description": "The final answer, or empty." }
  },
  "additionalProperties": false
}
```

- Set **Keeps its answer as** to `step`.

![A reasoner whose reply has fields](walkthrough/04.webp)

### 5. Search, a tool that takes turns

A `function` participant takes its turn by calling a tool, with arguments that are
templates: here the reasoner's query. What the search finds is its turn, which the reasoner
reads next.

- Select **Steps** in the Library.
- Press **+ function**.
- Set **Name** to `Search`.
- Set **Description** to `Searches the web for what the reasoner asked.`
- Set **With** to `{"query": "{context.step.query}"}`.

![Search, a tool that takes turns](walkthrough/05.webp)

### 6. Think, act, observe, until answered

After the reasoner's turn: with no query, it has answered, and the conversation ends;
otherwise the search runs (act). After a search, the reasoner reads it (observe).
Transitions are tried in their order, so the end is checked first.

- Select **Steps** in the Library.
- Press **+ transition**.
- Set **Id** to `answered`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Reasoner*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `step.query`.
- Under **Condition 2**, set **Value** to `""`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `answered`.
- Select **Steps** in the Library.
- Press **+ transition**.
- Set **Id** to `act`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Reasoner*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Search*.
- Select **Steps** in the Library.
- Press **+ transition**.
- Set **Id** to `observe`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Search*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Reasoner*.

![Think, act, observe, until answered](walkthrough/06.webp)

### 7. Eleven turns at most, and the answer

Every turn is routed by a transition, so *otherwise* the conversation ends. Eleven turns
are five searches and the answer; out of them, the run has failed, as there is no answer.
The result is the reasoner's last reply, an object, and the run's output is its `answer`
(`{result.answer}`).

- Select **Steps** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Reasoner*.
- Set **Most turns** to `11`.
- Set **Out of turns** to *failure*.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "The question." }
  },
  "examples": [
    { "text": "Which country hosted the 2024 Summer Olympics, and what is its highest mountain?" }
  ]
}
```

- Set **Output** to `{"text": "{result.answer}"}`.

<!-- walkthrough: end -->
