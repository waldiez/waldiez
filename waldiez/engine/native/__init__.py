# SPDX-License-Identifier: Apache-2.0
"""The native runtime: turns made by wactorz's own model providers, in-process.

An `llm` participant's turn is one completion: its prompt (rendered) as the
system prompt, and the conversation's transcript rewritten for it by the one
history rule every engine follows (`project`). Model calls go through a
`Completer`, which is what both a wactorz provider and an agent's ``me.llm``
are, so cost and the cost limit come with them.

A participant is offered its own tools (each a `Toolset`, `waldiez.engine.tools`,
made by `waldiez.tools`), and, when it may hand off or finish, two the engine
makes: `handoff`, whose ``to`` is one of the participants it may hand to, and
`finish`. Calling either ends its turn. A call to one of its own tools is
answered with the tool's result (or what went wrong, for the model to read)
and the model is asked again. Tool calls stay private to the speaker: only the
turn's text goes into the transcript.

A `function` participant's turn is one call of its tool, with its ``args``
rendered; the result is the turn's value, and as text its message.

A `human` participant's turn is a question to the person (an `Operator`): its
prompt, rendered, with the last message as context, answered by picking one of
its ``options``, or, when it may hand off or finish, one of those (`HAND_OFF_TO`,
`FINISH_OPTION`). A turn with nothing to offer asks for words instead: what the
person types is the turn (`Question.words`; `asks_for_words` says where a flow
does). An `agent` participant's turn
is a task to that wactorz actor (an `Asker`), ``{"text": <the last message>}``;
its reply is the turn's value, and as text its message. A person who does not
answer in time, or an actor that is missing, fails or does not answer, fails
the conversation with the reason (`TurnFailedError`).

An `llm` participant with a ``response_schema`` is told to reply with one JSON
object matching it (the schema is added to its system prompt). Its reply is
read as JSON (a code fence or words around the object are tolerated) and
checked against the schema; one that does not match is sent back with what is
wrong, up to `REPLY_RETRIES` times, and then fails the conversation
(`TurnFailedError`). The turn's value is the object, and its text the object as
JSON. Ordinary tools are offered as usual; it is the reply after them that is
the object.

A `choose` by a participant asks that participant, by its kind: an `llm` one
picks the way a model does, with its own prompt and model; a `human` one is
asked "who speaks next?" with the candidates' names as the options; a
`function` one's tool is called with its args and returns the id; an `agent`
one's actor is sent the last message and the candidate ids and answers with
one. None of it is a turn: the pick is not in the history. The core checks the
pick is a candidate, whoever made it.

What the native runtime does not make yet (options wactorz cannot show a
person, a model other than the system's without a resolver) is listed by
`unsupported`, which every engine applies (`waldiez.engine.engines`), so a flow that
needs it is refused before it runs rather than halfway through. A runtime may
be given no system model: `uses_system_model` says whether a flow can call it,
and `other_models_used` lists the other models it can call, for a resolver.
"""

from waldiez.engine.history import Message
from waldiez.engine.tools import ToolSpec

from .picks import PICK_CANDIDATES, PICK_ONE, WHO_NEXT
from .ports import (
    Asker,
    Completer,
    ModelResolver,
    Operator,
    Question,
    ToolCall,
    ToolCompletion,
    ToolMessage,
)
from .runtime import (
    DEFAULT_SUMMARY_PROMPT,
    FINISH_TOOL,
    HANDOFF_TOOL,
    MAX_TOOL_ROUNDS,
    REPLY_AGAIN,
    REPLY_AS_JSON,
    REPLY_RETRIES,
    NativeRuntime,
)
from .support import (
    FINISH_OPTION,
    HAND_OFF_TO,
    MAX_OPTION_CHARS,
    MAX_OPTIONS,
    NoSystemModelError,
    UnsupportedModelError,
    UnsupportedTurnError,
    asks_for_words,
    human_options,
    other_models_used,
    unsupported,
    uses_system_model,
)

__all__ = [
    "DEFAULT_SUMMARY_PROMPT",
    "FINISH_OPTION",
    "FINISH_TOOL",
    "HANDOFF_TOOL",
    "HAND_OFF_TO",
    "MAX_OPTIONS",
    "MAX_OPTION_CHARS",
    "MAX_TOOL_ROUNDS",
    "PICK_CANDIDATES",
    "PICK_ONE",
    "REPLY_AGAIN",
    "REPLY_AS_JSON",
    "REPLY_RETRIES",
    "WHO_NEXT",
    "Asker",
    "Completer",
    "Message",
    "ModelResolver",
    "NativeRuntime",
    "NoSystemModelError",
    "Operator",
    "Question",
    "ToolCall",
    "ToolCompletion",
    "ToolMessage",
    "ToolSpec",
    "UnsupportedModelError",
    "UnsupportedTurnError",
    "asks_for_words",
    "human_options",
    "other_models_used",
    "unsupported",
    "uses_system_model",
]
