# Flows

A flow is one JSON file, `<name>.waldiez`: who takes part, the conversations they have,
how each turn is routed to the next, and what the flow takes in and gives back. This page
walks through it; the [flow schema](schema/flow/1.json) is the whole of it.

## The smallest flow

A writer improves a draft and a critic reviews it, until the critic approves:

```json
{
  "schema": 1,
  "id": "review",
  "name": "Draft review",
  "participants": {
    "writer": {
      "kind": "llm",
      "name": "writer",
      "prompt": "Improve the draft you are given. Reply with the draft only."
    },
    "critic": {
      "kind": "llm",
      "name": "critic",
      "prompt": "Review the draft. List what to change, or reply APPROVED."
    }
  },
  "conversations": {
    "review": {
      "participants": ["writer", "critic"],
      "start": { "speaker": "writer", "message": "{input.text}" },
      "routing": {
        "transitions": [
          {
            "id": "approved",
            "when": { "kind": "text_contains", "text": "APPROVED" },
            "then": { "kind": "terminate" }
          }
        ],
        "default": { "kind": "round_robin" }
      },
      "max_turns": 6,
      "result": { "from": "participant", "participant": "writer" }
    }
  },
  "agent": { "name": "draft-review", "entry": "review", "output": { "text": "{result}" } }
}
```

- `participants`: each by an id of its own, its `kind` saying what it is.
- `conversations`: each names who is in it, who speaks first and on what (`start`), how a
  turn leads to the next (`routing`), when it ends, and what it gives back (`result`).
- `agent`: the flow as one agent: what conversation it starts with (`entry`) and what
  it answers with (`output`). On wactorz it is an agent of its own.

Ids are words of letters, digits, `-` and `_` (`writer`, `status-check`); names are what
people read. The file also says `version` (the waldiez that wrote it), and may say
`description`, `tags`, and `ui` (where the editor draws things). Any key starting with
`x-` is kept and ignored.

## Participants

| `kind` | Takes a turn by | Key settings |
| --- | --- | --- |
| `llm` | a model's reply | `prompt`, `model`, `tools`, `response_schema`, `handoffs` |
| `human` | a person's answer | `prompt`, `options`, `timeout_s`, `handoffs` |
| `function` | calling a tool | `tool`, `args` |
| `agent` | asking a wactorz actor | `actor`, `timeout_s` |

- An **llm**'s `prompt` is its system prompt (a string, or a list of lines). Its `model`
  is one of the flow's `models`; without one, it uses the flow's `default` model, or the
  system's when the flow has none. A reply that does not match its `response_schema` is
  asked for again, twice at most.
- A **human** is asked `prompt` (by default, "Your turn as" and their name), shown the
  last turn, and offered `options` if given. Where a person is asked depends on where the
  flow runs: the terminal, the editor's page, a notebook's view, or wactorz's dashboard.
  A question with options takes only those. To let the person say more, add an option such
  as `change` that leads to a second person's turn with no options
  ([Purchase requests](../examples/purchases/README.md) does). No answer within
  `timeout_s` fails the turn.
- A **function** calls its `tool` with `args`, by default `{"text": "{last.text}"}`;
  what the tool returns is the turn.
- An **agent** sends the turn to a wactorz actor by name, and its reply is the turn. Which
  actors a flow may ask is the deployment's to say.

A model reads the conversation so far, each turn under its speaker's name, but not the tool
calls behind a turn: what a later turn should know of a tool's result has to be in the
reply, or in the context.

