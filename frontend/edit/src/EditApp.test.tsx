/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { checkFlow, parseFlow, type RunLink, type RunListener, VERSION } from "@waldiez/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";

import { axeRun } from "../../testing/axe";
import { dragFiles } from "../../testing/dropping";
import { example, exampleText, put } from "../../testing/flows";
import { saving } from "../../testing/saving";
import { ANY_VERSION, ApiError, type Api, type FileRead, type FolderState } from "./api";
import { EditApp } from "./EditApp";
import { EXAMPLES } from "./Starting";

/** A folder held in memory, as the server would answer for it. */
class Memory implements Api {
    readonly written = new Map<string, string>();
    /** Each file's version: a new one at each write. */
    readonly versions = new Map<string, string>();
    private writes = 0;
    refuseWrites: string | undefined;
    /** What the page sent over the run socket, and the socket's listener, once it is opened. */
    readonly sent: Readonly<Record<string, unknown>>[] = [];
    listener: RunListener | undefined;
    sockets = 0;
    closed = 0;

    constructor(
        files: Record<string, string>,
        private readonly extra: Partial<FolderState> = {},
    ) {
        for (const [name, text] of Object.entries(files)) {
            this.put(name, text);
        }
    }

    /** What the server says the tool catalog is. */
    catalog: unknown = { tools: [], servers: [], problem: null };

    readonly tools = async (): Promise<unknown> => Promise.resolve(this.catalog);

    /** The documents exported, and why an export is refused, when it is. */
    readonly exports: unknown[] = [];
    refuseExport: string | undefined;

    readonly exported = async (doc: unknown): Promise<unknown> => {
        this.exports.push(doc);
        return this.refuseExport === undefined
            ? Promise.resolve({ file: "draft-review.zip", zip: btoa("PK"), warnings: [] })
            : Promise.reject(new ApiError(this.refuseExport));
    };

    /** Whether the folder cannot be read now. */
    unreadable = false;

    readonly state = async (): Promise<FolderState> =>
        this.unreadable
            ? Promise.reject(new ApiError("the server cannot be reached"))
            : Promise.resolve({
                  folder: "flows",
                  files: [...this.written.keys()].sort(),
                  opened: null,
                  policy: null,
                  policy_problems: [],
                  ...this.extra,
              });

    readonly read = async (name: string): Promise<FileRead> =>
        Promise.resolve({ text: this.written.get(name) ?? "", version: this.versions.get(name) ?? "" });

    /** The file ``name`` written, here or elsewhere: its version is new. */
    put(name: string, text: string): string {
        this.writes += 1;
        const version = `v${String(this.writes)}`;
        this.written.set(name, text);
        this.versions.set(name, version);
        return version;
    }

    readonly runs = (listener: RunListener): RunLink => {
        this.listener = listener;
        this.sockets += 1;
        return {
            send: message => {
                this.sent.push(message);
            },
            close: () => {
                this.closed += 1;
            },
        };
    };

    /** The server says ``message`` over the run socket. */
    say(message: unknown): void {
        act(() => {
            this.listener?.heard(message);
        });
    }

    readonly write = async (name: string, text: string, over: string | null): Promise<string> => {
        if (this.refuseWrites !== undefined) {
            return Promise.reject(new ApiError(this.refuseWrites));
        }
        if (over === null && this.written.has(name)) {
            return Promise.reject(new ApiError(`'${name}' is already in this folder`));
        }
        if (over !== null && over !== ANY_VERSION && this.versions.get(name) !== over) {
            return Promise.reject(
                new ApiError(`${name} was changed outside this page since it was opened`, true),
            );
        }
        return Promise.resolve(this.put(name, text));
    };
}

const review = exampleText("review.waldiez");
const support = exampleText("support.waldiez");
const flowPicker = (): HTMLSelectElement => screen.getByLabelText("Flow");
const save = (): HTMLButtonElement => screen.getByRole("button", { name: "Save" });
const status = (): string | null => screen.getByRole("status").textContent;

async function renameFlow(user: ReturnType<typeof userEvent.setup>, name: string): Promise<void> {
    const field = within(screen.getByRole("complementary", { name: "Inspector" })).getByLabelText("Name");
    await user.clear(field);
    await user.type(field, name);
    await user.tab();
}

