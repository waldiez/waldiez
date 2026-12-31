/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { defined, example, put, type Json } from "../../../testing/flows";
import { DEFAULT_POLICY, type JsonObject } from "../flow";
import { Editor } from "./Editor";
import { historyKey } from "./history";
import { NOTICE_MS } from "./Notice";

function review(...edits: [string, Json][]): JsonObject {
    const doc = example("review.waldiez");
    for (const [path, value] of edits) {
        put(doc, path, value);
    }
    return doc as JsonObject;
}

const inspector = (): HTMLElement => screen.getByRole("complementary", { name: "Inspector" });
const heading = (): string | null => within(inspector()).getByRole("heading", { level: 3 }).textContent;
const node = (name: string | RegExp): HTMLElement => screen.getByRole("group", { name });
const problemsHead = (): string | null =>
    within(screen.getByRole("region", { name: "Problems" })).getByRole("heading").textContent;
const button = (name: string): HTMLButtonElement => screen.getByRole("button", { name });

test("a flow opens with its own fields in the inspector, and nothing to undo", () => {
    render(<Editor doc={review()} />);
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(heading()).toBe("Flow");
    expect(button("Undo").disabled).toBe(true);
    expect(button("Redo").disabled).toBe(true);
    expect(problemsHead()).toBe("no problems · runs on wactorz's flow runner, and exported");
    expect(screen.getByText(/^Templates:/).textContent).toBe(
        "Templates: {input.id}, {input.text} from input_schema",
    );
});

test("picking a card shows the participant, and an edit there is drawn, checked and undone", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} colorMode="dark" />);
    fireEvent.click(node("writer, llm"));
    expect(heading()).toBe("writerllm");
    const name = within(inspector()).getByLabelText("Name");
    await user.clear(name);
    expect(
        within(screen.getByRole("region", { name: "Problems" })).getByTitle("/participants/writer/name")
            .textContent,
    ).toBe("writer → name");
    expect(name.getAttribute("aria-invalid")).toBe("true");
    // Picked in the problems panel, from the flow: the field takes the focus.
    fireEvent.keyDown(document.body, { key: "Escape" });
    await user.click(screen.getByRole("button", { name: "writer → name" }));
    expect(document.activeElement).toBe(within(inspector()).getByLabelText("Name"));
    await user.keyboard("Scribe");
    await user.tab();
    expect(node("Scribe, llm")).toBeDefined();
    expect(problemsHead()).toBe("no problems · runs on wactorz's flow runner, and exported");
    // Clearing and typing, with the flow picked between: two steps back.
    await user.click(button("Undo"));
    await user.click(button("Undo"));
    expect(node("writer, llm")).toBeDefined();
    await user.click(button("Redo"));
    await user.click(button("Redo"));
    expect(node("Scribe, llm")).toBeDefined();
});

test("a new participant's id follows the name it is given, in the typing's step to undo", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    fireEvent.click(node("Conversation review"));
    await user.click(button("+ llm"));
    const name = within(inspector()).getByLabelText("Name");
    await user.clear(name);
    await user.type(name, "Line editor");
    await user.tab();
    await user.click(within(inspector()).getByText("Advanced"));
    expect(within(inspector()).getByLabelText<HTMLInputElement>("Id").value).toBe("line-editor");
    expect(node("Line editor, llm")).toBeDefined();
    await user.click(button("Undo"));
    expect(heading()).toBe("llm-1llm");
    await user.clear(within(inspector()).getByLabelText("Name"));
    await user.type(within(inspector()).getByLabelText("Name"), "Copy desk");
    await user.tab();
    expect(within(inspector()).getByLabelText<HTMLInputElement>("Id").value).toBe("copy-desk");
    fireEvent.click(node("writer, llm"));
    await user.clear(within(inspector()).getByLabelText("Name"));
    await user.type(within(inspector()).getByLabelText("Name"), "Scribe");
    await user.tab();
    expect(within(inspector()).getByLabelText<HTMLInputElement>("Id").value).toBe("writer");
});

