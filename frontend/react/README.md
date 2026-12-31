# @waldiez/react

The waldiez canvas as a React library: a `.waldiez` flow drawn, edited, and its runs
followed live as the flow agent publishes them.

`waldiez edit`, the waldiez tab of the wactorz dashboard, the static canvas page and the
notebook view are all made with it.

> 0.8 is a pre-release and shares nothing with 0.7's `Waldiez` component. See the
> [releases](https://github.com/waldiez/waldiez/releases).

## Install

```sh
npm install @waldiez/react@next react react-dom
```

React 19 is a peer dependency. The library styles itself (its stylesheet goes into the
page once, inline), so there is no CSS to import, and it runs on pages whose content
policy allows no `eval` and no stylesheet from elsewhere.

It is an ES module; `require` loads it too, on Node 22.12 or later. In a framework with server
components (Next.js), import it from a file that starts with `"use client"`.

What the package exports by name is its API. A view that cannot draw what it is given says so in
its own place, and the rest of your page stays.

## Draw a flow

```tsx
import { FlowView, parseFlowText } from "@waldiez/react";

const parsed = parseFlowText(await file.text());
if (parsed.ok) {
  root.render(<FlowView flow={parsed.flow} />);
} else {
  // Each problem names where it is, as a JSON pointer into the file.
  console.table(parsed.problems);
}
```

`parseFlow` checks a file against the flow format's JSON Schema (schema 1), the one the
Python loader checks first, so both accept the same files. A 0.7 file (no `schema`) is
told apart and refused with a word about it.

## Edit a flow

```tsx
import { Editor, readJson } from "@waldiez/react";

root.render(<Editor doc={readJson(text)} onChange={doc => save(JSON.stringify(doc, null, 2))} />);
```

`onChange` is given the whole document at each change, undo included. The editor lists the
problems it finds in it; a file that is no flow yet is opened all the same, and says why.
`readJson` is `JSON.parse`, but for a number JavaScript cannot keep (past 2^53): it throws,
where the file would be saved with another. `onUnread` says whether JSON is typed in a box
that does not read yet, which the document does not have.

Its second argument says whether more may be typed in the same field, as part of the same step to
undo. It is told again, with `false`, once the field is left.

Another `doc` given later is a change made outside the editor, such as the file changed on disk:
it is shown with the reader's place kept, as one more step to undo. For another flow, give the
editor another `key`. Where your page has its own history of the document, as an editor of files
does, give its undo and redo as `host.history`: the editor's keys and buttons then ask it, and
what it goes back to comes in as `doc`.

## Follow its runs

A flow agent publishes one event per turn and one per conversation's end, each with the
id of its run, on `extensions/waldiez/<agent>/turns` (`eventsTopic(agent)`). Read each payload with
`readEvent`, which drops anything that is not an event, and fold it into the runs with
`follow`:

```tsx
import { eventsTopic, FlowView, follow, NO_RUNS, readEvent, type Runs } from "@waldiez/react";

let runs: Runs = NO_RUNS;
broker.on(eventsTopic("draft-review"), payload => {
  const event = readEvent(payload);
  if (event !== undefined) {
    runs = follow(runs, event);
    root.render(<FlowView flow={flow} runs={runs} />);
  }
});
```

The view follows the newest run until the reader picks another; it shows who is speaking,
what was said, each conversation's turns against its cap, and how the run ended.

## What is in it

| Part      | What                                                                                                                     |
| --------- | ------------------------------------------------------------------------------------------------------------------------ |
| `flow`    | The format's types (`Flow`, `Participant`, `Target`, …), `parseFlow`, and its rules (`sequence`, `maxTurns`, `modelFor`) |
| `run`     | `readEvent`, `follow` and the run state: pure, no React                                                                  |
| `avatars` | The characters participants are drawn as: `lookFor` a participant in a mood, `avatarUrl` for its image                   |
| `canvas`  | `FlowView`, and its parts (`FlowCanvas`, `RunTimeline`, `RunPicker`, `flowGraph`) for a layout of your own               |
| `running` | `RunView` and `useRunning`: a flow run from a page of your own, its input, stepping and questions                        |
| `editor`  | `Editor`: a flow to change, with undo, an inspector and its problems                                                     |

Each layer imports only from the ones before it, as the lint enforces: `flow`, `run`,
`avatars`, `canvas`, `running`, `editor`.

## Develop

From `frontend/`, the workspace this package is in:

```sh
bun install
bun run check     # lint and types, the tests (100% coverage), the builds
bun run docs      # this API reference, into docs/
```