test("the folder's first flow opens, unchanged, with nothing to save", async () => {
    const { container } = render(
        <EditApp api={new Memory({ "review.waldiez": review, "support.waldiez": support })} />,
    );
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(screen.getByText("flows/")).toBeDefined();
    expect([...flowPicker().options].map(o => o.textContent)).toEqual(["review.waldiez", "support.waldiez"]);
    expect(save().disabled).toBe(true);
    expect(status()).toBe("");
    const results = await axeRun(container);
    expect(results.violations.map(v => v.id)).toEqual([]);
});

test("a change is saved back into its file; undoing to what was saved is nothing to save", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await renameFlow(user, "Reviewed");
    expect(status()).toBe("Changes not saved");
    await user.click(save());
    expect(status()).toBe("Saved review.waldiez");
    // The file says which waldiez wrote it, which is no change to save.
    expect(JSON.parse(api.written.get("review.waldiez") ?? "")).toMatchObject({
        name: "Reviewed",
        version: VERSION,
    });
    expect(save().disabled).toBe(true);
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(status()).toBe("Changes not saved");
    await user.click(screen.getByRole("button", { name: "Redo" }));
    expect(save().disabled).toBe(true);
});

test("Ctrl+S saves too, and a save the server refuses says why", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await renameFlow(user, "Reviewed");
    api.refuseWrites = "the disk is full";
    await act(async () => {
        fireEvent.keyDown(window, { key: "s", ctrlKey: true });
        await Promise.resolve();
    });
    expect(status()).toBe("Not saved: the disk is full");
    await act(async () => {
        fireEvent.keyDown(window, { key: "q", ctrlKey: true });
        fireEvent.keyDown(window, { key: "s" });
        await Promise.resolve();
    });
    api.refuseWrites = undefined;
    await act(async () => {
        fireEvent.keyDown(window, { key: "S", metaKey: true });
        await Promise.resolve();
    });
    expect(status()).toBe("Saved review.waldiez");
});

test("a refused save is said while there is nothing else to say", async () => {
    const user = userEvent.setup();
    const api = new Memory({}, { opened: "fresh.waldiez" });
    render(<EditApp api={api} />);
    await screen.findByRole("heading", { name: "fresh" });
    api.refuseWrites = "'fresh.waldiez' is already in this folder";
    await user.click(save());
    expect(status()).toBe("Not saved: 'fresh.waldiez' is already in this folder");
});

test("a file named on the command line and not written yet opens as a new flow, written at its first save", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review }, { opened: "fresh.waldiez" });
    render(<EditApp api={api} />);
    expect(await screen.findByRole("heading", { name: "fresh" })).toBeDefined();
    expect([...flowPicker().options].map(o => o.textContent)).toEqual([
        "fresh.waldiez (not saved yet)",
        "review.waldiez",
    ]);
    expect(save().disabled).toBe(false);
    await user.click(save());
    expect(JSON.parse(api.written.get("fresh.waldiez") ?? "")).toMatchObject({ id: "fresh", name: "fresh" });
    expect([...flowPicker().options].map(o => o.textContent)).toEqual(["fresh.waldiez", "review.waldiez"]);
});

test("leaving a flow with changes not saved asks first: staying keeps them, discarding opens the other", async () => {
    const user = userEvent.setup();
    render(<EditApp api={new Memory({ "review.waldiez": review, "support.waldiez": support })} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await renameFlow(user, "Reviewed");
    await user.selectOptions(flowPicker(), "support.waldiez");
    expect(screen.getByRole("alert").textContent).toContain("review.waldiez has changes not saved.");
    await user.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("heading", { name: "Reviewed" })).toBeDefined();
    await user.selectOptions(flowPicker(), "support.waldiez");
    await user.click(screen.getByRole("button", { name: "Discard them" }));
    expect(await screen.findByRole("heading", { name: "Support desk" })).toBeDefined();
    expect(save().disabled).toBe(true);
});

test("an empty folder offers examples, each opened as a copy that Save writes", async () => {
    const user = userEvent.setup();
    const api = new Memory({});
    render(<EditApp api={api} />);
    await user.click(await screen.findByRole("button", { name: "Ask a specialist" }));
    expect(screen.getByRole("heading", { name: "Ask a specialist" })).toBeDefined();
    expect(flowPicker().value).toBe("specialists.waldiez");
    expect(save().disabled).toBe(false);
    await user.click(save());
    expect(await screen.findByText("Saved specialists.waldiez")).toBeDefined();
});