test("a new conversation's and a new registered tool's ids follow their names", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    await user.click(button("+ Conversation"));
    await user.type(within(inspector()).getByLabelText("Name"), "Polish");
    await user.tab();
    expect(within(inspector()).getByLabelText<HTMLInputElement>("Id").value).toBe("polish");
    await user.click(button("+ wactorz tool"));
    await user.type(within(inspector()).getByLabelText("Name"), "web.search");
    await user.tab();
    expect(within(inspector()).getByLabelText<HTMLInputElement>("Id").value).toBe("web-search");
});

test("a host whose catalog registers no tools offers none to add, and says why", () => {
    const empty = { tools: [], servers: [] };
    const { rerender } = render(<Editor doc={review()} host={{ policy: DEFAULT_POLICY, catalog: empty }} />);
    expect(button("+ wactorz tool").disabled).toBe(true);
    expect(button("+ wactorz tool").title).toMatch(/registers no tools: add a module or an MCP server/u);
    expect(button("+ Python function").disabled).toBe(false);
    const some = { tools: [{ name: "web.search", tools: [], needs: [] }], servers: [] };
    rerender(<Editor doc={review()} host={{ policy: DEFAULT_POLICY, catalog: some }} />);
    expect(button("+ wactorz tool").disabled).toBe(false);
});

test("picking a frame shows its conversation; picking the canvas around it, the flow", () => {
    const { container } = render(<Editor doc={review()} />);
    fireEvent.click(node("Conversation review"));
    expect(heading()).toBe("reviewconversationentry");
    const pane = container.querySelector(".react-flow__pane");
    if (pane === null) {
        throw new Error("no pane");
    }
    fireEvent.click(pane);
    expect(heading()).toBe("Flow");
});

test("a problem's place selects what it is about", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review(["participants.critic.model", "missing"])} />);
    await user.click(button("critic → model"));
    expect(heading()).toBe("criticllm");
    const model = within(inspector()).getByLabelText("Model");
    expect(model.getAttribute("aria-invalid")).toBe("true");
    expect(model.closest(".wz-field")?.classList.contains("wz-field-bad")).toBe(true);
    expect(within(inspector()).getByText("no model 'missing'")).toBeDefined();
});

test("the keys undo and redo, but not in a text field", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    await user.type(within(inspector()).getByLabelText("Name"), "!");
    await user.keyboard("{Control>}z{/Control}");
    expect(screen.getByRole("heading", { name: "Draft review!" })).toBeDefined();
    fireEvent.keyDown(button("Download"), { key: "z", ctrlKey: true });
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
    fireEvent.keyDown(button("Download"), { key: "y", ctrlKey: true });
    expect(screen.getByRole("heading", { name: "Draft review!" })).toBeDefined();
});

test("a host that keeps the history is asked, by keys and buttons, and the page hears no such key", async () => {
    const history = { undo: vi.fn(), redo: vi.fn() };
    const heard = vi.fn();
    window.addEventListener("keydown", heard);
    render(<Editor doc={review()} host={{ history }} />);
    const name = within(inspector()).getByLabelText("Name");
    fireEvent.change(name, { target: { value: "Changed" } });
    // In a field they are the field's: neither the host's history nor the page's.
    fireEvent.keyDown(name, { key: "z", ctrlKey: true });
    expect(history.undo).not.toHaveBeenCalled();
    fireEvent.keyDown(button("Download"), { key: "z", ctrlKey: true });
    fireEvent.keyDown(button("Download"), { key: "y", ctrlKey: true });
    expect(heard).not.toHaveBeenCalled();
    fireEvent.keyDown(button("Download"), { key: "s", ctrlKey: true });
    expect(heard).toHaveBeenCalledTimes(1);
    window.removeEventListener("keydown", heard);
    await userEvent.click(button("Undo"));
    await userEvent.click(button("Redo"));
    expect([history.undo, history.redo].map(asked => asked.mock.calls.length)).toEqual([2, 2]);
    // The document is the host's to put back.
    expect(screen.getByRole("heading", { name: "Changed" })).toBeDefined();
});

