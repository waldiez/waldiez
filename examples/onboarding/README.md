# Customer on-boarding

A new customer is on-boarded in three conversations, one after the other: the first asks
their name and location, the second their interests, and the third entertains them with
something on those topics, until they say bye. The customer is a person, who answers each
question.

![Customer on-boarding, drawn in the editor](canvas-light.webp)

Shows: `agent.then` (conversations run in order), `{previous.result}` and
`{results.<conversation>}`, a person in the flow, results from a participant and from a
summary.

## Run it

From the repository's root:

```sh
waldiez run examples/onboarding/onboarding.waldiez -i "A new customer has signed up."
waldiez edit examples/onboarding/onboarding.waldiez
```

Without `-i`, the run asks for its input. You are the customer: the run asks you each
question in the terminal. `--llm fake` tries it with no model or key.
[onboarding.ipynb](onboarding.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[onboarding.waldiez](onboarding.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `onboarding.waldiez`, and is the flow's id. The name
people read is set in the inspector, where the new flow is selected, with what it does, and
tags to find it by.

- Type *onboarding* in **New flow's name**, and press **New**.
- Set **Name** to `Customer on-boarding`.
- Set **Description** to:

> Three conversations in turn: one asks a new customer's name and location, one their interests,
> and one engages them with something they will like, using both answers.

- Add `example`, `sequence` and `human` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has three agents and a
customer, so take out both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The first conversation: who the customer is

A new conversation comes with a participant to start it, a model (`llm`): here, the agent
that asks the customer's name and location. A name given to something new also becomes its
id (`about-you`, `personal-information-agent`).

- Press **+ Conversation**.
- Set **Name** to `About you`.
- Select **llm-1** in the Library.
- Set **Name** to `personal information agent`.
- Set **Description** to `Asks the customer's name and location.`
- Set **Prompt** to:

> You are onboarding a new customer. Ask only for their name and location, in one friendly
> sentence. Do not ask for anything else.

### 4. The customer, a person

A `human` participant is a person, asked in the terminal, the editor's page, a notebook, or
wactorz's dashboard, wherever the flow runs. A new one joins the conversation selected. What
it **Asks** is what the person is shown: here, what the agent just said (`{last.text}`).

- Select **About you** in the Library.
- Press **+ human**.
- Set **Name** to `customer`.
- Set **Description** to `The new customer.`
- Set **Asks** to `{last.text}`.

![The customer, a person](walkthrough/04.webp)

### 5. One question, one answer, kept short

The agent asks on what the run is given, the customer answers, and the conversation ends at
two turns. What it gives back is not the answer as typed: a model sums it up, as the
summary prompt asks, so that the next conversations read a plain "name, location".

- Select **About you** in the Library.
- Set **Start message** to `{input.text}`.
- Set **Result** to *a summary by a model*.
- Set **Summary prompt** to:

> Return the customer's name and location as: name, location. Nothing else.

- Set **Most turns** to `2`.

![One question, one answer, kept short](walkthrough/05.webp)

### 6. Then: their interests

A conversation added after the first runs after it, in order (the flow's settings list the
sequence). Its new participant asks about interests. The customer, already in the flow, is
added to it from the conversation's list. It starts from what the conversation before gave
back, `{previous.result}`, and its result is the customer's answer.

- Press **+ Conversation**.
- Set **Name** to `Interests`.
- Set **Add a participant** to *customer*.
- Set **Start message** to `The customer: {previous.result}.`
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *customer*.
- Set **Most turns** to `2`.
- Select **llm-1** in the Library.
- Set **Name** to `topic preference agent`.
- Set **Description** to `Asks the customer's interests.`
- Set **Prompt** to:

> You are onboarding a new customer. Ask which topics they like to read about, in one friendly
> sentence.

![Then: their interests](walkthrough/06.webp)

### 7. Then: something they will like

The last conversation reads both answers: the first conversation's by its id,
`{results.about-you}`, and the one just before as `{previous.result}`.

- Press **+ Conversation**.
- Set **Name** to `Engage`.
- Set **Add a participant** to *customer*.
- Set **Start message** to:

> The customer: {results.about-you}. What they like: {previous.result}.

- Select **llm-1** in the Library.
- Set **Name** to `customer engagement agent`.
- Set **Description** to `Engages the customer.`
- Set **Prompt** to:

> You keep a new customer entertained with a fun fact, a joke or a short story on the topics
> they like, addressed to them by name. When they say bye, thank them in one line.

### 8. Until the customer says bye

The agent and the customer take turns, six at most, until the customer says bye or exit. The
transition checks who said it as well as what was said, so that an agent's goodbye does not
end it. A condition of conditions: *all of* the customer speaking, and *any of* the two words.

- Select **Engage** in the Library.
- Press **+ transition**.
- Set **Id** to `bye`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *customer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *any of*.
- Under **Condition 1** in **Condition 2**, set **Text** to `bye`.
- Under **Condition 2**, press **+ condition**.
- Under **Condition 2** in **Condition 2**, set **Text** to `exit`.
- Under **Then**, set **Reason** to `the customer said bye`.

![Until the customer says bye](walkthrough/08.webp)

### 9. What the run gives back

The last conversation's result is the run's output: a model's summary of who the customer
is, what they like, and what they were told.

- Select **Engage** in the Library.
- Set **Result** to *a summary by a model*.
- Set **Summary prompt** to:

> In one paragraph: who the customer is, what they like, and what they were told.

- Set **Most turns** to `6`.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "What the first agent is told." }
  },
  "examples": [{ "text": "A new customer has signed up." }]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
