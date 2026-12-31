# Standup comedians

Two comedians, Joe and Cathy, trade jokes, each building on the last. The show ends when
one says "I gotta go", or after six jokes.

![Standup comedians, drawn in the editor](canvas-light.webp)

Shows: a two-participant chat, round robin, a transition that ends the conversation on
what was said, a turn limit.

## Run it

From the repository's root:

```sh
waldiez run examples/standup-comedians/standup-comedians.waldiez \
  -i "Cathy, tell me a joke about programmers."
waldiez edit examples/standup-comedians/standup-comedians.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[standup-comedians.ipynb](standup-comedians.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[standup-comedians.waldiez](standup-comedians.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `standup-comedians.waldiez`, and is the flow's id. The
name people read is set in the inspector, where the new flow is selected, with what it does,
and tags to find it by.

- Type *standup-comedians* in **New flow's name**, and press **New**.
- Set **Name** to `Standup comedians`.
- Set **Description** to:

> Two comedians trade jokes, each building on the last, until one says they have to go or six
> jokes are told.

- Add `example` and `chat` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one is two comedians, so take
out both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The show, and Joe

A new conversation comes with a participant to start it, a model (`llm`): here the show, and
Joe, who opens it. A name given to something new also becomes its id (`show`, `joe`). Joe's
prompt says how he ends the show, which the next steps watch for.

- Press **+ Conversation**.
- Set **Name** to `Show`.
- Select **llm-1** in the Library.
- Set **Name** to `Joe`.
- Set **Description** to `A stand-up comedian.`
- Set **Prompt** to:

> Your name is Joe and you are a stand-up comedian. Answer the last joke with one of your own
> that builds on it, in two or three lines. When it is time to stop, say: I gotta go.

### 4. Cathy

A new participant joins the conversation selected, so select Show first. The two now take
turns: a new conversation passes the turn to the next in its list (*next in turn*).

- Select **Show** in the Library.
- Press **+ llm**.
- Set **Name** to `Cathy`.
- Set **Description** to `A stand-up comedian.`
- Set **Prompt** to:

> Your name is Cathy and you are a stand-up comedian. Answer the last joke with one of your own
> that builds on it, in two or three lines.

![Cathy](walkthrough/04.webp)

### 5. Until one has to go

Joe opens on what the run is given (`{input.text}`). After each turn, a transition looks
for "I gotta go" in what was said, and ends the show. Without it, the show ends after six
turns. Either way, its result is its last turn, the last joke: what a conversation gives
back unless it says otherwise.

- Select **Show** in the Library.
- Set **Start message** to `{input.text}`.
- Press **+ transition**.
- Set **Id** to `gotta-go`.
- Under **When**, set **Kind** to *says*.
- Under **When**, set **Text** to `I gotta go`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `a comedian had to go`.
- Select **Show** in the Library.
- Set **Most turns** to `6`.

![Until one has to go](walkthrough/05.webp)

### 6. What a run takes and gives

A run's input is checked against the input schema: an object with the `text` the show opens
on, which `{input.text}` reads. Its example is what the editor's Run, and a notebook, start
with. The output is the show's result, as `text`.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "How the show opens." }
  },
  "examples": [{ "text": "Cathy, tell me a joke about programmers." }]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
