# Travel planning

A planner drafts a trip; a local guide and a language expert each add to it; a summary
agent writes the final plan, day by day.

![Travel planning, drawn in the editor](canvas-light.webp)

Shows: a group taking turns in order (round robin), ending when a given participant has
spoken, a result from that participant.

## Run it

From the repository's root:

```sh
waldiez run examples/travel-planning/travel-planning.waldiez -i "Plan a three-day trip to Rome."
waldiez edit examples/travel-planning/travel-planning.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key.
[travel-planning.ipynb](travel-planning.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[travel-planning.waldiez](travel-planning.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `travel-planning.waldiez`, and is the flow's id. The
name people read is set in the inspector, where the new flow is selected, with what it does,
and tags to find it by.

- Type *travel-planning* in **New flow's name**, and press **New**.
- Set **Name** to `Travel planning`.
- Set **Description** to:

> A planner drafts a trip, a local guide adds what only locals know, a language expert adds tips
> for getting around in the local language, and a summary agent writes the final plan.

- Add `example` and `group chat` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The planner, in a conversation

A new conversation comes with a participant to start it, a model (`llm`): here the plan, and
the planner, who drafts the trip from what the run is given. A name given to something new
also becomes its id (`plan`, `planner`).

- Press **+ Conversation**.
- Set **Name** to `Plan`.
- Set **Start message** to `{input.text}`.
- Select **llm-1** in the Library.
- Set **Name** to `planner`.
- Set **Description** to `Drafts the trip.`
- Set **Prompt** to:

> You are a helpful assistant that suggests a travel plan for the user's request.

### 4. The others, in the order they speak

Each new participant joins the conversation selected, at the end of its list, and a new
conversation passes the turn to the next in that list (*next in turn*): the planner, the
local guide, the language expert, then the summary agent, who writes the plan.

- Select **Plan** in the Library.
- Press **+ llm**.
- Set **Name** to `local guide`.
- Set **Description** to `Local activities and places.`
- Set **Prompt** to:

> You are a local who knows the place. Add one or two authentic activities or places to eat to
> the plan.

- Select **Plan** in the Library.
- Press **+ llm**.
- Set **Name** to `language expert`.
- Set **Description** to `Language and communication tips.`
- Set **Prompt** to:

> You review the plan for what a traveller should know about the local language and how to
> communicate. Add short, useful tips.

- Select **Plan** in the Library.
- Press **+ llm**.
- Set **Name** to `travel summary agent`.
- Set **Description** to `Writes the final plan.`
- Set **Prompt** to:

> Take everything said and write the detailed final travel plan, day by day. Reply with the plan
> only.

![The others, in the order they speak](walkthrough/04.webp)

### 5. Ending on the plan

Once the summary agent has written the plan, a transition ends the conversation, which
would otherwise go round again to the planner. Four turns at most, one each; the result is
the summary agent's plan.

- Select **Plan** in the Library.
- Press **+ transition**.
- Set **Id** to `planned`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *travel summary agent*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the plan is written`.
- Select **Plan** in the Library.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *travel summary agent*.
- Set **Most turns** to `4`.

![Ending on the plan](walkthrough/05.webp)

### 6. What a run takes and gives

A run's input is the trip to plan, as `text`; its output, the plan.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "The trip to plan." }
  },
  "examples": [{ "text": "Plan a three-day trip to Rome." }]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
