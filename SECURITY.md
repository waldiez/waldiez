# Security policy

## Reporting a vulnerability

Please email `development @ waldiez.io`, and do not open a public issue. Say:

- the version (`waldiez --version`), and wactorz's if it is involved;
- where the flow ran: `waldiez run` or `waldiez edit`, a notebook, an exported agent, or the
  flow runner;
- the steps that show it, with a flow file if one is needed.

We will confirm the report, agree with you when to make it public, and credit you in the
release notes unless you would rather we did not.

## Supported versions

| Version | Supported |
| --- | --- |
| the latest release, and the newest pre-release after it | yes |
| older than the latest release | no |

The latest release is the one `pip install waldiez` gives. A fix comes as a new release, not as
a patch to an older one.

## What is yours to trust

**A flow you run can be code.** Its module tools are Python files beside it, and an MCP server
given by `command` is a program it starts. Both run as you, with your files and your
environment, under `waldiez run`, `waldiez edit`'s Run, a notebook and an exported agent.
Exporting a flow can import its tools too. Run or export a flow from someone else only after
reading it and the files beside it. Opening, editing or validating one runs none of its code.

**A `.env` is read where you run.** `waldiez run` reads the `.env` in the working folder, and
it can name where a model is called (`OPENAI_URL`, `OLLAMA_URL`): with your key, from your
environment. The programs a flow starts read it too. Before running in a folder you were given,
read its `.env` too, hidden as it is. `waldiez edit` started in a folder reads its `.env` for the
runs, but nothing in it starts a program before you press Run: `WALDIEZ_MCP_SERVERS` is taken
only from a file you name with `--env-file`.

**Models act on what they read.** A web page, a message or a tool's result can tell a model
what to do, and nothing here can separate that from your instructions. Give a participant only
the tools it needs, and put what must not happen behind a person's approval or a check in a
tool's own code, as [Purchase requests](examples/purchases/README.md) does, not in a prompt.

**What goes over the broker is readable there.** A flow agent publishes its runs' turns on
MQTT. What looks like a secret is replaced first, which is best effort, and not in a flow's
output, which goes out as the flow made it. Use a broker you trust, with TLS and
credentials.

**An agent keeps its runs.** Runs not finished, and the last finished ones, are kept with
their input and replies in wactorz's state, to resume and to replay. Protect that folder as
you would the data.

## What waldiez guards

**The flow runner takes flows as data.** A flow sent to a running wactorz may have been
written by a model, so it cannot bring code, start a program, install a package or reach an
address of its own. It may ask only the actors and call only the models the deployment
allows, within its [limits](docs/running.md#send-it-as-data-the-flow-runner): on a run's
turns and depth, and on how many runs a flow has at once and starts in an hour. A spawn cannot
change those settings, nor bring a run's kept record of its own. A way around any of this is a vulnerability.

**`waldiez edit` answers its own page only.** It listens on this machine, refuses requests
made under another host's name or from another page, and asks for the token in the address it
prints: whoever has that address can read and write the folder's flows, and run them. With
`--in-container` it listens on every interface, and refuses the same: publish its port on
`127.0.0.1` only. It reads
and writes only `.waldiez` files directly in that folder.

**Keys stay out of flows.** A flow file names neither keys nor model endpoints: they come from
the environment, and an export lists only the variables' names. A key written by hand into a
prompt, a tool's arguments or an MCP server's `url` is part of the file, and is shared
with it.

**The dashboard tab is as open as wactorz's dashboard.** Its routes start, stop and step runs,
which cost money. They are behind the dashboard's own sign-in (`API_KEY`) and its check of
where a request comes from. See
[wactorz's security policy](https://github.com/waldiez/wactorz/blob/main/SECURITY.md).