test("an example offered is whole in its one file: no tool of its own is Python, and it has no problem", () => {
    for (const { doc, description } of EXAMPLES) {
        const parsed = parseFlow(doc);
        expect(parsed.ok && checkFlow(parsed.flow)).toEqual([]);
        expect(JSON.stringify(doc)).not.toContain('"kind":"module"');
        expect(description).not.toBe("");
    }
});

test("a new flow is named, opened unsaved, and its file named for it", async () => {
    const user = userEvent.setup();
    const api = new Memory({});
    render(<EditApp api={api} />);
    expect(
        await screen.findByText("No flows here yet: name one and press New, or drop a .waldiez file here."),
    ).toBeDefined();
    expect(flowPicker().disabled).toBe(true);
    expect(flowPicker().options[0]?.textContent).toBe("none here yet");
    const make = (): HTMLButtonElement => screen.getByRole("button", { name: "New" });
    expect(make().disabled).toBe(true); // a name first
    await user.type(screen.getByLabelText("New flow's name"), "Team chat");
    await user.click(make());
    expect(screen.getByRole("heading", { name: "Team chat" })).toBeDefined();
    expect(flowPicker().value).toBe("team-chat.waldiez");
    expect(screen.getByLabelText<HTMLInputElement>("New flow's name").value).toBe("");
    // Untouched, it has nothing to lose: another new one opens without asking.
    await user.type(screen.getByLabelText("New flow's name"), "Other");
    await user.click(make());
    expect(screen.queryByText(/has changes not saved/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Other" })).toBeDefined();
    await user.click(save());
    expect(api.written.has("other.waldiez")).toBe(true);
});

test("a file changed elsewhere since it was opened is not saved over unasked", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    await renameFlow(user, "Mine");
    api.put("review.waldiez", review.replace("Draft review", "Theirs"));
    await user.click(save());
    expect(status()).toBe("Not saved");
    expect(screen.getByRole("alert").textContent).toContain(
        "review.waldiez was changed outside this page since it was opened.",
    );
    expect(api.written.get("review.waldiez")).toContain("Theirs");
    // Opened again as it is now: theirs, and nothing to save.
    await user.click(screen.getByRole("button", { name: "Open it as it is now" }));
    expect(await screen.findByRole("heading", { name: "Theirs" })).toBeDefined();
    expect(screen.queryByRole("button", { name: "Save over it" })).toBeNull();
    // Changed again elsewhere, and saved over it when asked.
    await renameFlow(user, "Mine");
    api.put("review.waldiez", review);
    await user.click(save());
    await user.click(screen.getByRole("button", { name: "Save over it" }));
    expect(status()).toBe("Saved review.waldiez");
    expect(api.written.get("review.waldiez")).toContain('"name": "Mine"');
    expect(screen.queryByRole("alert")).toBeNull();
    // Saved again: over the version it wrote.
    await renameFlow(user, "Mine again");
    await user.click(save());
    expect(status()).toBe("Saved review.waldiez");
});

test("Ctrl+S twice on a new flow saves it once, and the folder read again on coming back shows files made elsewhere", async () => {
    const user = userEvent.setup();
    const api = new Memory({});
    render(<EditApp api={api} />);
    await user.type(await screen.findByLabelText("New flow's name"), "Team chat");
    await user.click(screen.getByRole("button", { name: "New" }));
    await user.keyboard("{Control>}s{/Control}{Control>}s{/Control}");
    expect(await screen.findByText("Saved team-chat.waldiez")).toBeDefined();
    api.put("elsewhere.waldiez", review);
    expect([...flowPicker().options].map(o => o.value)).toEqual(["team-chat.waldiez"]);
    await act(async () => {
        window.dispatchEvent(new Event("focus"));
        await Promise.resolve();
    });
    expect([...flowPicker().options].map(o => o.value)).toEqual(["elsewhere.waldiez", "team-chat.waldiez"]);
    // A folder that cannot be read on coming back leaves the list as it was.
    api.unreadable = true;
    api.put("third.waldiez", review);
    await act(async () => {
        window.dispatchEvent(new Event("focus"));
        await Promise.resolve();
    });
    expect(flowPicker().options).toHaveLength(2);
});

test("a file that is not a flow says so; closing with changes not saved asks", async () => {
    const user = userEvent.setup();
    render(<EditApp api={new Memory({ "a.waldiez": "[]", "review.waldiez": review })} />);
    expect(await screen.findByText("a.waldiez is not a JSON object, so not a flow to edit")).toBeDefined();
    expect(save().disabled).toBe(true);
    await user.selectOptions(flowPicker(), "review.waldiez");
    await screen.findByRole("heading", { name: "Draft review" });
    const calm = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(calm);
    expect(calm.defaultPrevented).toBe(false);
    await renameFlow(user, "Reviewed");
    const leaving = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leaving);
    expect(leaving.defaultPrevented).toBe(true);
});

