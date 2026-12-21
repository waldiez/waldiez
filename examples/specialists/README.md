# Ask a specialist

Four specialists (technology, finance, health, general) behind one router. It reads each
question, passes it to the right one, and asks what you mean when it could be for several:
"tell me about benefits" may be about a job, a diet or a state allowance.

![Ask a specialist, drawn in the editor](canvas-light.webp)

Shows: routing on a field of a model's reply (`response_schema` with an `enum`, `writes`,
`context_equals`), asking back when there is no good choice, and routing that remembers:
the router's prompt reads where the last question went (`{context.route.to}`), so "and if I
leave after a year?" goes back to finance.

The router never answers; it writes the question out in full, and the specialist's prompt is
given that (`{context.route.question}`), not "and that one?". To add a specialist, add a
participant, its name to the `enum` and the router's prompt, and a transition to it.

Two other ways to pick who speaks: the model names one with no reply of its own (`choose`,
in [Planning a report](../planning/README.md)), or each agent hands over to the next
(`handoffs`, in [Order desk](../order-desk/README.md)).

## Run it

From the repository's root:

```sh
waldiez run examples/specialists/specialists.waldiez \
  -i "Can you tell me about benefits? I want to make the right decision."
waldiez edit examples/specialists/specialists.waldiez
```