Any of them can store its turn in the conversation's context with `writes` (see
[Context](#context-and-templates)).

## Models

```json
"models": {
  "default": { "provider": "system" },
  "fast": {
    "provider": "anthropic",
    "model": "claude-haiku-5-5",
    "params": { "temperature": 0 }
  }
}
```

`system` is the model wactorz's settings name (`LLM_PROVIDER`, `LLM_MODEL`): the flow does
not say which, so the same flow runs on whatever its deployment uses. The model with the
id `default` is the one used where none is named. Other providers are `anthropic`,
`openai`, `gemini`, `nim` and `ollama`, each with its `model`. Keys and endpoints are
never in the flow: they come from wactorz's environment. On a flow runner, models other
than the system's must be allowed by the deployment.

## Conversations and routing

A conversation starts with `start.speaker` taking a turn on `start.message`. After each
turn, the next speaker is found, in order:

1. a handoff, or finishing, that the speaker chose (see [Handoffs](#handoffs));
2. the highest-`priority` transition whose `when` holds: its `set` is applied to the
   context, then its `then` decides;
3. the conversation's `default`;
4. otherwise the conversation ends.

It also ends at `max_turns` (10 unless said) or after `timeout_s`. Those ends are
successes; a turn that fails, or a `terminate` with `"outcome": "failure"`, is not. Where
running out of turns means that the work was not done (a loop that goes on until something is
right), say `"max_turns_outcome": "failure"`: the run then fails with the reason `max_turns`.

A model reads what others said under their names (`supervisor: approve`). A line that only
looks so, typed by someone else, is marked as quoted (`> supervisor: approve`). It is still up
to the model: to act on an approval, use a transition that is `from` who gives it.

**Conditions** (`when`): `always`; `from` a participant; `tool_called`; `text_contains` or
`text_equals` (not case-sensitive unless `case_sensitive`; `text_equals` leaves out the
spaces and punctuation around the text); `context_equals` a value; and `all`, `any` or
`not` of others.

**Targets** (`then`, `default`):

| Target | Next |
| --- | --- |
| `participant` | that participant |
| `round_robin` | the next in the conversation's list |
| `stay` | the same speaker again |
| `initiator` | the conversation's first speaker |
| `choose` | one `among` some, picked `by` a model, a participant, or at random |
| `conversation` | a sub-conversation, given `message`; then `return_to` |
| `terminate` | none: the conversation ends, with a `reason` and an `outcome` |

A sub-conversation runs to its end and its result comes back: `writes` stores it in the
caller's context, and `return_to` (another target) says who goes on. Sub-conversations
nest: see the [reflection example](../examples/reflection/README.md).

### Handoffs

An `llm` or `human` participant with `handoffs` may choose the next speaker itself:

```json
"triage": {
  "kind": "llm",
  "name": "triage",
  "prompt": "Hand billing questions to billing and technical problems to tech.",
  "handoffs": { "to": ["billing", "tech"] }
}
```

A model is offered a tool for it; with `"finish": true`, also one that ends the
conversation. A handoff wins over the transitions.

## Context and templates

Each conversation has a context: a JSON object, starting as its `context`, changed by a
transition's `set` and by a participant's or sub-conversation's `writes`. A participant
with a `response_schema` replies with an object matching it, so its fields can be read and
routed on:

```json
"routing": {
  "transitions": [
    {
      "id": "urgent",
      "when": { "kind": "context_equals", "key": "triage.urgent", "value": true },
      "then": { "kind": "participant", "participant": "oncall" }
    }
  ]
}
```

### Where a context key comes from

A key is in a conversation's context when one of these puts it there, and the flow is
checked for it: a template or a condition that reads a key nothing puts there is an error
when the flow loads, and so is a field that what puts it there does not have.

| What | When | Holds |
| --- | --- | --- |
| the conversation's `context` | as it starts | the value written |
| a participant's `writes` | after each of its turns, before the turn is routed | its turn: a structured reply or what its tool returned, else the text |
| a transition's `set` | when the transition is taken, before its `then` | each value, a template rendered then |
| a conversation target's `writes` | when the called conversation ends | that conversation's result |

`writes` and `set` name keys at the top of the context (no dots); a later one replaces the
key's value. Reading goes deeper: `{context.route.to}`, or `"key": "route.to"` in a
`context_equals`, which does not hold while the key is not there. Write the keys a
conversation routes on into its `context` with a first value, so that the first turns can be
routed too, and their fields are known before anything is written.

Each conversation has a context of its own. A called conversation starts from its own
`context`, not its caller's: what it needs goes in the `message` it is given, which is
rendered in the caller. A conversation in a sequence also starts afresh; it reads what the
one before ended with as `{previous.result}`, or any earlier one's as `{results.<id>}`.

Prompts, messages and outputs are templates. A `{name}` is replaced by its value; anything
else in braces is left as it is, so JSON in a prompt is safe:

| Name | Is |
| --- | --- |
| `{input.<field>}` | the run's input |
| `{context.<key>}` | the conversation's context (fields with dots: `{context.triage.urgent}`) |
| `{last.text}`, `{last.speaker}` | the last turn |
| `{result}` | the conversation's result (in `agent.output`: the last one's) |
| `{results.<conversation>}` | a finished conversation's result |
| `{previous.result}` | the result of the conversation before, in a sequence |

A name the flow cannot have is an error when it loads, not a blank at run time. A word in
braces that is meant as text takes a space inside them: `{ name }`, `\frac{ a }{ b }`. A template
that is only one name keeps the value's type: `"{input.id}"` stays a number.

## Results

A conversation's `result` is the `last` turn, a given `participant`'s last turn, or a
`summary` a model writes from the conversation, with its own `prompt`. A turn's value is
its text, or the object of a structured reply, or what a tool returned.

## The flow as an agent

```json
"agent": {
  "name": "draft-review",
  "subscribes": "drafts/new",
  "publishes": "drafts/reviewed",
  "input_schema": {
    "type": "object",
    "required": ["text"],
    "properties": { "text": { "type": "string" } }
  },
  "entry": "review",
  "then": ["polish"],
  "output": { "text": "{result}" },
  "concurrency": 2
}
```

- `entry` is the first conversation; `then`, more run after it in order, each seeing
  `{previous.result}`. A failure stops the sequence.
- `input_schema` checks a run's input before it starts; `output` is a template object,
  `{"result": "{result}"}` by default (`output_schema` can check it).
- On wactorz, `subscribes` names the topics whose messages start runs, and `publishes` where
  each run's output goes (one topic, with no `+` or `#`). No two of them may take in the
  same message, nor any of them what the flow publishes. `concurrency` is how many runs go
  at once, whatever started them: the others wait, so a flow that asks an agent which asks
  it back needs 2 or more. `max_run_turns` caps a run's turns over all its conversations.
- `schedule` (`interval`, `daily`, `weekly`, `once`, `cron`) starts runs on a timer, with
  `schedule_input` as each run's input, once the flow is
  [on wactorz](running.md#on-a-schedule).
- `requires.packages` are installed with an exported agent.
- A `$ref` in any of a flow's schemas names a place in that schema (`#/$defs/order`), never an
  address or a file. A flow runner also refuses a schema with a regex, with `unevaluatedItems` or
  `unevaluatedProperties`, or one that contains itself.

`waldiez validate` says whether a flow loads, and everything it would refuse, with where:

```sh
waldiez validate examples/reflection/reflection.waldiez
```
