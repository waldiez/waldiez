# A report by two teams

A report on renewable energy, made the way an organisation would. A director briefs two
teams. In each, two specialists write notes, and their manager makes a section of them. A
reviewer accepts the sections or sends one back, and a writer makes the report.

![A report by two teams, drawn in the editor](canvas-light.webp)

Shows: a hierarchy of conversations. Each team is a sub-conversation (`conversation`) with
its own people, who speak in turn (`round_robin`) and see only their own team's notes; what
comes back up is the manager's section (`result`), kept in the context (`writes`) for those
above to read.

A section can go back once, whatever the reviewer says: the transition that sends it back
also marks it (`set`), and holds only while it is not marked. Otherwise a reviewer who is
never pleased would go on until the turns run out, with no report written.

The specialists write from a model's memory, so take their figures as rough, as the report
says. To have them look things up, give them tools, as in
[Ask Wikipedia](../ask-wikipedia/README.md). For a third team, add its conversation, and a
step to it.

## Run it

From the repository's root:

```sh
waldiez run examples/team-report/team-report.waldiez \
  -i "For the council of a small town by a river: which renewable energy to look into first."
waldiez edit examples/team-report/team-report.waldiez
```

Without `-i`, the run asks for its input. A run is nine model calls, and up to eight more
when sections go back. `--llm fake` tries it with no model or key.
[team-report.ipynb](team-report.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[team-report.waldiez](team-report.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `team-report.waldiez`, and is the flow's id. The
name people read is set in the inspector, where the new flow is selected, with
what it does, and tags to find it by.

- Type *team-report* in **New flow's name**, and press **New**.
- Set **Name** to `A report by two teams`.
- Set **Description** to:

> A director briefs two teams; in each, two specialists write notes and their manager a section;
> a reviewer may send a section back, and a writer makes the report.

- Add `example` and `sub-conversations` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The director, the reviewer and the writer

The report is the conversation a run starts with: the director briefs, the reviewer
reads the two sections, the writer makes the report. Its context starts with the sections,
`sky` and `ground`, empty, and whether each has been sent back. The reviewer's and the
writer's prompts read the sections; no step keeps them there yet, as the editor says.

- Press **+ Conversation**.
- Set **Name** to `Report`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "sky": "",
  "ground": "",
  "sky_revised": false,
  "ground_revised": false
}
```

- Select **llm-1** in the Library.
- Set **Name** to `Director`.
- Set **Description** to `Briefs the teams.`
- Set **Prompt** to:

> You direct a report on renewable energy. Two teams work for you: one on sun and wind, one on
> water and the earth's heat. From the request, write one brief for both, in at most 100 words:
> who reads the report, what they must decide, and what each section must answer. Do not write
> the report.

- Select **Report** in the Library.
- Press **+ llm**.
- Set **Name** to `Reviewer`.
- Set **Description** to `Accepts the sections, or sends one back.`
- Set **Prompt** to:

> You review the sections of a report against its brief.
>
> Sun and wind:  
> {context.sky}
>
> Water and heat:  
> {context.ground}
>
> Send a section back only for something its readers need and do not get, or for a
> contradiction: start your reply with the line REDO SUN AND WIND or REDO WATER AND HEAT, for
> one section at a time, then say what to change. A section can go back once; those that have:
> sun and wind {context.sky_revised}, water and heat {context.ground_revised}. Otherwise reply
> ACCEPTED, with one line for the writer on how the two fit together.

- Select **Report** in the Library.
- Press **+ llm**.
- Set **Name** to `Writer`.
- Set **Description** to `Makes the report of the sections.`
- Set **Prompt** to:

> Write the report that the brief asks for, in markdown, from these two sections and nothing
> else.
>
> Sun and wind:  
> {context.sky}
>
> Water and heat:  
> {context.ground}
>
> Start with a summary of three lines that answers the readers' question, then the two sections,
> then what to do next. Keep what the sections say they are unsure of.

![The director, the reviewer and the writer](walkthrough/03.webp)

### 4. The sun and wind team

Each team is a conversation of its own, which the report calls: two specialists write
notes, and their manager a section, which the team gives back. A name does not make a
short id, so `sky` is set under Advanced. Called, not run in turn, it is taken out of
the sequence a run goes through. A new conversation passes the turn to the next in its list
(*next in turn*), so three turns are one each.

- Press **+ Conversation**.
- Set **Name** to `Sun and wind`.
- Open **Advanced**.
- Set **Id** to `sky`.
- Set **Start message** to `{input.text}`.
- Select **Flow settings** in the Library.
- Press **Take Sun and wind out**.
- Select **llm-1** in the Library.
- Set **Name** to `Solar`.
- Set **Description** to `Knows solar power.`
- Set **Prompt** to:

> You are the specialist for solar power. Write notes for your manager on the brief given, on
> your subject only: how it works, what it costs and yields, where it suits, and its limits. At
> most 120 words. Give a figure only when you are sure of it, and say when one is rough. Nobody
> can answer you back: where it depends on the place, say on what. When the brief asks for
> changes to a section, give what those changes need.

- Select **Sun and wind** in the Library.
- Press **+ llm**.
- Set **Name** to `Wind`.
- Set **Description** to `Knows wind power.`
- Set **Prompt** to:

> You are the specialist for wind power. Write notes for your manager on the brief given, on
> your subject only: how it works, what it costs and yields, where it suits, and its limits. At
> most 120 words. Give a figure only when you are sure of it, and say when one is rough. Nobody
> can answer you back: where it depends on the place, say on what. When the brief asks for
> changes to a section, give what those changes need.

- Select **Sun and wind** in the Library.
- Press **+ llm**.
- Set **Name** to `Sun and wind manager`.
- Set **Description** to `Puts sun and wind together.`
- Set **Prompt** to:

> You manage the specialists for sun and wind. From their notes, write your team's section of
> the report that the brief asks for: at most 200 words, the two compared rather than listed,
> and one line on when to choose which. Use only what your specialists wrote; where they
> disagree or are unsure, say so. When the brief asks for changes to a section, give the whole
> section with them made. Reply with the section only.

- Select **Sun and wind** in the Library.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Sun and wind manager*.
- Set **Most turns** to `3`.

![The sun and wind team](walkthrough/04.webp)

### 5. The water and heat team

The same, with its own specialists and manager, as `ground`.

- Press **+ Conversation**.
- Set **Name** to `Water and heat`.
- Open **Advanced**.
- Set **Id** to `ground`.
- Set **Start message** to `{input.text}`.
- Select **Flow settings** in the Library.
- Press **Take Water and heat out**.
- Select **llm-1** in the Library.
- Set **Name** to `Hydro`.
- Set **Description** to `Knows hydroelectric power.`
- Set **Prompt** to:

> You are the specialist for hydroelectric power. Write notes for your manager on the brief
> given, on your subject only: how it works, what it costs and yields, where it suits, and its
> limits. At most 120 words. Give a figure only when you are sure of it, and say when one is
> rough. Nobody can answer you back: where it depends on the place, say on what. When the brief
> asks for changes to a section, give what those changes need.

- Select **Water and heat** in the Library.
- Press **+ llm**.
- Set **Name** to `Geothermal`.
- Set **Description** to `Knows geothermal energy and heat pumps.`
- Set **Prompt** to:

> You are the specialist for geothermal energy and heat pumps. Write notes for your manager on
> the brief given, on your subject only: how it works, what it costs and yields, where it suits,
> and its limits. At most 120 words. Give a figure only when you are sure of it, and say when
> one is rough. Nobody can answer you back: where it depends on the place, say on what. When the
> brief asks for changes to a section, give what those changes need.

- Select **Water and heat** in the Library.
- Press **+ llm**.
- Set **Name** to `Water and heat manager`.
- Set **Description** to `Puts water and the earth's heat together.`
- Set **Prompt** to:

> You manage the specialists for water and the earth's heat. From their notes, write your team's
> section of the report that the brief asks for: at most 200 words, the two compared rather than
> listed, and one line on when to choose which. Use only what your specialists wrote; where they
> disagree or are unsure, say so. When the brief asks for changes to a section, give the whole
> section with them made. Reply with the section only.

- Select **Water and heat** in the Library.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Water and heat manager*.
- Set **Most turns** to `3`.

### 6. The brief goes to one team, then the other

After the director, a transition calls the first team with the brief, `{last.text}`,
and keeps its section as `sky`. *Afterwards*, instead of a speaker, it calls the second
team, which keeps `ground`; and after that, the reviewer speaks.

- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `to-the-teams`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Director*.
- Under **Then**, set **Kind** to *conversation*.
- Under **Then**, set **Conversation** to *Sun and wind*.
- Under **Then**, set **Message** to `{last.text}`.
- Under **Then**, set **Result kept as** to `sky`.
- Under **Afterwards** in **Then**, set **Kind** to *conversation*.
- Under **Afterwards** in **Then**, set **Conversation** to *Water and heat*.
- Under **Afterwards** in **Then**, set **Message** to `{last.text}`.
- Under **Afterwards** in **Then**, set **Result kept as** to `ground`.
- Under **Afterwards** in **Afterwards** in **Then**, set **Kind** to *speaker*.
- Under **Afterwards** in **Afterwards** in **Then**, set **Participant** to *Reviewer*.

![The brief goes to one team, then the other](walkthrough/06.webp)

### 7. A section sent back, once

The reviewer sends a section back by starting with REDO and its name. Its team is called
again, with the review and the section; **Sets** notes that it was, so that it is sent
back once at most.

- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `redo-sky`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Reviewer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `REDO SUN AND WIND`.
- Under **Condition 2**, tick **Match case**.
- Under **When**, press **+ condition**.
- Under **Condition 3**, set **Kind** to *context*.
- Under **Condition 3**, set **Key** to `sky_revised`.
- Under **Condition 3**, set **Value** to `false`.
- Set **Sets** to `{"sky_revised": true}`.
- Under **Then**, set **Kind** to *conversation*.
- Under **Then**, set **Conversation** to *Sun and wind*.
- Under **Then**, set **Message** to:

> {last.text}
>
> The section to change:
>
> {context.sky}

- Under **Then**, set **Result kept as** to `sky`.
- Under **Afterwards** in **Then**, set **Kind** to *speaker*.
- Under **Afterwards** in **Then**, set **Participant** to *Reviewer*.
- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `redo-ground`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Reviewer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `REDO WATER AND HEAT`.
- Under **Condition 2**, tick **Match case**.
- Under **When**, press **+ condition**.
- Under **Condition 3**, set **Kind** to *context*.
- Under **Condition 3**, set **Key** to `ground_revised`.
- Under **Condition 3**, set **Value** to `false`.
- Set **Sets** to `{"ground_revised": true}`.
- Under **Then**, set **Kind** to *conversation*.
- Under **Then**, set **Conversation** to *Water and heat*.
- Under **Then**, set **Message** to:

> {last.text}
>
> The section to change:
>
> {context.ground}

- Under **Then**, set **Result kept as** to `ground`.
- Under **Afterwards** in **Then**, set **Kind** to *speaker*.
- Under **Afterwards** in **Then**, set **Participant** to *Reviewer*.

![A section sent back, once](walkthrough/07.webp)

### 8. Then the writer

Otherwise the sections are accepted, and the writer makes the report; then the
conversation ends. Every turn is routed, so *otherwise* it ends too. Six turns at most is
room for the director's, the reviewer's three at most, and the writer's; the teams' turns
are their own. The result is the report.

- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `accepted`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Reviewer*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Writer*.
- Select **Report** in the Library.
- Press **+ transition**.
- Set **Id** to `written`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Writer*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the report is written`.
- Select **Report** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Writer*.
- Set **Most turns** to `6`.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

`{"type": "object", "required": ["text"], "properties": {"text": {"type": "string", "description":
"What the report is for, and who reads it."}}, "examples": [{"text": "For the council of a small
town by a river: which renewable energy to look into first."}]}`

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
