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
It takes a real model: `--llm fake` cannot reply with fields, so the run ends at the first
turn. [remote-work.ipynb](remote-work.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[remote-work.waldiez](remote-work.waldiez) is the flow.
