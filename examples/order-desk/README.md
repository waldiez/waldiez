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

So is starting a return. The model says which order (`RETURN TR29384`), and a step of the flow
starts it, given who signed in (`{context.login.username}`) and the returns of this visit
(`{context.handled}`): no model can start one for somebody else, or start one twice.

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
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[order-desk.waldiez](order-desk.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the tools' code, [tools.py](tools.py), beside the flow. The name typed
here names the file, `order-desk.waldiez`, and is the flow's id. The name people read is
set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *order-desk* in **New flow's name**, and press **New**.
- Set **Name** to `Order desk`.
- Set **Description** to:

> A shop's desk where agents hand a customer to one another: triage, sign-in, orders and
> returns, each with its own job.

- Add `example`, `handoffs` and `tools` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. Two tools, from the shop's records

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `sign_in`, which looks a customer up, and
`start_return`, which starts a return. Code runs where the flow is exported or run with
`waldiez run`; the flow runner refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `sign_in`.
- Set **Function** to `tools:sign_in`.
- Press **+ Python function**.
- Set **Id** to `start_return`.
- Set **Function** to `tools:start_return`.

### 4. The desk, and triage first

The desk starts with triage. Its context starts with which `desk` spoke last, so that
the customer's answer goes back to it; the `login`, as the sign-in fills it in; and the
returns `handled` on this visit.

- Press **+ Conversation**.
- Set **Name** to `Desk`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "desk": "triage",
  "login": {
    "ok": false,
    "username": "",
    "name": "",
    "orders": []
  },
  "handled": "none yet"
}
```

- Select **llm-1** in the Library.
- Set **Name** to `Triage`.
- Set **Description** to `Greets the customer and finds out what they need.`
- Set **Prompt** to:

> You are the first contact at a shop's order desk. Anything about an order or a return needs
> the customer signed in: hand them to identity at once, without asking for details. Otherwise
> answer in one or two sentences, and ask how you can help.

![The desk, and triage first](walkthrough/04.webp)

### 5. Identity, and a sign-in that is a tool

Identity asks who the customer is. The sign-in is a `function` participant: its turn
calls `sign_in` with what the customer said, and keeps what it returns as `login`.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `Identity`.
- Set **Description** to `Asks who the customer is.`
- Set **Prompt** to:

> You sign customers in at a shop's order desk. Ask for their username, in one friendly
> sentence, and for nothing else. When a sign-in has failed, say the username was not found and
> ask again.

- Select **Desk** in the Library.
- Press **+ function**.
- Set **Name** to `Sign-in`.
- Set **Description** to `Looks the username up.`
- Set **With** to `{"said": "{last.text}"}`.
- Set **Keeps its answer as** to `login`.

### 6. Orders and returns

Orders and returns read the customer's login. Returns has the tool that starts one.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `Orders`.
- Set **Description** to `Says where orders are.`
- Set **Prompt** to:

> You handle orders at a shop's desk. The customer is {context.login.name} (username
> {context.login.username}), signed in. Their orders: {context.login.orders}
>
> Answer what the customer asked, from those orders only, in one or two sentences, and ask if
> there is anything else. When they want to return something, hand them to returns. When they
> need nothing more, finish, with a short goodbye.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `Returns`.
- Set **Description** to `Starts returns.`
- Set **Prompt** to:

> You handle returns at a shop's desk. The customer is {context.login.name} (username
> {context.login.username}), signed in. Their orders: {context.login.orders}  
> Returns handled on this visit, not to be started again: {context.handled}
>
> Find out which order they want to return, if they have not said; then reply with RETURN and
> its number, and nothing else, as in RETURN TR10000: the shop starts it, and tells them. Answer
> anything else about their orders from the ones above. When they need nothing more, finish,
> with a short goodbye.

- Select **Desk** in the Library.
- Press **+ function**.
- Set **Name** to `Start return`.
- Set **Description** to:

> Starts the return, once per order, of the signed-in customer's own.

- Set **Calls** to *start_return*.
- Set **With** to:

```json
{"username": "{context.login.username}", "said": "{last.text}", "handled": "{context.handled}"}
```

- Select **Desk** in the Library.
- Press **+ human**.
- Set **Name** to `Customer`.
- Set **Description** to `The customer.`
- Set **Asks** to `{last.text}`.

### 7. Handoffs: who may pass the turn to whom

A handoff lets a model pass the turn itself, by a tool call the engine offers it: triage
to identity, at once, for anything about an order; orders to returns. Orders and returns
may also finish the conversation, when the customer is done. The routing below decides
everything else.

- Select **Triage** in the Library.
- Set **Add one to pass to** to *Identity*.
- Select **Orders** in the Library.
- Set **Add one to pass to** to *Returns*.
- Tick **Can finish the conversation**.
- Select **Returns** in the Library.
- Tick **Can finish the conversation**.

![Handoffs: who may pass the turn to whom](walkthrough/07.webp)

### 8. After the customer

Transitions are tried in their order, and the first that holds wins. After the customer:
"bye" ends it; at identity, the sign-in checks what they said; otherwise their answer goes
back to the desk that spoke last, `desk` in the context.

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `bye`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Customer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `bye`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the customer left`.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `check`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Customer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `desk`.
- Under **Condition 2**, set **Value** to `identity`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Sign-in*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `signed-in`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Sign-in*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `login.ok`.
- Under **Condition 2**, set **Value** to `true`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Orders*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `not-found`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Sign-in*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Identity*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `back-to-orders`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Customer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `desk`.
- Under **Condition 2**, set **Value** to `orders`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Orders*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `back-to-returns`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Customer*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `desk`.
- Under **Condition 2**, set **Value** to `returns`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Returns*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `back-to-triage`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Customer*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Triage*.

![After the customer](walkthrough/08.webp)

### 9. Each desk speaks to the customer

After each desk, the customer, with **Sets** noting which desk spoke. When returns
names an order to return, *Start return* starts it, and what it answers is added to the
returns `handled`, which it is given the next time: so none is started twice.

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `triage-speaks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Triage*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Customer*.
- Set **Sets** to:

```json
{
  "desk": "triage"
}
```

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `identity-speaks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Identity*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Customer*.
- Set **Sets** to:

```json
{
  "desk": "identity"
}
```

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `orders-speaks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Orders*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Customer*.
- Set **Sets** to:

```json
{
  "desk": "orders"
}
```

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `return-asked`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Returns*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Text** to `RETURN TR`.
- Under **Condition 2**, tick **Match case**.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Start return*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `return-handled`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Start return*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Customer*.
- Set **Sets** to:

```json
{
  "desk": "returns",
  "handled": "{context.handled}\n{last.text}"
}
```

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `returns-speaks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Returns*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Customer*.
- Set **Sets** to:

```json
{
  "desk": "returns"
}
```

### 10. A log of the visit

Every turn is routed, or handed off, so *otherwise* the conversation ends. The result is a
summary for the shop's log, which the run gives as `log`.

- Select **Desk** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a summary by a model*.
- Set **Summary prompt** to:

> Sum up this visit to the order desk for the shop's log, in one or two sentences: who came,
> about which order, and what was done.

- Set **Most turns** to `30`.
- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": [
    "text"
  ],
  "properties": {
    "text": {
      "type": "string",
      "description": "What the customer comes with."
    }
  },
  "examples": [
    {
      "text": "Hi, where is my mattress? And I'd like to return the bed frame."
    }
  ]
}
```

- Set **Output** to `{"log": "{result}"}`.

<!-- walkthrough: end -->
