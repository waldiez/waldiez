# Examples

Flows to start from, each with a page saying what it shows, how to run it, and how to build
it in the editor, step by step from a new flow; the flow itself, and a notebook that runs it.
In the repository, each is a folder of [`examples/`](https://github.com/waldiez/waldiez/tree/dev/examples/).

| Example | Shows |
| --- | --- |
| [Standup comedians](../examples/standup-comedians/README.md) | a two-participant chat, ending on what is said |
| [Customer on-boarding](../examples/onboarding/README.md) | conversations in sequence, a person answering |
| [Reflection: a blog post](../examples/reflection/README.md) | a sub-conversation of reviewers on each draft |
| [Planning a report](../examples/planning/README.md) | a person approving a plan, a model picking the speaker |
| [AutoDefense](../examples/autodefense/README.md) | a sequence whose last step reads the first two |
| [Travel planning](../examples/travel-planning/README.md) | a group taking turns in order |
| [Redundant: three approaches](../examples/redundant/README.md) | sub-conversations chained, the best kept |
| [Chess with tools](../examples/chess-game/README.md) | two players with a tool, a tool as a participant, routing on what it returns |
| [ReAct: searching the web](../examples/react-search/README.md) | reasoning and searching in a loop, a reply with fields, a tool with a key |
| [Order desk](../examples/order-desk/README.md) | agents handing over to one another, a person, sign-in before anything else |
| [Remote work request](../examples/remote-work/README.md) | a form filled in over several turns, a policy no model can bend, a person approving an email |
| [Research ideas](../examples/research-ideas/README.md) | a live search with no key, an idea checked by a second agent and sent back when it has been done |
| [Weather travel tips](../examples/weather-tips/README.md) | a tool that speaks first, an advisor called only when the weather is dangerous, an input of several fields |
| [Ask Wikipedia](../examples/ask-wikipedia/README.md) | one assistant with two tools, searching then reading, in a chat with a person |
| [Ask a specialist](../examples/specialists/README.md) | a router passing each question to one of four, or asking what is meant |
| [A report by two teams](../examples/team-report/README.md) | a hierarchy: teams as sub-conversations, each with its manager, and a section sent back once |
| [The gardener and the greenhouse](../examples/gardener/README.md) | a wactorz agent taking turns in a flow: asked, told what to do, and asked again |
| [The morning paper](../examples/morning-paper/README.md) | a flow on a schedule, which publishes what it made only once a checker has compared it with its source |
| [Purchase requests](../examples/purchases/README.md) | a person approving a step, only when it is needed, for up to a day; requests taken from a topic |
| [Currency chart](../examples/currency-chart/README.md) | a program a model writes, approved by a person and run in a container, its errors sent back |

Each is checked on every change: it loads with nothing to say, exports, runs on canned
replies, and its notebook is current. The `fake` model takes most of them to their end, but
not those whose tools need the network (currency-chart, morning-paper, react-search), nor
gardener without a broker.

```sh
waldiez run examples/standup-comedians/standup-comedians.waldiez --llm fake
waldiez edit examples/reflection/reflection.waldiez
```
