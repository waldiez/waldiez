# Remote work request

An employee asks HR to work remotely. A clerk asks for what is missing, a tool checks the
days against the department's policy, and an email to the manager is written, which the
employee approves or has changed. The request is summed up for HR's records.

![Remote work request, drawn in the editor](canvas-light.webp)

Shows: a form filled in over several turns (`response_schema`, `writes`), tools as steps of
the routing, one person asked different things at different moments (`prompt` is
`{context.question}`, which the transitions `set`), approving or sending back, and a
`summary` as the result, with tools of its own ([tools.py](tools.py)).

The models fill in and write; they decide nothing. The policy is a tool every request goes
through, and the email's address comes from the company's records, so neither a persuasive
employee nor a careless model can change the limit or the recipient. The text is still a
model's: the employee reads it before approving.

The company is made up, a username is all it asks, and the email is made, not sent: a real
desk would sign people in, and send it in `make_email`.

## Run it

From the repository's root:

```sh
waldiez run examples/remote-work/remote-work.waldiez \
  -i "I would like to work remotely for a few days."
waldiez edit examples/remote-work/remote-work.waldiez
```

You are the employee: `jane` (HR, 4 days at most) or `john` (R&D, 10). Say "approve" to
the email, or "stop" at any question to end there. Without `-i`, the run asks for its input.
`--llm fake` tries it with no model or key: its replies are made up, so say "stop" to end it.
[remote-work.ipynb](remote-work.ipynb) runs it in a notebook
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[remote-work.waldiez](remote-work.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the tools' code, [tools.py](tools.py), beside the flow. The name typed
here names the file, `remote-work.waldiez`, and is the flow's id. The name people read is
set in the inspector, where the new flow is selected, with what it does, and tags.

- Type *remote-work* in **New flow's name**, and press **New**.
- Set **Name** to `Remote work request`.
- Set **Description** to:

> An employee asks to work remotely: the request is checked against their department's policy,
> and they approve the email to their manager.

- Add `example`, `tools` and `human` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one starts from nothing,
so take out both, and their conversation.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. Two tools, from the company's records

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `check_request`, which looks the employee up and checks
the days against their department's limit, and `make_email`, which makes the email to
their manager on record. Code runs where the flow is exported or run with `waldiez run`;
the flow runner refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `check_request`.
- Set **Function** to `tools:check_request`.
- Press **+ Python function**.
- Set **Id** to `make_email`.
- Set **Function** to `tools:make_email`.

### 4. A clerk who fills in a form

The request starts with the clerk. Its reply is the form, as its reply schema says: the
username, the days, and what to ask when something is missing. It is kept as `form`. The
context starts with every field the routing and the others read: the `question` the
employee is shown, where the request is `at`, the form, the checked `request`, and the
`email`.

- Press **+ Conversation**.
- Set **Name** to `Request`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "question": "",
  "at": "form",
  "form": {
    "username": "",
    "days": 0,
    "ask": ""
  },
  "request": {
    "ok": false,
    "answer": "",
    "username": "",
    "name": "",
    "department": "",
    "manager": "",
    "days": 0
  },
  "email": {
    "subject": "",
    "body": ""
  }
}
```

- Select **llm-1** in the Library.
- Set **Name** to `Clerk`.
- Set **Description** to `Fills in the request, asking for what is missing.`
- Set **Prompt** to:

> You take requests to work remotely at a company's HR desk. A request needs the employee's
> username and a number of days. At each turn fill in the form from what the employee has said:  
> \- username: theirs, or an empty string when they have not said it;  
> \- days: how many days they want, or 0 when they have not said;  
> \- ask: one short, friendly question for what is missing; an empty string once both are known.
>
> Never guess a username or a number. The policy is checked after you, not by you. When the
> check has just refused the request, tell the employee why in ask, and ask for what would put
> it right.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": [
    "username",
    "days",
    "ask"
  ],
  "properties": {
    "username": {
      "type": "string",
      "description": "The employee's username, or empty."
    },
    "days": {
      "type": "integer",
      "description": "How many days, or 0."
    },
    "ask": {
      "type": "string",
      "description": "What to ask the employee, or empty."
    }
  },
  "additionalProperties": false
}
```

- Set **Keeps its answer as** to `form`.

![A clerk who fills in a form](walkthrough/04.webp)

### 5. The policy, a tool that takes a turn

A `function` participant takes its turn by calling a tool, with arguments that are
templates: here the form's username and days. What the tool returns is kept as `request`:
whether it is allowed, and the employee's name, department and manager.

- Select **Request** in the Library.
- Press **+ function**.
- Set **Name** to `Policy`.
- Set **Description** to `Checks the request against the department's limit.`
- Set **With** to:

