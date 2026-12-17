# SPDX-License-Identifier: Apache-2.0
"""What a flow's conversations need beyond AG2's own: no part of it needs waldiez.

- `parts`: who speaks, and the conversations they speak in.
- `graph`: the conditions and targets AG2's ``TransitionGraph`` does not have.
- `adapter`, `runner`, `picks`: a run, on AG2's own workflow.
- `terminal`: a run at the terminal, people asked there.
- `models`: AG2's configs of the flow's models.
- `servers`: the flow's MCP servers, when it has some; `beside`: its own modules.
"""
