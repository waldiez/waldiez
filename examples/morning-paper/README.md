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
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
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
