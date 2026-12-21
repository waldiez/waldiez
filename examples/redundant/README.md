# Redundant: three approaches, the best kept

A taskmaster states the task; three participants each solve it in a conversation of
their own, with their own approach (analytical, creative, thorough); an evaluator scores
the three and keeps the best.

![Redundant: three approaches, the best kept, drawn in the editor](canvas-light.webp)

Shows: sub-conversations chained with `return_to`, each writing its result into the
caller's context.

## Run it

From the repository's root:

```sh
waldiez run examples/redundant/redundant.waldiez \
  -i "Suggest a name and a one-line slogan for a neighbourhood tool-lending library."
waldiez edit examples/redundant/redundant.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[redundant.ipynb](redundant.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[redundant.waldiez](redundant.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `redundant.waldiez`, and is the flow's id. The name
people read is set in the inspector, where the new flow is selected, with what it does, and
tags to find it by.

- Type *redundant* in **New flow's name**, and press **New**.
- Set **Name** to `Redundant: three approaches, the best kept`.
- Set **Description** to:

> A task is solved three times, each in its own conversation and with its own approach; an
> evaluator compares the three and keeps the best.

- Add `example`, `nested` and `redundant` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The taskmaster and the evaluator

The main conversation has two participants: the taskmaster, who states the task, and the
evaluator, who keeps the best solution. A new conversation comes with a model to start it,
the taskmaster; a new participant joins the conversation selected. The evaluator's prompt
reads three solutions from the context, which nothing writes yet: the editor says so, until
a later step does.

- Press **+ Conversation**.
- Set **Name** to `Solve`.
- Set **Start message** to `{input.text}`.
- Select **llm-1** in the Library.
- Set **Name** to `taskmaster`.
- Set **Description** to `States the task.`
- Set **Prompt** to:

> Restate the task below clearly, with what a good solution must do. Do not solve it.

- Select **Solve** in the Library.
- Press **+ llm**.
- Set **Name** to `evaluator`.
- Set **Description** to `Compares the solutions and keeps the best.`
- Set **Prompt** to:

> Three solutions to the task:
>
> A (analytical):  
> {context.a}
>
> B (creative):  
> {context.b}
>
> C (thorough):  
> {context.c}
>
> Score each from 1 to 10 against the task, in one line each, then give the best one in full.

![The taskmaster and the evaluator](walkthrough/03.webp)

### 4. Three approaches, each a conversation

Each approach is a conversation of one model and one turn, which the main conversation
calls. A conversation added after the first is also added to what a run goes through; these
run only when called, so take each out of that sequence in the flow's settings. With one
participant and one turn, each needs no routing: *the conversation ends (no route)*. Each
gives back its one turn, what a conversation gives unless it says otherwise.

- Press **+ Conversation**.
- Set **Name** to `Approach A`.
- Set **Start message** to `{input.text}`.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Most turns** to `1`.
- Select **llm-1** in the Library.
- Set **Name** to `analytical`.
- Set **Description** to `Be analytical and precise, step by step.`
- Set **Prompt** to:

> Solve the task given. Your approach: Be analytical and precise, step by step. Reply with your
> solution only.

- Press **+ Conversation**.
- Set **Name** to `Approach B`.
- Set **Start message** to `{input.text}`.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Most turns** to `1`.
- Select **llm-1** in the Library.
- Set **Name** to `creative`.
- Set **Description** to `Be creative: look for an unusual angle.`
- Set **Prompt** to:

> Solve the task given. Your approach: Be creative: look for an unusual angle. Reply with your
> solution only.

- Press **+ Conversation**.
- Set **Name** to `Approach C`.
- Set **Start message** to `{input.text}`.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Most turns** to `1`.
- Select **llm-1** in the Library.
- Set **Name** to `thorough`.
- Set **Description** to `Be comprehensive: cover the edge cases.`
- Set **Prompt** to:

> Solve the task given. Your approach: Be comprehensive: cover the edge cases. Reply with your
> solution only.

- Select **Flow settings** in the Library.
- Press **Take Approach A out**.
- Press **Take Approach B out**.
- Press **Take Approach C out**.

![Three approaches, each a conversation](walkthrough/04.webp)

### 5. The task, three ways, one after another

After the taskmaster's turn, one transition calls the three in turn, each given the task as
the taskmaster put it (`{last.text}`). Each result is kept in the context, as `a`, `b` and
`c`, which the evaluator's prompt reads; then the next is called, as *Afterwards* says, and
after the third, the evaluator speaks.

- Select **Solve** in the Library.
- Press **+ transition**.
- Set **Id** to `three-ways`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *taskmaster*.
- Under **Then**, set **Kind** to *conversation*.
- Under **Then**, set **Conversation** to *Approach A*.
- Under **Then**, set **Message** to `{last.text}`.
- Under **Then**, set **Result kept as** to `a`.
- Under **Afterwards** in **Then**, set **Kind** to *conversation*.
- Under **Afterwards** in **Then**, set **Conversation** to *Approach B*.
- Under **Afterwards** in **Then**, set **Message** to `{last.text}`.
- Under **Afterwards** in **Then**, set **Result kept as** to `b`.
- Under **Afterwards** in **Afterwards** in **Then**, set **Kind** to *conversation*.
- Under **Afterwards** in **Afterwards** in **Then**, set **Conversation** to *Approach C*.
- Under **Afterwards** in **Afterwards** in **Then**, set **Message** to `{last.text}`.
- Under **Afterwards** in **Afterwards** in **Then**, set **Result kept as** to `c`.
- Under **Afterwards** in **Afterwards** in **Afterwards** in **Then**, set **Kind** to *speaker*.
- Under **Afterwards** in **Afterwards** in **Afterwards** in **Then**, set **Participant** to *evaluator*.

![The task, three ways, one after another](walkthrough/05.webp)

### 6. The best one kept

After the evaluator's turn, the conversation ends; nothing else routes it, so *Otherwise*,
it ends too. Two turns, the taskmaster's and the evaluator's, and the result is the
evaluator's.

- Select **Solve** in the Library.
- Press **+ transition**.
- Set **Id** to `kept`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *evaluator*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the best was kept`.
- Select **Solve** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *evaluator*.
- Set **Most turns** to `2`.

### 7. What a run takes and gives

A run's input is the task, as `text`; its output, the best solution.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "The task to solve three ways." }
  },
  "examples": [
    { "text": "Suggest a name and a one-line slogan for a neighbourhood tool-lending library." }
  ]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