test("a document given later is shown in the reader's place, and told; typing is told until the field is left", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn<(doc: JsonObject, typing: boolean) => void>();
    const { rerender } = render(<Editor doc={review()} onChange={onChange} />);
    fireEvent.click(node(/^writer/));
    const shown = heading();
    await user.type(within(inspector()).getByLabelText("Name"), "!");
    expect(onChange.mock.lastCall?.[1]).toBe(true);
    await user.tab();
    expect(onChange.mock.lastCall?.[1]).toBe(false);
    const elsewhere = review(["name", "Changed on disk"]);
    rerender(<Editor doc={elsewhere} onChange={onChange} />);
    expect(screen.getByRole("heading", { name: "Changed on disk" })).toBeDefined();
    expect(heading()).toBe(shown);
    expect(onChange).toHaveBeenLastCalledWith(elsewhere, false);
});

test.each([
    [{ key: "z", ctrlKey: true }, "BUTTON", "undo"],
    [{ key: "Z", metaKey: true, shiftKey: true }, "DIV", "redo"],
    [{ key: "y", ctrlKey: true }, "DIV", "redo"],
    [{ key: "\u03b6", code: "KeyZ", ctrlKey: true }, "DIV", "undo"], // Greek
    [{ key: "\u043d", code: "KeyY", ctrlKey: true }, "DIV", "redo"], // Russian
    [{ key: "w", code: "KeyZ", ctrlKey: true }, "DIV", undefined], // French: its Z is elsewhere
    [{ key: "\u03b6", ctrlKey: true }, "DIV", undefined],
    [{ key: "x", ctrlKey: true }, "DIV", undefined],
    [{ key: "z" }, "DIV", undefined],
    [{ key: "z", ctrlKey: true }, "INPUT", undefined],
    [{ key: "z", ctrlKey: true }, "TEXTAREA", undefined],
    [{ key: "z", ctrlKey: true }, "SELECT", undefined],
] as const)("%j in a %s asks for %s", (keys, tagName, step) => {
    const event = {
        ctrlKey: false,
        metaKey: false,
        shiftKey: false,
        code: "",
        ...keys,
        target: { tagName } as unknown as EventTarget,
    };
    expect(historyKey(event)).toBe(step);
});

test("the document downloads as a file named for the flow", async () => {
    const user = userEvent.setup();
    const made: Blob[] = [];
    const names: string[] = [];
    URL.createObjectURL = (blob: Blob): string => {
        made.push(blob);
        return "blob:flow";
    };
    URL.revokeObjectURL = (): void => undefined;
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
        this: HTMLAnchorElement,
    ) {
        names.push(this.download);
    });
    const { unmount } = render(<Editor doc={review()} />);
    await user.click(button("Download"));
    unmount();
    render(<Editor doc={review(["id", ""])} />);
    await user.click(button("Download"));
    click.mockRestore();
    expect(names).toEqual(["review.waldiez", "flow.waldiez"]);
    expect(JSON.parse(await defined(made[0], "a download").text())).toEqual(review());
});

test("a host that saves the file itself has no Download", () => {
    render(<Editor doc={review()} host={{ savesFile: true }} />);
    expect(screen.queryByRole("button", { name: "Download" })).toBeNull();
    expect(button("Undo")).toBeDefined();
});

test("Export is the host's, for a flow that loads; with a host that has none, there is none", async () => {
    const user = userEvent.setup();
    const exported: unknown[] = [];
    const host = { onExport: (doc: unknown) => exported.push(doc) };
    const { unmount } = render(<Editor doc={review()} host={host} />);
    await user.click(button("Export"));
    expect(exported).toEqual([review()]);
    unmount();
    const { unmount: gone } = render(<Editor doc={{ schema: 1 }} host={host} />);
    expect(button("Export")).toHaveProperty("disabled", true);
    gone();
    render(<Editor doc={review()} host={{}} />);
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
});

