# Patterns

Every pattern is made of the same few things: conversations, transitions and their targets
(see [Flows](flows.md)). Nothing is hidden behind a pattern type: the editor's Library
places each as plain participants, a conversation and its routing, which then edit like
anything else. Each has an example that uses it.

## Chat

![An assistant and a person take turns; the person saying bye, quit or exit ends it](assets/patterns/chat.svg)

An assistant answers what the run is given; then a person and the assistant take turns,
until the person says bye, quit or exit.

```json
"routing": {
  "transitions": [
    {
      "id": "bye",
      "when": { "kind": "all", "of": [
        { "kind": "from", "participant": "you" },
        { "kind": "any", "of": [{ "kind": "text_equals", "text": "bye" }, …] }
      ] },
      "then": { "kind": "terminate", "reason": "bye" }
    }
  ],
  "default": { "kind": "round_robin" }
}
```

Example: [standup comedians](https://github.com/waldiez/waldiez/tree/main/examples/standup-comedians/),
two models instead of a model and a person, ending on "I gotta go".

## Group chat

![Three participants take turns in order, 1, 2, 3, then 1 again](assets/patterns/group-chat.svg)

Three or more participants take turns in the order they are listed, until `max_turns`, or
until a transition ends it (for instance, once a given participant has spoken).

```json
"routing": { "default": { "kind": "round_robin" } },
"max_turns": 6
```

Example: [travel planning](https://github.com/waldiez/waldiez/tree/main/examples/travel-planning/):
a planner, a local guide and a language expert, then a summary agent, whose turn ends it.

## Reflection loop

![A writer and a critic alternate; the critic's APPROVED ends it](assets/patterns/reflection.svg)

A writer and a critic go back and forth until the critic approves. The writer's last turn
is the result.

```json
"routing": {
  "transitions": [
    {
      "id": "approved",
      "when": { "kind": "all", "of": [
        { "kind": "from", "participant": "critic" },
        { "kind": "text_contains", "text": "APPROVED" }
      ] },
      "then": { "kind": "terminate", "reason": "approved" }
    }
  ],
  "default": { "kind": "round_robin" }
},
"result": { "from": "participant", "participant": "writer" }
```

Example: [reflection](https://github.com/waldiez/waldiez/tree/main/examples/reflection/), where
each draft is also reviewed by a smaller conversation of reviewers (see Nested chat).

## Handoffs

![A triage hands the turn to billing or tech, who each may finish](assets/patterns/handoffs.svg)

The speaker decides who goes next, among those it may hand to, or finishes. A model is
offered a tool for each; a person, an option. A handoff wins over the transitions; the
`default`, for when nobody handed off or finished, can end the conversation as a failure
(`"outcome": "failure"`).

```json
"triage": { "kind": "llm", …, "handoffs": { "to": ["billing", "tech"] } },
"billing": { "kind": "llm", …, "handoffs": { "finish": true } }
```

Example: the support desk in the repository's tests,
[`tests/flows/support.waldiez`](https://github.com/waldiez/waldiez/blob/main/tests/flows/support.waldiez):
a triage, billing and tech, and a supervisor (a person) approving large refunds.

## Nested chat

![A lead's turn calls a sub-conversation, whose result comes back to it](assets/patterns/nested.svg)

A turn calls a whole other conversation; its result comes back and the outer one goes on.
`message` starts the sub-conversation, `writes` keeps its result in the caller's context,
and `return_to` says who speaks next. In the editor's pattern, a lead asks the smaller
conversation when it writes ASK.

```json
"then": {
  "kind": "conversation",
  "conversation": "ask",
  "message": "{last.text}",
  "writes": "answer",
  "return_to": { "kind": "participant", "participant": "lead" }
}
```

Examples: [reflection](https://github.com/waldiez/waldiez/tree/main/examples/reflection/),
and [redundant](https://github.com/waldiez/waldiez/tree/main/examples/redundant/), which chains
three sub-conversations with `return_to`, one approach each, then keeps the best.

## Model picks the speaker

![A dispatcher's turn goes to a choice, which picks one of two experts](assets/patterns/choose.svg)

A model reads each candidate's `description` and picks who answers. `by` can also be a
participant (a coordinator, or a person picking from a list) or `random`.

```json
"then": {
  "kind": "choose",
  "among": ["billing", "tech"],
  "by": { "model": "fast" }
}
```

Example: [planning a report](https://github.com/waldiez/waldiez/tree/main/examples/planning/),
where a model picks the researcher or the writer, after a person approves the plan.

## Sequence

![Three conversations, research, draft and review, run one after another](assets/patterns/sequence.svg)

Conversations run one after another: the flow's `agent.entry`, then `agent.then` in order.
Each is given what the one before ended with (`{previous.result}`), and any finished one's
result is `{results.<conversation>}`. A failure stops the sequence.

```json
"agent": {
  "name": "report",
  "entry": "research",
  "then": ["draft", "review"]
}
```

Examples: [customer on-boarding](https://github.com/waldiez/waldiez/tree/main/examples/onboarding/)
(three conversations with a person), and
[AutoDefense](https://github.com/waldiez/waldiez/tree/main/examples/autodefense/), whose last
step reads the first two.
