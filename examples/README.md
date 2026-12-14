# Examples

Flows in waldiez's format (schema 1), each in a folder of its own with a README saying
what it shows, and a notebook that runs it.

Check one, run it in the terminal, edit it, or open its notebook:

```sh
waldiez validate examples/reflection/reflection.waldiez
waldiez run examples/reflection/reflection.waldiez -i "Write a short post about bees."
waldiez edit examples/reflection/reflection.waldiez
```

`--llm fake` tries a flow with no model or key. A flow's notebook needs
`pip install "waldiez[notebook]>=0.8.0a0"`, and draws the run live in the cell.

| Example | Shows |
| --- | --- |
| [Standup comedians](standup-comedians/) | a two-participant chat, ending on what is said |
| [Customer on-boarding](onboarding/) | conversations in sequence, a person answering |
| [Reflection: a blog post](reflection/) | a sub-conversation of reviewers on each draft |
| [Planning a report](planning/) | a person approving a plan, a model picking the speaker |
| [AutoDefense](autodefense/) | a sequence whose last step reads the first two |
| [Travel planning](travel-planning/) | a group taking turns in order |
| [Redundant: three approaches](redundant/) | sub-conversations chained, the best kept |
| [Chess with tools](chess-game/) | two players with a tool, a tool as a participant, routing on what it returns |
| [ReAct: searching the web](react-search/) | reasoning and searching in a loop, a reply with fields, a tool with a key |
| [Order desk](order-desk/) | agents handing over to one another, a person, sign-in before anything else |
| [Remote work request](remote-work/) | a form filled in over several turns, a policy no model can bend, a person approving an email |
| [Research ideas](research-ideas/) | a live search with no key, an idea checked by a second agent and sent back when it has been done |
| [Weather travel tips](weather-tips/) | a tool that speaks first, an advisor called only when the weather is dangerous, an input of several fields |
| [Ask Wikipedia](ask-wikipedia/) | one assistant with two tools, searching then reading, in a chat with a person |
| [Ask a specialist](specialists/) | a router passing each question to one of four, or asking what is meant |
| [A report by two teams](team-report/) | a hierarchy: teams as sub-conversations, each with its manager, and a section sent back once |
| [The gardener and the greenhouse](gardener/) | a wactorz agent taking turns in a flow: asked, told what to do, and asked again |
| [The morning paper](morning-paper/) | a flow on a schedule, which publishes what it made only once a checker has compared it with its source |
| [Purchase requests](purchases/) | a person approving a step, only when it is needed, for as long as it takes; requests taken from a topic |
