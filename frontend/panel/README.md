# The dashboard tab

The waldiez tab on the wactorz dashboard, a panel in wactorz's sense (`docs/extensions.md`,
"A dashboard tab from a package"). `mount(root, host)` draws the flows the server lists
(`GET /api/waldiez/flows`, from `waldiez/ext`), one at a time as the address says
(`#/waldiez/<agent>`), and follows each run on the agent's events topic, which the
dashboard relays to the tab.

`bun run build` writes one module, React included, to `../../waldiez/ext/panel.js`: the
dashboard serves a panel one script and allows nothing from elsewhere. The file is not
kept in git; the Python package's wheel ships it as a build artifact, so build before
building the wheel.

The tab appears once waldiez is enabled as a wactorz extension:
`WACTORZ_EXTENSIONS=waldiez`.
