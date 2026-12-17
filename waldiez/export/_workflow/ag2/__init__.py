# SPDX-License-Identifier: Apache-2.0
"""What the flow needs beyond AG2's own: no part of it needs waldiez.

- `runner`: the flow and its conversations, each run on AG2's own workflow.
- `speaking`: an AG2 agent in them; `parts`: people, and functions.
- `graph`: the conditions and targets AG2's ``TransitionGraph`` does not have.
- `models`: AG2's configs of the flow's models; `servers`, `toolkits`: its MCP servers.
- `terminal`: a run at the terminal, people asked there.

The rest is what these are made of.
"""