test("a flow runner's refusals are judged by this machine's settings, or said when they cannot be read", async () => {
    const policy = {
        actor_allowlist: null,
        model_allowlist: null,
        max_turns: 25,
        max_depth: 3,
        max_run_turns: 250,
        max_concurrency: 4,
        min_schedule_s: 300,
    };
    const { unmount } = render(<EditApp api={new Memory({ "support.waldiez": support }, { policy })} />);
    expect(await screen.findByText(/judged by this deployment's settings/)).toBeDefined();
    unmount();
    render(
        <EditApp
            api={
                new Memory(
                    { "support.waldiez": support },
                    { policy_problems: ["WALDIEZ_MAX_TURNS: not a number"] },
                )
            }
        />,
    );
    expect(
        await screen.findByText(
            "This machine's WALDIEZ_* settings cannot be read (WALDIEZ_MAX_TURNS: not a number), so a flow" +
                " runner's defaults judge the flow.",
        ),
    ).toBeDefined();
    expect(screen.getByText(/judged by a flow runner's default settings/)).toBeDefined();
});

test("a folder that cannot be read says why", async () => {
    const api = new Memory({});
    const failing: Api = {
        state: async () => Promise.reject(new ApiError("the token is wrong")),
        read: api.read,
        write: api.write,
        exported: api.exported,
        runs: api.runs,
        tools: api.tools,
    };
    render(<EditApp api={failing} />);
    expect(await screen.findByText("The folder cannot be read: the token is wrong")).toBeDefined();
});

test("while the folder is read, the page says so", () => {
    const api = new Memory({});
    const waiting: Api = {
        state: async () => new Promise(() => undefined),
        read: api.read,
        write: api.write,
        exported: api.exported,
        runs: api.runs,
        tools: async () => new Promise(() => undefined), // nor the catalog: nothing comes after the test
    };
    render(<EditApp api={waiting} />);
    expect(screen.getByText("Reading the folder…")).toBeDefined();
});

test("coming back while the folder is still read waits for it", async () => {
    const api = new Memory({ "review.waldiez": review });
    let first: (() => void) | undefined;
    const slow: Api = {
        state: async () => {
            const state = api.state();
            if (first !== undefined) {
                return state;
            }
            return new Promise<FolderState>(resolve => {
                first = () => {
                    resolve(state);
                };
            });
        },
        read: api.read,
        write: api.write,
        exported: api.exported,
        runs: api.runs,
        tools: api.tools,
    };
    render(<EditApp api={slow} />);
    await act(async () => {
        window.dispatchEvent(new Event("focus"));
        await Promise.resolve();
    });
    expect(screen.getByText("Reading the folder…")).toBeDefined();
    act(() => {
        first?.();
    });
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
});

test("Ctrl+S with nothing to save writes nothing", async () => {
    const pressSave = async (): Promise<void> => {
        await act(async () => {
            fireEvent.keyDown(window, { key: "s", ctrlKey: true });
            await Promise.resolve();
        });
    };
    const empty = new Memory({});
    const { unmount } = render(<EditApp api={empty} />);
    await screen.findByText("No flows here yet: name one and press New, or drop a .waldiez file here.");
    await pressSave();
    unmount();
    const notAFlow = new Memory({ "a.waldiez": "[]" });
    const second = render(<EditApp api={notAFlow} />);
    await screen.findByText("a.waldiez is not a JSON object, so not a flow to edit");
    await pressSave();
    second.unmount();
    const reading = new Memory({});
    render(
        <EditApp
            api={{
                state: async () => new Promise(() => undefined),
                read: reading.read,
                write: reading.write,
                exported: reading.exported,
                runs: reading.runs,
                tools: reading.tools,
            }}
        />,
    );
    await pressSave();
    expect([empty.written.size, notAFlow.written.get("a.waldiez"), reading.written.size]).toEqual([
        0,
        "[]",
        0,
    ]);
});

test("in strict mode, the folder asked for twice opens its flow once", async () => {
    const api = new Memory({ "review.waldiez": review });
    let asked = 0;
    const counting: Api = {
        state: async () => {
            asked += 1;
            return api.state();
        },
        read: api.read,
        write: api.write,
        exported: api.exported,
        runs: api.runs,
        tools: api.tools,
    };
    render(
        <StrictMode>
            <EditApp api={counting} />
        </StrictMode>,
    );
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(asked).toBe(2);
    expect(save().disabled).toBe(true);
});

test("in strict mode, a folder that cannot be read is said once", async () => {
    const api = new Memory({});
    const failing: Api = {
        state: async () => Promise.reject(new ApiError("the token is wrong")),
        read: api.read,
        write: api.write,
        exported: api.exported,
        runs: api.runs,
        tools: api.tools,
    };
    render(
        <StrictMode>
            <EditApp api={failing} />
        </StrictMode>,
    );
    expect(await screen.findAllByText("The folder cannot be read: the token is wrong")).toHaveLength(1);
});

test("the tool inspector says what this machine's catalog says of a tool", async () => {
    const flow = example("review.waldiez");
    put(flow, "tools", { web: { kind: "registered", name: "web.search" } });
    const api = new Memory({ "review.waldiez": JSON.stringify(flow) });
    api.catalog = {
        tools: [
            { name: "web.search", description: "Searches the web.", tools: [], needs: [], problem: null },
        ],
        servers: [],
        problem: null,
    };
    const user = userEvent.setup();
    render(<EditApp api={api} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await user.click(
        within(screen.getByRole("navigation", { name: "Library" })).getByRole("button", { name: /^web/ }),
    );
    expect(await screen.findByText("Searches the web.")).toBeDefined();
});

test("Export downloads the flow's folder as it is in the editor, saved or not, or says why it cannot", async () => {
    const api = new Memory({ "review.waldiez": review });
    const user = userEvent.setup();
    const { saved, done } = saving();
    render(<EditApp api={api} />);
    await screen.findByRole("heading", { name: "Draft review" });
    fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "Mine" } });
    await user.click(screen.getByRole("button", { name: "Export" }));
    expect(await screen.findByText("Exported as draft-review.zip")).toBeDefined();
    expect(api.exports).toEqual([expect.objectContaining({ name: "Mine" })]);
    expect(saved.map(file => file.name)).toEqual(["draft-review.zip"]);
    expect(save().disabled).toBe(false); // an export keeps nothing
    api.refuseExport = "no module 'tools' to copy";
    await user.click(screen.getByRole("button", { name: "Export" }));
    expect(await screen.findByText("Not exported: no module 'tools' to copy")).toBeDefined();
    expect(saved).toHaveLength(1);
    done();
});

test("a dropped file opens as a copy to save; over changes not saved, once they are let go", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    dragFiles("drop", [new File([support], "support.waldiez")]); // the folder still being read: not taken
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    dragFiles("dragover");
    expect(screen.getByRole("main").getAttribute("data-dragging")).toBe("true");
    dragFiles("drop", [new File(["notes"], "notes.txt")]);
    expect(await screen.findByText("notes.txt is not a JSON object, so not a flow to edit")).toBeDefined();
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined(); // still open
    await renameFlow(user, "Changed");
    dragFiles("drop", [new File([support], "support.waldiez")]);
    await user.click(await screen.findByRole("button", { name: "Discard them" }));
    expect(screen.getByRole("heading", { name: "Support desk" })).toBeDefined();
    expect(api.written.has("support.waldiez")).toBe(false);
    await user.click(save());
    expect(api.written.has("support.waldiez")).toBe(true);
});
