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