test("a document that is not a flow has nothing drawn, and says why", () => {
    render(<Editor doc={{ schema: 1 }} />);
    expect(screen.getByText("Nothing to draw until the document is a flow.")).toBeDefined();
    expect(screen.getByRole("heading", { name: "Untitled flow" })).toBeDefined();
    expect(screen.getByRole("region", { name: "Problems" })).toBeDefined();
});

test("a conversation added from the library is drawn and shown; deleting it and undoing bring it back", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    await user.click(button("+ Conversation"));
    expect(heading()).toBe("conversation-1conversation");
    expect(node("Conversation conversation-1")).toBeDefined();
    await user.click(button("Delete conversation"));
    expect(heading()).toBe("Flow");
    expect(screen.queryByRole("group", { name: "Conversation conversation-1" })).toBeNull();
    await user.click(button("Undo"));
    expect(node("Conversation conversation-1")).toBeDefined();
});

test("what the flow runner refuses is listed as export only, judged by its defaults or the host's policy", () => {
    const { unmount } = render(<Editor doc={example("support.waldiez") as JsonObject} />);
    expect(problemsHead()).toBe("no problems · runs only exported: the flow runner refuses 4 things");
    expect(screen.getByText(/judged by a flow runner's default settings/)).toBeDefined();
    const exportOnly = screen.getByRole("list", { name: "Export only" });
    fireEvent.click(within(exportOnly).getByRole("button", { name: "service status → actor" }));
    expect(heading()).toBe("service statusagent");
    unmount();
    render(
        <Editor
            doc={example("support.waldiez") as JsonObject}
            host={{ policy: { ...DEFAULT_POLICY, actor_allowlist: null, model_allowlist: null } }}
        />,
    );
    expect(problemsHead()).toBe("no problems · runs only exported: the flow runner refuses 2 things");
    expect(screen.getByText(/judged by this deployment's settings/)).toBeDefined();
});

test("a host with no flow runner has nothing said of one", () => {
    render(<Editor doc={example("support.waldiez") as JsonObject} host={{ policy: null }} />);
    expect(screen.queryByRole("region", { name: "Problems" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Run" }));
    expect(screen.queryByText(/A flow runner on a running wactorz/)).toBeNull();
});

test("a file with errors is not judged: the flow drawn then is an older one", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    fireEvent.click(node("writer, llm"));
    await user.clear(within(inspector()).getByLabelText("Name"));
    expect(problemsHead()).toBe("1 error");
});

test("Escape goes back to the flow; Delete deletes what is selected, and Undo brings it back; not while typing", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    fireEvent.click(node("writer, llm"));
    expect(heading()).toBe("writerllm");
    // In a field, the keys are the field's.
    fireEvent.keyDown(within(inspector()).getByLabelText("Name"), { key: "Escape" });
    fireEvent.keyDown(within(inspector()).getByLabelText("Name"), { key: "Delete" });
    expect(heading()).toBe("writerllm");
    fireEvent.keyDown(node("writer, llm"), { key: "Escape" });
    expect(heading()).toBe("Flow");
    fireEvent.keyDown(node("writer, llm"), { key: "Delete" }); // the flow: nothing to delete
    expect(screen.queryByRole("group", { name: "writer, llm" })).not.toBeNull();
    fireEvent.click(node("writer, llm"));
    fireEvent.keyDown(node("writer, llm"), { key: "Delete" });
    expect(screen.queryByRole("group", { name: "writer, llm" })).toBeNull();
    expect(heading()).toBe("Flow");
    await user.click(button("Undo"));
    expect(screen.getByRole("group", { name: "writer, llm" })).toBeDefined();
    fireEvent.keyDown(node("writer, llm"), { key: "a" });
    expect(screen.getByRole("group", { name: "writer, llm" })).toBeDefined();
});

test("the Library's first entry goes back to the flow's own settings", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    const library = screen.getByRole("navigation", { name: "Library" });
    expect(within(library).getByRole("button", { name: "Flow settings" }).getAttribute("aria-current")).toBe(
        "true",
    );
    fireEvent.click(node("writer, llm"));
    expect(
        within(library).getByRole("button", { name: "Flow settings" }).getAttribute("aria-current"),
    ).toBeNull();
    await user.click(within(library).getByRole("button", { name: "Flow settings" }));
    expect(heading()).toBe("Flow");
});

/** A drop on ``target`` of what the Library's ``source`` carries, as a browser would deliver it. */
function dragOnto(source: HTMLElement, target: HTMLElement): void {
    const carried = new Map<string, string>();
    const dataTransfer = {
        get types() {
            return [...carried.keys()];
        },
        setData: (type: string, text: string) => carried.set(type, text),
        getData: (type: string) => carried.get(type) ?? "",
        effectAllowed: "",
        dropEffect: "",
    };
    fireEvent.dragStart(source, { dataTransfer });
    fireEvent.dragOver(target, { dataTransfer });
    fireEvent.drop(target, { dataTransfer });
}

test("a participant added to no conversation is shown apart, and dragged onto a frame joins it", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    fireEvent.keyDown(document.body, { key: "Escape" });
    const library = screen.getByRole("navigation", { name: "Library" });
    await user.click(within(library).getByRole("button", { name: "+ human" }));
    const apart = screen.getByRole("group", { name: "In no conversation" });
    const loose = within(apart).getByRole("button", { name: "human-1" });
    expect(loose.getAttribute("aria-current")).toBe("true");
    await user.click(within(library).getByRole("button", { name: "writer" }));
    await user.click(loose);
    expect(heading()).toContain("human-1");
    dragOnto(loose, within(node(/^Conversation review/u)).getByText("review"));
    expect(screen.queryByRole("group", { name: "In no conversation" })).toBeNull();
    expect(node("human-1, human")).toBeDefined();
});

test("a kind or a pattern dragged from the Library onto a frame lands in it", () => {
    render(<Editor doc={review()} />);
    const library = screen.getByRole("navigation", { name: "Library" });
    dragOnto(within(library).getByRole("button", { name: "+ llm" }), node("writer, llm"));
    expect(node("llm-1, llm")).toBeDefined();
    dragOnto(within(library).getByRole("button", { name: "+ Group chat" }), node(/^Conversation review/u));
    expect(within(node("llm-1, llm")).getByTitle("Takes turn 3 in order")).toBeDefined();
    // Something else dropped there changes nothing.
    fireEvent.drop(node("writer, llm"), {
        dataTransfer: { types: ["application/x-waldiez"], getData: () => "junk" },
    });
    expect(screen.getAllByRole("group", { name: /, llm$/u })).toHaveLength(3); // writer, critic, llm-1
});

test("a pattern dropped on a frame says its routing was replaced, with Undo there", () => {
    vi.useFakeTimers();
    render(<Editor doc={review()} />);
    const library = screen.getByRole("navigation", { name: "Library" });
    const frame = (): HTMLElement => node(/^Conversation review/u);
    dragOnto(within(library).getByRole("button", { name: "+ Group chat" }), frame());
    const said = (): HTMLElement | null =>
        screen.queryByText("review now takes turns as a group chat: its routing replaced.");
    expect(said()).not.toBeNull();
    const notice = within(screen.getByRole("status", { name: "" }));
    fireEvent.click(notice.getByRole("button", { name: "Undo" }));
    expect(said()).toBeNull();
    expect(button("Undo").disabled).toBe(true); // the drop was the only step
    // Dismissed, or gone by itself after a while.
    dragOnto(within(library).getByRole("button", { name: "+ Group chat" }), frame());
    fireEvent.click(button("Dismiss"));
    expect(said()).toBeNull();
    fireEvent.click(button("Undo"));
    dragOnto(within(library).getByRole("button", { name: "+ Group chat" }), frame());
    act(() => {
        vi.advanceTimersByTime(NOTICE_MS);
    });
    expect(said()).toBeNull();
    vi.useRealTimers();
});
