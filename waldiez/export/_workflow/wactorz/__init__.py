# SPDX-License-Identifier: Apache-2.0
"""What the flow needs beyond wactorz's own: no part of it needs waldiez.

- `agent`: an agent, its turns taken by one of wactorz's models, with tools.
- `models`: the flow's models; `tools`, `servers`: what its agents may call.
- `routing`: who speaks next, after each turn of a conversation.
- `runner`: the flow and its conversations; `parts`: people, and functions.
- `deployed`: the flow as an agent of wactorz.
- `terminal`: a run at the terminal, people asked there.

The rest is what these are made of.
"""
