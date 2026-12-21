# Planning a report

A planner breaks a report into steps, and a person (the admin) approves the plan or asks
for changes. Then a model picks who speaks next, the researcher or the writer, until the
writer ends the report with DONE.

![Planning a report, drawn in the editor](canvas-light.webp)

Shows: a person approving a step, transitions by speaker and by what was said, with a
priority, and a model choosing the speaker (`choose`, `by: model`).

## Run it

From the repository's root:

```sh
waldiez run examples/planning/planning.waldiez \
  -i "Write a short report on how heat pumps work and where they save the most energy."
waldiez edit examples/planning/planning.waldiez
```

Without `-i`, the run asks for its input. You are the admin: the run asks you, in the
terminal, to approve the plan or have it changed, and then what should change. `--llm fake`
tries the plan and its approval with no model or key, but not the choice of speaker, which
needs a model.
[planning.ipynb](planning.ipynb) runs it in a notebook (`pip install "waldiez[notebook]>=0.8.0a0"`),
drawn live in the cell; [planning.waldiez](planning.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `planning.waldiez`, and is the flow's id. The
name people read is set in the inspector, where the new flow is selected, with
what it does, and tags to find it by.

- Type *planning* in **New flow's name**, and press **New**.
- Set **Name** to `Planning a report`.
- Set **Description** to:

> A planner breaks a report into steps and a person approves the plan; then a model picks who
> speaks next, a researcher or the writer, until the writer finishes the report.

- Add `example`, `group chat` and `human` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. A planner, and an admin who approves

The report starts with the planner. The admin is a person who answers by picking one of
two options, approve or change.

- Press **+ Conversation**.
- Set **Name** to `Report`.
- Set **Start message** to `{input.text}`.
- Select **llm-1** in the Library.
- Set **Name** to `planner`.
- Set **Description** to `Plans the report; revises the plan when asked.`
- Set **Prompt** to:

> Given a report to write, plan what the researcher should find out for it: a numbered list of
> at most four steps, one line each. Put related questions in one step. Leave out checking
> sources and writing the report. Revise the plan, still in at most four steps, when the admin
> asks for changes.

- Select **Report** in the Library.
- Press **+ human**.
- Set **Name** to `admin`.
- Set **Description** to `Approves the plan.`
- Set **Asks** to:

> The plan:
>
> {last.text}
>
> Approve it, or have it changed?

- Add `approve` and `change` to **Options**.

![A planner, and an admin who approves](walkthrough/03.webp)

### 4. The admin's change, a second person

What to change is asked as its own turn, of a participant of its own, so that it can
be routed to: the same person, asked something else. Its id is set under Advanced, as a
name like this one makes a long one.

- Select **Report** in the Library.
- Press **+ human**.
- Set **Name** to `admin's change`.
- Set **Description** to `Says what to change in the plan.`
- Set **Asks** to `What should change in the plan?`
- Open **Advanced**.
- Set **Id** to `changes`.

### 5. A researcher and a writer

The researcher carries out the plan, one step at a time; the writer ends the report with
the line DONE when it is complete.

- Select **Report** in the Library.
- Press **+ llm**.
- Set **Name** to `researcher`.
- Set **Description** to `Carries out the plan's steps, one at a time.`
- Set **Prompt** to:

> Carry out the next step of the plan that is not done yet, and report what you found in a few
> short paragraphs. Say what you are unsure of.

- Select **Report** in the Library.
- Press **+ llm**.
- Set **Name** to `writer`.
- Set **Description** to `Writes the report once the steps are done.`
- Set **Prompt** to:

> Write the report from what the researcher found, in markdown with a title and sections. When
> the report is complete, end it with the line DONE.

### 6. Planning, until approved

After the planner, the admin; "approve" goes on to the researcher, and anything else to
the admin's change, then back to the planner. The change holds on any answer, so it is
tried after approve: its priority is lower (transitions are tried highest priority first,
in their order on a tie).

- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `to-admin`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *planner*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *admin*.
- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `approved`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *admin*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `approve`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *researcher*.
- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `change`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *admin*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *admin's change*.
- Set **Priority** to `-1`.
- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `revise`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *admin's change*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *planner*.
- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `done`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *writer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `DONE`.
- Under **Condition 2**, tick **Match case**.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the report is written`.

![Planning, until approved](walkthrough/06.webp)

### 7. Otherwise, a model picks

Once the plan is approved, no transition holds after the researcher, nor after the writer
before it is done: *otherwise*, a model chooses who speaks next, the researcher or the
writer, asked what the prompt says. A choice starts among everyone in the conversation, so
the other three are left out.

- Select **Report** in the Library.
- Under **Otherwise**, set **Kind** to *a choice*.
- Under **Among** in **Otherwise**, untick **planner**.
- Under **Among** in **Otherwise**, untick **admin**.
- Under **Among** in **Otherwise**, untick **admin's change**.
- Under **Otherwise**, set **Chosen by** to *the model default*.
- Under **Otherwise**, set **Asked** to:

> Pick the researcher while steps of the plan are not done; pick the writer once they all are.

![Otherwise, a model picks](walkthrough/07.webp)

### 8. Twelve turns at most, the writer's report the answer

The result is the writer's last turn, the report.

- Select **Report** in the Library.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *writer*.
- Set **Most turns** to `12`.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": [
    "text"
  ],
  "properties": {
    "text": {
      "type": "string",
      "description": "The report to plan and write."
    }
  },
  "examples": [
    {
      "text": "Write a short report on how heat pumps work and where they save the most energy."
    }
  ]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