Say "bye" to end it; the result lists what was asked and who answered. Without `-i`, the run
asks for its input. It takes a real model: `--llm fake` cannot reply with fields, so the run
ends at the first turn. The answers are a model's, from memory: for money or health, check
them.
[specialists.ipynb](specialists.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[specialists.waldiez](specialists.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In an empty folder, start the editor: `waldiez edit .`. Then, step by step:

### 1. Start a flow

The name typed here names the file, `specialists.waldiez`, and is the flow's id. The
name people read is set in the inspector, where the new flow is selected, with
what it does, and tags to find it by.

- Type *specialists* in **New flow's name**, and press **New**.
- Set **Name** to `Ask a specialist`.
- Set **Description** to:

> A router reads each question, asks back when it is not clear, and passes it to the specialist
> for it.

- Add `example`, `routing` and `human` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. A router whose reply has fields

The desk starts with the router, which reads each question and says who answers it. Its
reply is an object, as its reply schema says: `to`, one of five words; the `question` in
full; and what to `ask` back when it is unclear. A reply that does not match is asked for
again. It is kept as `route` in the context, for the routing and the specialists to read.
The context starts with `route` as before any question, and with `say`, what the person is
shown next.

- Press **+ Conversation**.
- Set **Name** to `Desk`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "say": "",
  "route": {
    "to": "nobody yet",
    "question": "",
    "ask": ""
  }
}
```

- Select **llm-1** in the Library.
- Set **Name** to `Router`.
- Set **Description** to `Picks who answers, or asks what is meant.`
- Set **Prompt** to:

> You pass a person's questions to the specialist for each:  
> \- technology: computers, software, programming, devices, the internet  
> \- finance: money, budgets, banking, investments, taxes, pay and benefits at work  
> \- health: the body, illness, medicine, fitness, food  
> \- general: anything else, and what spans several of the others
>
> Never answer yourself. For what the person has just said, fill in:  
> \- to: the specialist; or "unclear" when the question could belong to different ones, and what
> was said before does not settle it;  
> \- question: the question in full, so that it is understood alone, with what it refers to from
> before; empty when unclear;  
> \- ask: when unclear, one short question that would settle it, naming what it could mean; else
> empty.
>
> A follow-up goes to the specialist of what it follows, unless its subject is another's. The
> last question went to: {context.route.to}.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": [
    "to",
    "question",
    "ask"
  ],
  "properties": {
    "to": {
      "type": "string",
      "enum": [
        "technology",
        "finance",
        "health",
        "general",
        "unclear"
      ],
      "description": "Who answers."
    },
    "question": {
      "type": "string",
      "description": "The question in full, or empty."
    },
    "ask": {
      "type": "string",
      "description": "What to ask back, or empty."
    }
  },
  "additionalProperties": false
}
```

- Set **Keeps its answer as** to `route`.

![A router whose reply has fields](walkthrough/03.webp)

### 4. Four specialists

Each answers the question as the router put it, `{context.route.question}`, and reads
what was said before for what the person has told them.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `Technology`.
- Set **Description** to:

> Answers on computers, software, programming, devices, the internet.

- Set **Prompt** to:

> You are the specialist for computers, software, programming, devices, the internet. Answer
> this question, and only it: {context.route.question}
>
> Use what was said before for what the person has already told you. Be clear and brief, in
> three short paragraphs at most. Give steps to follow or a short piece of code when that helps.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `Finance`.
- Set **Description** to:

> Answers on money, budgets, banking, investments, taxes, pay and benefits at work.

- Set **Prompt** to:

> You are the specialist for money, budgets, banking, investments, taxes, pay and benefits at
> work. Answer this question, and only it: {context.route.question}
>
> Use what was said before for what the person has already told you. Be clear and brief, in
> three short paragraphs at most. Show the risks beside the gains, and recommend no product. Say
> what depends on the country.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `Health`.
- Set **Description** to `Answers on the body, illness, medicine, fitness, food.`
- Set **Prompt** to:

> You are the specialist for the body, illness, medicine, fitness, food. Answer this question,
> and only it: {context.route.question}
>
> Use what was said before for what the person has already told you. Be clear and brief, in
> three short paragraphs at most. Give general information, not a diagnosis, and say when to see
> a doctor.

- Select **Desk** in the Library.
- Press **+ llm**.
- Set **Name** to `General`.
- Set **Description** to:

> Answers on anything else, and what spans several of the others.

- Set **Prompt** to:

> You are the specialist for anything else, and what spans several of the others. Answer this
> question, and only it: {context.route.question}
>
> Use what was said before for what the person has already told you. Be clear and brief, in
> three short paragraphs at most. Bring the sides of the question together.

### 5. You, shown what to say

The person is shown `{context.say}`: what the routing puts there before their turn, an
answer or a question back.

- Select **Desk** in the Library.
- Press **+ human**.
- Set **Name** to `You`.
- Set **Description** to `Asks the questions.`
- Set **Asks** to `{context.say}`.

### 6. The router's pick, as routing

After the router, its reply decides: `route.to` names the specialist who speaks next. A
model's pick is read from its reply, not trusted to hand over by itself.

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `to-technology`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Router*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `route.to`.
- Under **Condition 2**, set **Value** to `technology`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Technology*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `to-finance`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Router*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `route.to`.
- Under **Condition 2**, set **Value** to `finance`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Finance*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `to-health`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Router*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `route.to`.
- Under **Condition 2**, set **Value** to `health`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Health*.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `to-general`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Router*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `route.to`.
- Under **Condition 2**, set **Value** to `general`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *General*.

![The router's pick, as routing](walkthrough/06.webp)

### 7. Or a question back

When the router names nobody, it is unclear: a transition's **Sets** puts what to ask
into `say` as it is taken, and the person is asked it. Tried after the four, it holds only
when none of them did.

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `unclear`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Router*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *You*.
- Set **Sets** to `{"say": "{context.route.ask}"}`.

![Or a question back](walkthrough/07.webp)

### 8. The person's turn

After the person: the end when they said just "bye", else the router again.

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `bye`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *You*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `bye`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `no more questions`.
- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `asks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *You*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Router*.

### 9. After an answer, the person again

After any of the four answers, the person is shown it, and asked for more.

- Select **Desk** in the Library.
- Press **+ transition**.
- Set **Id** to `answered`.
- Under **When**, set **Kind** to *any of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Technology*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *by*.
- Under **Condition 2**, set **Participant** to *Finance*.
- Under **When**, press **+ condition**.
- Under **Condition 3**, set **Kind** to *by*.
- Under **Condition 3**, set **Participant** to *Health*.
- Under **When**, press **+ condition**.
- Under **Condition 4**, set **Kind** to *by*.
- Under **Condition 4**, set **Participant** to *General*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *You*.
- Set **Sets** to:

```json
{"say": "{last.text}\n\nAsk something else, or say \"bye\"."}
```

### 10. What the run gives back

Every turn is routed by a transition, so *otherwise* the conversation ends. Forty turns
at most; the run's output is a model's summary of what was asked and answered.

- Select **Desk** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a summary by a model*.
- Set **Summary prompt** to:

> List the questions asked, one line for each: the question in a few words, who answered it
> (technology, finance, health or general), and the answer in one sentence. Only the list.

- Set **Most turns** to `40`.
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
      "description": "Your question."
    }
  },
  "examples": [
    {
      "text": "Can you tell me about benefits? I want to make the right decision."
    }
  ]
}
```

- Set **Output** to `{"text": "{result}"}`.

<!-- walkthrough: end -->
