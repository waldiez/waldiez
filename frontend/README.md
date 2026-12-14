# frontend

The waldiez frontend: a bun workspace of one library and the hosts over it.

| Folder     | Package                | What                                                                                                                                                           |
| ---------- | ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `react/`   | `@waldiez/react` (npm) | The canvas as a library: the flow format's types and reader, run state, avatars, `FlowView`, and the editor. See its [README](react/README.md).                |
| `site/`    | private                | The static canvas page: open a `.waldiez` file (or drop one, or `?flow=<url>`) and see it drawn, or edit it. Served under `/canvas` on docs.waldiez.io.        |
| `panel/`   | private                | The waldiez tab on the wactorz dashboard: the flows running there, with their runs live. Built into `../waldiez/ext/panel.js`, which the Python package ships. |
| `edit/`    | private                | The page `waldiez edit` serves: a folder's flows, edited and run. Built into `../waldiez/edit/static`.                                                         |
| `widget/`  | private                | The notebook view: a flow and its run in a cell. Built into `../waldiez/widget.js`.                                                                            |
| `testing/` |                        | Test helpers: the repository's example flows and fixtures, and editing JSON by dotted paths.                                                                   |
| `scripts/` |                        | What the builds and the tests share.                                                                                                                           |

The hosts reach the library through its public entry only, as an embedder outside
this repository would; the lint refuses a deep import.

## Commands

From the repository's root, `make js-check` (or `make check` for both sides). Here:

```sh
bun install
bun run check          # everything CI runs: lint, tests, builds
bun run lint           # tsc, prettier, eslint
bun run test           # vitest, held at 100% coverage of lines and branches
bun run build          # the library and every host
bun run docs           # the library's API reference
bun run fmt            # prettier and eslint --fix
bun run --cwd site dev # the page, served while you change it
```

## How strict

- TypeScript `strict`, plus `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`,
  `noPropertyAccessFromIndexSignature`, `verbatimModuleSyntax` and the rest in
  `tsconfig.json`. Type-checked with TypeScript 7; ESLint reads TypeScript 6.
- typescript-eslint `strictTypeChecked` and `stylisticTypeChecked`, `@eslint-react`'s
  strict set, `react-hooks`, `jsx-a11y` strict, `import/no-cycle`, and the library's
  layers (`flow`, `run`, `avatars`, `canvas`, `editor`) each importing only from the ones before it.
- Every line and branch tested; an axe check in each host's tests. A line is left out of
  coverage only with its reason beside it.
- The JSON Schema is the Python loader's own (`waldiez/flow/schema/flow-1.json`), read in
  place; a test compares the hand-written types' keys with it, both ways.
