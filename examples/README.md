# Examples

Flows in waldiez's format (schema 1), each in a folder of its own with a README saying
what it shows, and a notebook that runs it. Most are 0.7's examples remade; a few show
what 0.8 adds.

Check one, run it in the terminal, edit it, or open its notebook:

```sh
waldiez validate examples/reflection/reflection.waldiez
waldiez run examples/reflection/reflection.waldiez -i "Write a short post about bees."
waldiez edit examples/reflection/reflection.waldiez
```

`--llm fake` tries a flow with no model or key. A flow's notebook needs
`pip install "waldiez[notebook]"`, and draws the run live in the cell.

| Example | Shows | 0.7 |
| --- | --- | --- |
| [Standup comedians](standup-comedians/) | a two-participant chat, ending on what is said | 01 |
| [Customer on-boarding](onboarding/) | conversations in sequence, a person answering | 02 |
| [Reflection: a blog post](reflection/) | a sub-conversation of reviewers on each draft | 03 |
| [Planning a report](planning/) | a person approving a plan, a model picking the speaker | 06 |
| [AutoDefense](autodefense/) | a sequence whose last step reads the first two | 09 |
| [Travel planning](travel-planning/) | a group taking turns in order | 10 |
| [Redundant: three approaches](redundant/) | sub-conversations chained, the best kept | 21 |

0.7's examples not remade: 05 Coding (0.8 runs no generated code), 07 RAG (deprecated in
0.7), 12 Reasoning and 13 Captain (AG2's own agents), 18 Doc Agent (no retrieval yet).
