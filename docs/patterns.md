# Patterns

Every pattern below is made of the same few things: conversations, transitions and their
targets (see [Flows](flows.md)). The editor's Library places each as a starting point;
each has an example that uses it.

## Chat

An assistant answers what the run is given; then a person and the assistant take turns,
until the person says bye, quit or exit.

- Two participants, round robin as the `default`.
- A transition `from` the person, with `text_equals` "bye" (or quit, or exit), to
  `terminate`.

Example: [standup comedians](https://github.com/waldiez/waldiez/tree/main/examples/standup-comedians/),
two models instead of a model and a person, ending on "I gotta go".

## Group chat

Three or more participants taking turns in order: round robin, ending at `max_turns` or
when a given participant has spoken.

Example: [travel planning](https://github.com/waldiez/waldiez/tree/main/examples/travel-planning/):
a planner, a local guide and a language expert, then a summary agent, whose turn ends it.

## Reflection loop

A writer and a critic, back and forth, until the critic says APPROVED: round robin, and a
transition `from` the critic `text_contains` APPROVED, to `terminate`. The writer's turn
is the `result` (`from: participant`).

Example: [reflection](https://github.com/waldiez/waldiez/tree/main/examples/reflection/), where
each draft is also reviewed by a smaller conversation of reviewers (see Nested chat).

## Handoffs

A triage passes the turn to one of the specialists, who finish it. The triage has
`handoffs.to` the specialists; each specialist has `handoffs.finish`. A model hands off
or finishes by calling a tool it is offered for it; a person, by picking an option.
The `default` (when nobody handed off or finished) can end the conversation as a
failure: `"outcome": "failure"`.

Example: the support desk in the repository's tests,
[`tests/flows/support.waldiez`](https://github.com/waldiez/waldiez/blob/main/tests/flows/support.waldiez):
a triage, billing and tech, and a supervisor (a person) approving large refunds.

## Nested chat

A participant's turn calls a smaller conversation, and goes on with what it says. A
transition's `then` is a `conversation` target: its `message` starts the sub-conversation,
its `writes` stores the sub-conversation's result in the caller's context, and its
`return_to` says who speaks next. In the editor's pattern, a lead asks the smaller
conversation when it writes ASK.

Examples: [reflection](https://github.com/waldiez/waldiez/tree/main/examples/reflection/),
and [redundant](https://github.com/waldiez/waldiez/tree/main/examples/redundant/), which chains
three sub-conversations with `return_to`, one approach each, then keeps the best.

## Model picks the speaker

A dispatcher's turn is followed by whichever expert a model picks: a `choose` target,
`among` the experts, `by` a model, which reads each one's `description`. `by` can also be
a participant (a coordinator, or a person picking from a list) or `random`.

Example: [planning a report](https://github.com/waldiez/waldiez/tree/main/examples/planning/),
where a model picks the researcher or the writer, after a person approves the plan.

## Sequence

Conversations run one after the other: the flow's `agent.entry`, then `agent.then` in
order. Each is given what the one before ended with (`{previous.result}`), and any
finished one's result is `{results.<conversation>}`. A failure stops the sequence.

Examples: [customer on-boarding](https://github.com/waldiez/waldiez/tree/main/examples/onboarding/)
(three conversations with a person), and
[AutoDefense](https://github.com/waldiez/waldiez/tree/main/examples/autodefense/), whose last
step reads the first two.
