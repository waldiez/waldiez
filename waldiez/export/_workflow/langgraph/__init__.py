# SPDX-License-Identifier: Apache-2.0
"""What the flow needs beyond LangGraph's own: no part of it needs waldiez.

- `runner`: the flow and its conversations, each a ``StateGraph``; `states`: what they keep.
- `speaking`: a LangChain agent in them; `parts`: people, and functions.
- `routing`: who speaks next, after each turn of a conversation.
- `models`: LangChain's chat models; `tools`, `servers`, `toolkits`: what agents may call.
- `terminal`: a run at the terminal, people asked there.

The rest is what these are made of.
"""
