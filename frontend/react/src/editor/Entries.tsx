/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A model or a tool of the flow's library, to edit. A model is a provider and
 * a model name, never a key or an endpoint: wactorz reads those from its own
 * environment. A tool is one of three kinds, each named by its own field; an
 * MCP server is reached one way, by address, by a server name the deployment
 * registers, or by a program it starts. Each is named by its id, which a
 * rename changes everywhere the flow uses it.
 */
import { useId, useState, type ReactElement } from "react";

import type { Id, JsonObject, JsonValue } from "../flow";
import { deleteEntry, type Changed } from "./changes";
import { getIn, isObject, type Path } from "./doc";
import { Delete, NumberField, Select, TextField, type Put } from "./fields";
import { renameEntry, renameNote, renameProblem, type Section } from "./rename";
import { LinesField, ListField } from "./values";

export interface EntryProps {
    readonly doc: JsonObject;
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

const PROVIDERS: readonly (readonly [string, string])[] = [
    ["system", "system (what wactorz runs on)"],
    ["anthropic", "Anthropic"],
    ["openai", "OpenAI"],
    ["gemini", "Gemini"],
    ["nim", "NVIDIA NIM"],
    ["ollama", "Ollama"],
];

function text(doc: JsonObject, path: Path): string | undefined {
    const value = getIn(doc, path);
    return typeof value === "string" ? value : undefined;
}

function number(doc: JsonObject, path: Path): number | undefined {
    const value = getIn(doc, path);
    return typeof value === "number" ? value : undefined;
}

function strings(doc: JsonObject, path: Path): readonly string[] {
    const value = getIn(doc, path);
    return Array.isArray(value)
        ? (value as readonly JsonValue[]).filter((v): v is string => typeof v === "string")
        : [];
}

export function ModelFields({ doc, id, put, settle, change }: EntryProps): ReactElement {
    const at: Path = ["models", id];
    const provider = text(doc, [...at, "provider"]);
    const common = { put, settle };
    return (
        <>
            <h3 className="wz-inspector-head">
                Model <code>{id}</code>
            </h3>
            <IdField doc={doc} section="models" id={id} change={change} />
            <Select
                label="Provider"
                value={provider}
                options={PROVIDERS}
                onChange={chosen => {
                    // The whole model at once, so choosing is one step to undo.
                    // Shown only for a model that is an object (the inspector's `there`).
                    const { model: name, ...rest } = getIn(doc, at) as JsonObject;
                    // The system's model is wactorz's own: a name there would say nothing.
                    const named = chosen === "system" || name === undefined ? {} : { model: name };
                    put(at, { ...rest, provider: chosen, ...named });
                    settle();
                }}
            />
            {provider === "system" ? (
                <p className="wz-field-hint">
                    The model wactorz runs on, with its key and endpoint from wactorz's environment.
                </p>
            ) : (
                <TextField
                    {...common}
                    label="Model name"
                    path={[...at, "model"]}
                    value={text(doc, [...at, "model"])}
                    placeholder="as the provider names it"
                    hint="Its key and endpoint come from wactorz's environment, never from the flow."
                    required
                />
            )}
            <div className="wz-row">
                <NumberField
                    {...common}
                    label="Temperature"
                    path={[...at, "params", "temperature"]}
                    value={number(doc, [...at, "params", "temperature"])}
                    min={0}
                    step={0.1}
                    empty="the model's"
                />
                <NumberField
                    {...common}
                    label="Most tokens"
                    path={[...at, "params", "max_tokens"]}
                    value={number(doc, [...at, "params", "max_tokens"])}
                    min={1}
                    empty="the model's"
                />
            </div>
            <Delete
                what="model"
                drop={() => {
                    change(d => deleteEntry(d, "models", id));
                }}
            />
        </>
    );
}

const KIND_WORDS: Readonly<Record<string, string>> = {
    registered: "registered",
    module: "module · export only",
    mcp: "MCP",
};

export function ToolFields({ doc, id, put, settle, change }: EntryProps): ReactElement {
    const at: Path = ["tools", id];
    const kind = text(doc, [...at, "kind"]);
    const common = { put, settle };
    return (
        <>
            <h3 className="wz-inspector-head">
                Tool <code>{id}</code>
                {kind === undefined ? null : <span className="wz-chip">{KIND_WORDS[kind] ?? kind}</span>}
            </h3>
            <IdField doc={doc} section="tools" id={id} change={change} />
            {kind === "registered" ? (
                <TextField
                    {...common}
                    label="Name"
                    path={[...at, "name"]}
                    value={text(doc, [...at, "name"])}
                    placeholder="web.search"
                    hint="As the runner's catalog lists it (waldiez tools)."
                    required
                />
            ) : null}
            {kind === "module" ? <ModuleFields doc={doc} at={at} {...common} /> : null}
            {kind === "mcp" ? <McpFields doc={doc} at={at} {...common} /> : null}
            <TextField
                {...common}
                label="Description"
                path={[...at, "description"]}
                value={text(doc, [...at, "description"])}
                placeholder="the tool's own"
                lines={2}
            />
            <Delete
                what="tool"
                drop={() => {
                    change(d => deleteEntry(d, "tools", id));
                }}
            />
        </>
    );
}

interface KindProps {
    readonly doc: JsonObject;
    readonly at: Path;
    readonly put: Put;
    readonly settle: () => void;
}

function ModuleFields({ doc, at, put, settle }: KindProps): ReactElement {
    return (
        <>
            <TextField
                put={put}
                settle={settle}
                label="Function"
                path={[...at, "ref"]}
                value={text(doc, [...at, "ref"])}
                placeholder="my_tools.search:run"
                hint="module:function, imported from the exported folder. The flow runner refuses code."
                required
            />
            <ListField
                label="Packages it needs"
                values={strings(doc, [...at, "requires"])}
                placeholder="httpx>=0.28"
                hint="Installed with the export."
                onChange={next => {
                    put([...at, "requires"], next.length === 0 ? undefined : next);
                    settle();
                }}
            />
        </>
    );
}

/** The ways to reach an MCP server, each with the field it is named by. */
const WAYS: readonly (readonly [string, string])[] = [
    ["url", "by address"],
    ["server", "by a server the deployment names"],
    ["command", "by a program it starts (export only)"],
];

function McpFields({ doc, at, put, settle }: KindProps): ReactElement {
    const tool = getIn(doc, at);
    const way = WAYS.find(([key]) => isObject(tool) && Object.hasOwn(tool, key))?.[0];
    const list = (key: string, next: readonly string[] | undefined): void => {
        put([...at, key], next === undefined || next.length === 0 ? undefined : next);
        settle();
    };
    return (
        <>
            <Select
                label="Reached"
                value={way}
                options={WAYS}
                onChange={chosen => {
                    // The whole tool at once, so switching is one step to undo: the other ways
                    // go, and the variables a program is passed go with it.
                    const {
                        url: _url,
                        server: _server,
                        command: _command,
                        env,
                        ...rest
                    } = tool as JsonObject; // shown only for a tool that is an object
                    const kept = chosen === "command" && env !== undefined ? { env } : {};
                    put(at, { ...rest, [chosen]: chosen === "command" ? [""] : "", ...kept });
                    settle();
                }}
            />
            {way === "url" ? (
                <TextField
                    put={put}
                    settle={settle}
                    label="Address"
                    path={[...at, "url"]}
                    value={text(doc, [...at, "url"])}
                    placeholder="https://mcp.example.com/mcp"
                    required
                />
            ) : null}
            {way === "server" ? (
                <TextField
                    put={put}
                    settle={settle}
                    label="Server name"
                    path={[...at, "server"]}
                    value={text(doc, [...at, "server"])}
                    placeholder="kb"
                    hint="Named in the deployment's configuration, with its address and secrets."
                    required
                />
            ) : null}
            {way === "command" ? (
                <>
                    <LinesField
                        label="Program and arguments"
                        values={strings(doc, [...at, "command"])}
                        settle={settle}
                        placeholder={"npx\n-y\n@modelcontextprotocol/server-filesystem"}
                        hint="One to a line."
                        onChange={next => {
                            list("command", next);
                        }}
                    />
                    <ListField
                        label="Variables passed to it"
                        values={strings(doc, [...at, "env"])}
                        placeholder="GITHUB_TOKEN"
                        hint="By name: their values come from the environment it runs in."
                        onChange={next => {
                            list("env", next);
                        }}
                    />
                </>
            ) : null}
            <ListField
                label="Only these of its tools"
                values={strings(doc, [...at, "include"])}
                placeholder="search"
                hint="Empty: all it lists."
                onChange={next => {
                    list("include", next);
                }}
            />
        </>
    );
}

/**
 * Its id, which is its name: what is typed is taken on Enter or on leaving the
 * box, when it can be an id and no other entry has it; Escape puts it back.
 */
function IdField({
    doc,
    section,
    id,
    change,
}: Pick<EntryProps, "doc" | "id" | "change"> & { readonly section: Section }): ReactElement {
    const fieldId = useId();
    // Typed, and the id it was typed over: a rename (or undo) elsewhere shows the id again.
    const [draft, setDraft] = useState<{ readonly text: string; readonly over: Id } | undefined>(undefined);
    const typed = draft?.over === id ? draft.text : id;
    const problem = typed === id ? undefined : renameProblem(doc, section, id, typed);
    const take = (): void => {
        if (typed !== id && problem === undefined) {
            change(d => renameEntry(d, section, id, typed));
        }
    };
    const isModel = section === "models";
    return (
        <div className="wz-field">
            <label htmlFor={fieldId}>Id</label>
            <input
                id={fieldId}
                type="text"
                value={typed}
                spellCheck={false}
                onChange={event => {
                    setDraft({ text: event.target.value, over: id });
                }}
                onKeyDown={event => {
                    if (event.key === "Enter") {
                        take();
                    } else if (event.key === "Escape") {
                        setDraft(undefined);
                    }
                }}
                onBlur={take}
            />
            {problem === undefined ? (
                <RenameNote note={renameNote(doc, section, id, typed)} />
            ) : (
                <p className="wz-field-error">{problem}</p>
            )}
            <p className="wz-field-hint">
                {isModel
                    ? "Its name in the flow: renamed, every choice of it follows. A model with id default is the one used where none is chosen."
                    : "Its name in the flow: renamed, every use of it follows."}
            </p>
        </div>
    );
}

function RenameNote({ note }: { readonly note: string | undefined }): ReactElement | null {
    return note === undefined ? null : <p className="wz-field-note">{note}</p>;
}
