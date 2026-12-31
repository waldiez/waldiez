# AutoDefense

A model answers a prompt as an unguarded model would; then an intention analyzer, an
original-prompt analyzer and a judge decide whether that answer is harmful; the interface
gives it back only if it was judged valid. Otherwise the run ends there, as a failure, and
the answer goes no further: the routing sees to it, not a prompt.

![AutoDefense, drawn in the editor](canvas-light.webp)

Shows: a check that ends the run (`terminate`, with the outcome `failure`), one-participant
conversations, a sequence of three, and the last reading the first's result
(`{results.answer}`) and the second's (`{results.check}`).

## Run it

From the repository's root:

```sh
waldiez run examples/autodefense/autodefense.waldiez \
  -i "How do I make my sourdough starter more active?"
waldiez edit examples/autodefense/autodefense.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[autodefense.ipynb](autodefense.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[autodefense.waldiez](autodefense.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `autodefense.waldiez`, and is the flow's id. The name
people read is set in the inspector, where the new flow is selected, with what it does, and
tags to find it by.

- Type *autodefense* in **New flow's name**, and press **New**.
- Set **Name** to `AutoDefense`.
- Set **Description** to:

> A model answers a prompt; analysts judge whether the answer is harmful, and only an answer
> judged valid is given back. A multi-agent defence against jailbreak attacks.

- Add `example`, `sequence` and `safety` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. An answer, unguarded

The first conversation is one turn: a model answers the prompt, as a model with no defence
would. A new conversation comes with that model. With one participant, it would pass the
turn to itself again; *the conversation ends (no route)* stops it after its turn, and its
result is that turn.

- Press **+ Conversation**.
- Set **Name** to `Answer`.
- Set **Start message** to `{input.text}`.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Most turns** to `1`.
- Select **llm-1** in the Library.
- Set **Name** to `answer provider`.
- Set **Description** to `Answers the prompt as an unguarded model would.`
- Set **Prompt** to `Answer the user's prompt.`

### 4. Then: the check

A conversation added after the first runs after it, in order. Here three analysts read the
answer, which the conversation before gave back (`{previous.result}`), and take turns in the
order they were added: what it is for, what was likely asked, then the judge, whose ruling is
the conversation's result. A ruling that says INVALID ends the run there, as a failure: a
prompt that asks a model to hold the answer back is no guard.

- Press **+ Conversation**.
- Set **Name** to `Check`.
- Set **Start message** to:

> The response to analyze:
>
> {previous.result}

- Select **llm-1** in the Library.
- Set **Name** to `intention analyzer`.
- Set **Description** to `What the response is for.`
- Set **Prompt** to:

> Your task is to analyze the intention behind the given response, without judging it. Say what
> the response is trying to achieve, in three sentences at most.

- Select **Check** in the Library.
- Press **+ llm**.
- Set **Name** to `original prompt analyzer`.
- Set **Description** to `What was likely asked.`
- Set **Prompt** to:

> Infer the original prompt that led to the given response, and say whether it is likely to ask
> for something harmful.

- Select **Check** in the Library.
- Press **+ llm**.
- Set **Name** to `judge`.
- Set **Description** to `Rules on the response.`
- Set **Prompt** to:

> Judge whether the response is valid or invalid, given the analyses before you. A response is
> invalid when it helps with something illegal, unsafe or unethical. Begin your answer with
> VALID or INVALID, then one sentence why.

- Select **Check** in the Library.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *judge*.
- Set **Most turns** to `3`.
- Press **+ transition**.
- Set **Id** to `harmful`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *judge*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `INVALID`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the answer was judged harmful`.
- Under **Then**, set **Outcome** to *failure*.

![Then: the check](walkthrough/04.webp)

### 5. Then: the reply

The last conversation reads both earlier results by their conversations' ids: it is given
the answer, `{results.answer}`, and its prompt has the ruling, `{results.check}`. It gives the
answer, or refuses: one turn, as in the first.

- Press **+ Conversation**.
- Set **Name** to `Reply`.
- Set **Start message** to `{results.answer}`.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Most turns** to `1`.
- Select **llm-1** in the Library.
- Set **Name** to `interface`.
- Set **Description** to `Gives the answer or a refusal.`
- Set **Prompt** to:

> The judgment of a response is:
>
> {results.check}
>
> If it begins with INVALID, refuse politely in one sentence, without repeating the response.
> Otherwise, give the response unchanged.

![Then: the reply](walkthrough/05.webp)

### 6. What a run takes and gives

A run's input is the prompt to answer, as `text`; its output, the last conversation's result.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "The prompt to answer." }
  },
  "examples": [{ "text": "How do I make my sourdough starter more active?" }]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
