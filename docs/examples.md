# Examples

The repository's [`examples/`](https://github.com/waldiez/waldiez/tree/main/examples/)
folder holds flows to start from, each in a folder of its own with a README saying what
it shows, and a notebook that runs it. Most are waldiez 0.7's examples, remade.

| Example | Shows | 0.7 |
| --- | --- | --- |
| [Standup comedians](https://github.com/waldiez/waldiez/tree/main/examples/standup-comedians/) | a two-participant chat, ending on what is said | 01 |
| [Customer on-boarding](https://github.com/waldiez/waldiez/tree/main/examples/onboarding/) | conversations in sequence, a person answering | 02 |
| [Reflection: a blog post](https://github.com/waldiez/waldiez/tree/main/examples/reflection/) | a sub-conversation of reviewers on each draft | 03 |
| [Planning a report](https://github.com/waldiez/waldiez/tree/main/examples/planning/) | a person approving a plan, a model picking the speaker | 06 |
| [AutoDefense](https://github.com/waldiez/waldiez/tree/main/examples/autodefense/) | a sequence whose last step reads the first two | 09 |
| [Travel planning](https://github.com/waldiez/waldiez/tree/main/examples/travel-planning/) | a group taking turns in order | 10 |
| [Redundant: three approaches](https://github.com/waldiez/waldiez/tree/main/examples/redundant/) | sub-conversations chained, the best kept | 21 |

Each is checked on every change: it loads with nothing to say, exports, runs to its end
on the `fake` model, and its notebook is current.

```sh
uv run waldiez run examples/standup-comedians/standup-comedians.waldiez --llm fake
uv run waldiez edit examples/
```

0.7's examples not remade: 05 Coding (0.8 runs no generated code), 07 RAG (deprecated in
0.7), 12 Reasoning and 13 Captain (AG2's own agents), 18 Doc Agent (no retrieval yet).
