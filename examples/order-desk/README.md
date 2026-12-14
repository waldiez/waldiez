# Order desk

A shop's desk where agents hand a customer to one another, each with a job of its own.
Triage greets them; identity asks who they are; orders says where their orders are; returns
starts a return. The visit ends when one of those two says goodbye, or when the customer
says "bye", and is summed up for the shop's log.

![Order desk, drawn in the editor](canvas-light.webp)

Shows: handoffs (`handoffs`, the dotted lines), a person answering in between, the agent they
are talking to kept in the context (`set`) so their answer goes back to it, a `summary` as
the result, and tools of its own ([tools.py](tools.py)).

Signing in is a step of the routing, not a tool a model may forget: orders is reached only
once the username is found, and is told that customer's orders and no others. The shop is
made up, and a username is all it asks: a real one needs more.

A model sees what was said before, not the tools it called. So a transition on the call
(`tool_called`) keeps what returns told the customer in the context, its prompt reads it
(`{context.handled}`), and no return is started twice.

## Run it

From the repository's root:

```sh
waldiez run examples/order-desk/order-desk.waldiez \
  -i "Hi, where is my mattress? And I'd like to return the bed frame."
waldiez edit examples/order-desk/order-desk.waldiez
```

You are the customer: sign in as `jane` or `john`. Without `-i`, the run asks for its input.
`--llm fake` tries it with no model or key (say "bye" to end it).
[order-desk.ipynb](order-desk.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[order-desk.waldiez](order-desk.waldiez) is the flow.
