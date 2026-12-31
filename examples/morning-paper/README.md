# The morning paper

Every morning at 07:30 a press agency fetches the day's news, a writer makes a short paper of
it for your interests, and a checker compares the paper with the news before it is published.

![The morning paper, drawn in the editor](canvas-light.webp)

Shows: a flow that starts its own runs (`schedule`, `schedule_input`), and a check that takes
the place of a person, since nobody reads the paper before it goes out.

The checker can send the paper back once. If it is still not right, or there is no news, the
run ends as a failure (`"outcome": "failure"`), and what is published is
`{"error": {"reason": "…"}}`, not a paper.

The news is [Wikipedia](https://www.wikipedia.org)'s, in English: its front page, and what
happened on this day. A story stays there for days, so [tools.py](tools.py) says which are new
since yesterday, and the paper leads with those: tomorrow's should not read like today's.

## Run it

`waldiez run` takes no notice of the schedule: it makes one paper, now. It needs a network
connection, and no key but the model's. From the repository's root:

```sh
waldiez run examples/morning-paper/morning-paper.waldiez -i '{"interests": "science and sport"}'
waldiez edit examples/morning-paper/morning-paper.waldiez
```

`--llm fake` fetches the news, but its checker never passes the paper.
[morning-paper.ipynb](morning-paper.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[morning-paper.waldiez](morning-paper.waldiez) is the flow.

## Every morning

Export it, and keep a wactorz running with it, which needs an MQTT broker:

```sh
waldiez export examples/morning-paper/morning-paper.waldiez --agent -o morning-paper
PYTHONPATH=$PWD/morning-paper WACTORZ_AGENTS=morning_paper:Agent \
  wactorz --minimal --llm anthropic
```

Each paper comes on `morning-paper/today`:

```sh
mosquitto_sub -t morning-paper/today
```

The hour is the machine's own, unless the schedule names a `tz`; a morning missed while
wactorz was down is not made up for. Change the hour and your interests in the flow's
settings (`schedule` and `schedule_input`), then export it again.
[Running](../../docs/running.md#on-a-schedule) has the other kinds of schedule.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the news tool's code, [tools.py](tools.py), beside the flow. The name
typed here names the file, `morning-paper.waldiez`, and is the flow's id. The name people
read is set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *morning-paper* in **New flow's name**, and press **New**.
- Set **Name** to `The morning paper`.
- Set **Description** to:

> Every morning: the day's news fetched, written up, checked against its source, and published.

- Add `example`, `schedule` and `news` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. The press agency, a tool that speaks first

The tool is `tools.py`'s `get_news`, as `module:function`. The press agency is a
`function` participant: its turn calls the tool, with no arguments (`{}`), and what it
returns is kept as `news`. Added with no conversation selected, it joins none; the new
conversation then takes it as its first speaker. Its context starts with `sent_back`, for
the routing.

- Press **+ Python function**.
- Set **Id** to `get_news`.
- Set **Function** to `tools:get_news`.
- Add `aiohttp>=3.13.3` to **Packages it needs**.
- Press **+ function**.
- Set **Name** to `Press agency`.
- Set **Description** to `Fetches the day's news.`
- Set **With** to `{}`.
- Set **Keeps its answer as** to `news`.
- Press **+ Conversation**.
- Set **Name** to `Paper`.
- Set **Start message** to `Today's paper, please.`
- Set **Starting context** to:

```json
{
  "sent_back": false
}
```

![The press agency, a tool that speaks first](walkthrough/03.webp)

### 4. A writer and a checker

The writer reads the news, and the reader's interests from the run's input; the checker
compares the paper with the news, and ends on a verdict the routing reads.

- Select **Paper** in the Library.
- Press **+ llm**.
- Set **Name** to `Writer`.
- Set **Description** to `Writes the paper.`
- Set **Prompt** to:

> You write a short morning paper from the press agency's news, for a reader interested in:
> {input.interests}.
>
> \- Start with the day, as a heading.  
> \- When no story is about what this reader is interested in, say so in one line.  
> \- Then the new stories (\`new\` is true), what this reader cares about first: two or three
> sentences each, and the story's link.  
> \- Then, in one line each, the stories that are still in the news (\`new\` is false).  
> \- Then one or two things that happened on this day, with the year.
>
> Write only what the agency says, in plain words: no detail, reason or opinion of your own, and
> no pronoun for a person that it does not give. Leave out a heading with nothing under it. At
> most 250 words, as Markdown, and nothing before or after the paper.
>
> When the checker sends it back, write the whole paper again with those things put right.

- Select **Paper** in the Library.
- Press **+ llm**.
- Set **Name** to `Checker`.
- Set **Description** to `Compares the paper with the news it is made from.`
- Set **Prompt** to:

> You check a morning paper before it goes out; nobody reads it between you and its readers.
> Compare the writer's last paper with the press agency's news, one statement at a time: names,
> numbers, dates, who did what, links, and which stories are new.
>
> Send it back only for what is wrong or is not in the news, or for words that are not the
> paper, such as a note from the writer (a line saying that no story is about the reader's
> interests belongs there); not for style, or for a story or a link left out.
>
> If all is right, answer only: VERDICT: PRINT  
> Otherwise list what to put right, then, on a line of its own: VERDICT: FIX

### 5. News, a paper, a check

Transitions are tried in their order, and the first that holds wins. With no news, the
run fails; otherwise the writer writes, and the checker checks. A paper that passes is
done; one that does not goes back to the writer once, noted by **Sets**, and the second
time the run fails rather than publish it.

- Select **Paper** in the Library.
- Press **+ transition**.
- Set **Id** to `no-news`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Press agency*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `news.ready`.
- Under **Condition 2**, set **Value** to `false`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `there is no news to write from`.
- Under **Then**, set **Outcome** to *failure*.
- Select **Paper** in the Library.
- Press **+ transition**.
- Set **Id** to `news`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Press agency*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Writer*.
- Select **Paper** in the Library.
- Press **+ transition**.
- Set **Id** to `written`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Writer*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Checker*.
- Select **Paper** in the Library.
- Press **+ transition**.
- Set **Id** to `print`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Checker*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `VERDICT: PRINT`.
- Under **Condition 2**, tick **Match case**.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the paper is checked`.
- Select **Paper** in the Library.
- Press **+ transition**.
- Set **Id** to `fix`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Checker*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `sent_back`.
- Under **Condition 2**, set **Value** to `false`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Writer*.
- Set **Sets** to:

```json
{
  "sent_back": true
}
```

- Select **Paper** in the Library.
- Press **+ transition**.
- Set **Id** to `not-right`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Checker*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the checker did not pass the paper`.
- Under **Then**, set **Outcome** to *failure*.

![News, a paper, a check](walkthrough/05.webp)

### 6. The paper is the answer

Every turn is routed, so *otherwise* the conversation ends. The result is the writer's
last paper.

- Select **Paper** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Writer*.
- Set **Most turns** to `8`.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": [
    "interests"
  ],
  "properties": {
    "interests": {
      "type": "string",
      "description": "What the reader cares about most."
    }
  },
  "examples": [
    {
      "interests": "science, nature and sport"
    }
  ]
}
```

- Set **Output** to `{"text": "{result}"}`.

### 7. Every morning at half past seven

Kept running as an agent, the flow runs by itself: every day at 07:30, with the input
given here, checked against the input schema. Each paper is published on
`morning-paper/today`.

- Select **Flow settings** in the Library.
- Set **Answers on** to `morning-paper/today`.
- Set **Runs by itself** to *every day*.
- Set **At (HH:MM)** to `07:30`.
- Set **Input of a scheduled run** to `{"interests": "science, nature and sport"}`.

![Every morning at half past seven](walkthrough/07.webp)

<!-- walkthrough: end -->
