# The editor

The editor draws a flow and edits it: each conversation a frame, each participant a card in
it, each transition an edge. The file stays the source: everything the editor does is a
change to the `.waldiez` document, which it checks as you go.

It is in three places, the same editor in each:

| Where | Opens | Keeps | Runs |
| --- | --- | --- | --- |
| `waldiez edit` | a folder's flows | saves into the folder | here, or on a wactorz started for the run |
| the dashboard tab | a new flow, a file, a copy of one running | Download | no: says how to deploy it |
| the static page | a new flow, a file, a drop, an address, an example | Download | no |

## On your machine: `waldiez edit`

```sh
waldiez edit examples/
waldiez edit examples/reflection/reflection.waldiez
```

serves the editor for the flows of one folder (or the file's folder, with that file open)
and opens it in the browser. Open a flow, start a new one (an empty folder offers a few of
the [examples](examples.md) too), and Save (or Ctrl+S) back into the folder; leaving a flow
with changes not saved, or with a run going, asks first (the run stops). A `.waldiez` file
dropped on the page opens as a copy, which Save writes into the folder; a flow whose tools
are Python files needs those copied there too, by hand. It listens on this machine only, and
its address carries a token: only a page opened from it reads or writes the folder's files
or runs them. The browser it starts is given another address, which opens the page once:
what a program is started with, others on the machine can read. Ctrl-C stops it. `--port`
picks the port, `--no-browser` only says the address.

Run runs the flow as the editor has it, and shows it live in the editor's place: each
turn as it is taken, who is speaking, the cost and time so far, and a person's questions
to answer in the page. It runs here, as `waldiez run` does (`--llm`, `--model` and
`--env-file` as there), or on a wactorz started for the run, as `waldiez run --wactorz`
does: a flow whose `agent` participants ask wactorz actors runs there.

## A first flow, step by step

The pictures follow the reader's light or dark setting; `docs/screenshots.py` takes them.

### Open a folder

```sh
waldiez edit examples/reflection/reflection.waldiez
```

![The editor on the reflection example: the Library, the canvas and the inspector](assets/editor/open-light.webp)

On the left, the Library: the flow's conversations, participants, models and tools, and
what can be added. In the middle, the canvas: each conversation a frame, its participants
in turn order, START where it begins and END where a transition ends it. On the right,
the inspector, for what is selected. At the bottom, the problems, here none, and where
the flow can run.

### Start a flow

Type a name in "New flow's name" and press New. The new flow is not a file yet (Save
writes it): it starts as a chat, a person (`you`) and an assistant taking turns until the
person says bye.

![A new flow, support desk: one conversation, you and an assistant](assets/editor/new-light.webp)

### Edit what is selected

Select the assistant, in the Library or on the canvas, and the inspector shows its name,
prompt, model, tools and handoffs. In a prompt, `{` lists the templates in reach here,
each with what it gives; Enter or a click puts one in.

![The assistant's prompt, the template names listed after a {](assets/editor/complete-light.webp)

### Fix what is wrong

A problem is said where it is, and listed at the bottom. Here `{last.txt}`, a template
that does not exist: an error, so Run is off until it is fixed. A warning does not stop
a run.

![The prompt with {last.txt}, said to be an error; Run turned off](assets/editor/problem-light.webp)

### Run it

Run shows the flow as it runs, read only. Give it an input, or nothing (a flow with an example
input starts with that one), pick where it runs (here, or on a wactorz started for the run)
and press Start. When a person's turn comes,
the side panel asks; each turn is listed as it is taken, with its cost.

![A run: the assistant asked for the order number; your turn again](assets/editor/run-light.webp)

Saying bye ends this one. Its output is what the assistant said last; Run again starts
another, and Back to editing goes back.

![The run ended by bye, its output under the turns](assets/editor/done-light.webp)

Step through, beside Start, runs it paused: before each conversation starts, each turn,
each transition and each end, the canvas marks what comes next and the side panel says
it, with what chose the speaker and the conversation's context. Step goes on to the next
stop, Go on to the end, and Pause stops it again on the way.

![A run paused: the assistant marked as speaking next; Step, Go on and Pause beside it](assets/editor/step-light.webp)

### Place a pattern

Patterns, under the conversations, places a whole [pattern](patterns.md). A Reflection
loop adds a writer and a critic, in a new conversation the flow runs after the chat; it
starts from `{previous.result}`, what the chat ended with. What it places is plain
participants and routing, which edit like the rest.

![A reflection loop placed after the chat; the inspector on its conversation](assets/editor/pattern-light.webp)

Save (or Ctrl+S) writes `support-desk.waldiez` into the folder.

A file changed elsewhere (by git, say, or another editor) shows as it is now when you come back
to the page. With changes of your own not saved, the page asks which to keep.

## Learn by building

Every [example](examples.md)'s page ends with how to build it here, step by step, from a new
flow, with a picture of the editor along the way; each is checked to build exactly the
example. Taken in this order, each adds a little to the ones before:

1. [Standup comedians](../examples/standup-comedians/README.md#build-it-in-the-editor): two models
   in one conversation, and a transition that ends it on what is said.
2. [Ask Wikipedia](../examples/ask-wikipedia/README.md#build-it-in-the-editor): the new flow's chat
   kept and changed, a model with tools, and a person asked again until they say bye.
3. [Customer on-boarding](../examples/onboarding/README.md#build-it-in-the-editor): conversations
   one after another, each starting from what the one before gave.
4. [Weather travel tips](../examples/weather-tips/README.md#build-it-in-the-editor): a tool as a
   participant, what it returns kept in the context, and routing on it.
5. [Ask a specialist](../examples/specialists/README.md#build-it-in-the-editor): a reply with
   fields, routing on them, and a transition that sets what a person is asked.
6. [Reflection](../examples/reflection/README.md#build-it-in-the-editor): a conversation called by
   another on each draft, and its result kept.
7. [Planning a report](../examples/planning/README.md#build-it-in-the-editor): a person picking an
   option, priorities, and a model choosing who speaks when no transition holds.
8. [Order desk](../examples/order-desk/README.md#build-it-in-the-editor): handoffs, models passing
   the turn themselves.
9. [A report by two teams](../examples/team-report/README.md#build-it-in-the-editor): one call after
   another, and a section sent back once.
10. [The gardener and the greenhouse](../examples/gardener/README.md#build-it-in-the-editor), [The
    morning paper](../examples/morning-paper/README.md#build-it-in-the-editor) and [Purchase
    requests](../examples/purchases/README.md#build-it-in-the-editor): a flow as an agent, with a
    wactorz actor in it, on a schedule, or taking requests from a topic, several at once.

## Editing

- **The Library** places a participant, or a whole [pattern](patterns.md), on the canvas:
  drag it to where it goes, or pick it.
- **The inspector** edits what is selected: the flow, a conversation, a participant, a
  transition. A prompt's box completes templates: type `{` for the names in reach.
- **A new conversation** runs after those there, in the order the flow's settings show. Once a
  turn calls it (a transition's *conversation*), it leaves that order, and runs when called.
- **Problems** lists what is wrong, each where it is; select one to go there. A flow
  runner's refusals are listed too, judged by the settings where the editor runs.
- **Tools** are offered from the runner's catalog (as `waldiez tools` lists it), with what
  each needs set and whether it is.
- **Undo and Redo** take back and redo each change; typing in one box is one change.
- **Download** gives the `.waldiez` file.
- **Export** gives the folder [`waldiez export --agent`](running.md#deploy-it-as-an-agent)
  makes of the flow as it is in the editor, zipped: what wactorz starts as an agent. The static page
  has no Export, and the dashboard tab refuses a flow whose tools are Python files beside
  it, which it does not have.

## On wactorz: the dashboard tab

With `waldiez` in `WACTORZ_EXTENSIONS`, wactorz's dashboard has a Waldiez tab: the flow
agents running there, each drawn with its runs live, a person's questions answered in the
tab, and Stop for a run started there. Step through runs one paused, as in `waldiez edit`,
from the tab that started it, also after the tab was left for another page or reloaded. The
agent stops a run left at one pause for half an hour. Its editor opens a new flow, a file from your
computer (chosen, or dropped on the page), or a copy of a flow running there, and judges it
by that wactorz's flow runner settings and tool catalog. The tab keeps no files: Download
keeps the flow, and Run says how to deploy it.

## In a notebook

`waldiez.start` draws a flow and its run in a notebook's cell, with the same canvas: see
[Running](running.md#in-a-notebook).