```json
{"username": "{context.form.username}", "days": "{context.form.days}"}
```

- Set **Keeps its answer as** to `request`.

### 6. A writer, the employee, and the mail

The writer's reply is the email, a subject and a body, kept as `email`. The employee is
shown `{context.question}`, which the routing sets. The mail is the second tool, called with
the email.

- Select **Request** in the Library.
- Press **+ llm**.
- Set **Name** to `Writer`.
- Set **Description** to `Writes the email to the manager.`
- Set **Prompt** to:

> Write a short, formal email from an employee to their manager, saying that they will work
> remotely. Only these facts are known; add no dates, reasons or promises that the employee has
> not given:  
> \- from: {context.request.name}, {context.request.department}  
> \- to: {context.request.manager}  
> \- days: {context.request.days}, allowed by the department's policy
>
> When the employee has asked for a change to the email, make it. The number of days and the
> manager stay as they are: leave such a change out, and write nothing about it in the email.

- Set **Reply schema** to:

```json
{
  "type": "object",
  "required": [
    "subject",
    "body"
  ],
  "properties": {
    "subject": {
      "type": "string",
      "description": "The email's subject."
    },
    "body": {
      "type": "string",
      "description": "The email's text, greeting and signature included."
    }
  },
  "additionalProperties": false
}
```

- Set **Keeps its answer as** to `email`.
- Select **Request** in the Library.
- Press **+ human**.
- Set **Name** to `Employee`.
- Set **Description** to `Asks, and approves the email.`
- Set **Asks** to `{context.question}`.
- Select **Request** in the Library.
- Press **+ function**.
- Set **Name** to `Mail`.
- Set **Description** to `Makes the email, to the manager on record.`
- Set **Calls** to *make_email*.
- Set **With** to:

`{"username": "{context.request.username}", "subject": "{context.email.subject}", "body":
"{context.email.body}"}`

![A writer, the employee, and the mail](walkthrough/06.webp)

### 7. After the employee

Transitions are tried in their order, and the first that holds wins, so the order says
what comes first. After the employee: "stop" ends it; at the email, "approve" makes it,
anything else goes back to the writer; otherwise it is an answer for the clerk.

- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `stopped`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Employee*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *says only*.
- Under **Condition 2**, set **Text** to `stop`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the employee stopped`.
- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `approved`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Employee*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `at`.
- Under **Condition 2**, set **Value** to `email`.
- Under **When**, press **+ condition**.
- Under **Condition 3**, set **Kind** to *says only*.
- Under **Condition 3**, set **Text** to `approve`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Mail*.
- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `change`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Employee*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `at`.
- Under **Condition 2**, set **Value** to `email`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Writer*.
- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `answered`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Employee*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Clerk*.

![After the employee](walkthrough/07.webp)

### 8. After the clerk, the policy and the writer

When the clerk asks nothing, the form is filled in, and the policy checks it; else the
employee is asked, as **Sets** puts the clerk's question in `question`. An allowed request
goes to the writer, a refused one back to the clerk, who says why. The writer's email is
shown to the employee for approval; once the mail is made, the request ends.

- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `filled-in`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Clerk*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `form.ask`.
- Under **Condition 2**, set **Value** to `""`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Policy*.
- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `asks`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Clerk*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Employee*.
- Set **Sets** to:

```json
{
  "at": "form",
  "question": "{context.form.ask}"
}
```

- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `allowed`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Policy*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `request.ok`.
- Under **Condition 2**, set **Value** to `true`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Writer*.
- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `refused`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Policy*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Clerk*.
- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `shows`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Writer*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Employee*.
- Set **Sets** to:

`{"at": "email", "question": "The email to {context.request.manager}:\n\nSubject:
{context.email.subject}\n\n{context.email.body}\n\nSay \"approve\", or what to change. \"stop\" ends
it here."}`

- Select **Request** in the Library.
- Press **+ transition**.
- Set **Id** to `made`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Mail*.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the email is ready`.

### 9. A record for HR

Every turn is routed by a transition, so *otherwise* the conversation ends. The result
is a summary for HR's records, which the run gives as `record`.

- Select **Request** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a summary by a model*.
- Set **Summary prompt** to:

> Sum up this request for HR's records, in one or two sentences, calling the employee by name or
> "they": who asked, for how many remote days, whether the policy allowed it, and whether they
> approved the email to their manager. The email was made ready, not sent.

- Set **Most turns** to `24`.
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
      "description": "What the employee asks."
    }
  },
  "examples": [
    {
      "text": "I would like to work remotely for a few days."
    }
  ]
}
```

- Set **Output** to `{"record": "{result}"}`.

<!-- walkthrough: end -->
