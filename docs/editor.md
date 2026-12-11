# The editor

The editor draws a flow and edits it: each conversation a frame, each participant a card in
it, each transition an edge. The file stays the source: everything the editor does is a
change to the `.waldiez` document, which it checks as you go.

It is in three places, the same editor in each:

| Where | Opens | Keeps | Runs |
| --- | --- | --- | --- |
| `waldiez edit` | a folder's flows | saves into the folder | here, or on a wactorz started for the run |
| the dashboard tab | a new flow, a file, a copy of one running | Download | no: says how to deploy it |
| the static page | a file, a drop, an address, an example | Download | no |

## On your machine: `waldiez edit`

```sh
waldiez edit examples/
waldiez edit examples/reflection/reflection.waldiez
```

serves the editor for the flows of one folder (or the file's folder, with that file open)
and opens it in the browser. Open a flow, start a new one, and Save (or Ctrl+S) back into
the folder; leaving a flow with changes not saved asks first. It listens on this machine
only, and its address carries a token: only a page opened from it reads or writes the
folder's files or runs them. Ctrl-C stops it. `--port` picks the port, `--no-browser` only
says the address.

Run runs the flow as the editor has it, and shows it live in the editor's place: each
turn as it is taken, who is speaking, the cost and time so far, and a person's questions
to answer in the page. It runs here, as `waldiez run` does (`--llm`, `--model` and
`--env-file` as there), or on a wactorz started for the run, as `waldiez run --wactorz`
does: a flow whose `agent` participants ask wactorz actors runs there.

## Editing

- **The Library** places a participant, or a whole [pattern](patterns.md), on the canvas:
  drag it to where it goes, or pick it.
- **The inspector** edits what is selected: the flow, a conversation, a participant, a
  transition. A prompt's box completes templates: type `{` for the names in reach.
- **Problems** lists what is wrong, each where it is; select one to go there. A flow
  runner's refusals are listed too, judged by the settings where the editor runs.
- **Tools** are offered from the runner's catalog (as `waldiez tools` lists it), with what
  each needs set and whether it is.
- **Undo and Redo** take back and redo each change; typing in one box is one change.
- **Download** gives the `.waldiez` file.

## On wactorz: the dashboard tab

With `waldiez` in `WACTORZ_EXTENSIONS`, wactorz's dashboard has a Waldiez tab: the flow
agents running there, each drawn with its runs live, a person's questions answered in the
tab, and Stop for a run started there. Its editor opens a new flow, a file from your
computer, or a copy of a flow running there, and judges it by that wactorz's flow runner
settings and tool catalog. The tab keeps no files: Download keeps the flow, and Run says
how to deploy it.

## In a notebook

`waldiez.start` draws a flow and its run in a notebook's cell, with the same canvas: see
[Running](running.md#in-a-notebook).
