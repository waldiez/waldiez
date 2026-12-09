/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { defined, example, put, type Json } from "../../../testing/flows";
import { DEFAULT_POLICY, type JsonObject } from "../flow";
import { Editor, historyKey } from "./Editor";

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
    expect(problemsHead()).toBe("no problems · runs on the flow runner and as an export");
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
    await user.type(name, "Scribe");
    await user.tab();
    expect(node("Scribe, llm")).toBeDefined();
    expect(problemsHead()).toBe("no problems · runs on the flow runner and as an export");
    await user.click(button("Undo"));
    expect(node("writer, llm")).toBeDefined();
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
    await user.click(button("+ registered"));
    await user.type(within(inspector()).getByLabelText("Name"), "web.search");
    await user.tab();
    expect(within(inspector()).getByLabelText<HTMLInputElement>("Id").value).toBe("web-search");
});

test("a host whose catalog registers no tools offers none to add, and says why", () => {
    const empty = { tools: [], servers: [] };
    const { rerender } = render(<Editor doc={review()} host={{ policy: DEFAULT_POLICY, catalog: empty }} />);
    expect(button("+ registered").disabled).toBe(true);
    expect(button("+ registered").title).toMatch(/registers no tools: add a module or an MCP server/u);
    expect(button("+ module").disabled).toBe(false);
    const some = { tools: [{ name: "web.search", tools: [], needs: [] }], servers: [] };
    rerender(<Editor doc={review()} host={{ policy: DEFAULT_POLICY, catalog: some }} />);
    expect(button("+ registered").disabled).toBe(false);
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

test.each([
    [{ key: "z", ctrlKey: true }, "BUTTON", "undo"],
    [{ key: "Z", metaKey: true, shiftKey: true }, "DIV", "redo"],
    [{ key: "y", ctrlKey: true }, "DIV", "redo"],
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
    expect(problemsHead()).toBe("no problems · export only: 4 refusals by the flow runner");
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
    expect(problemsHead()).toBe("no problems · export only: 2 refusals by the flow runner");
    expect(screen.getByText(/judged by this deployment's settings/)).toBeDefined();
});

test("a file with errors is not judged: the flow drawn then is an older one", async () => {
    const user = userEvent.setup();
    render(<Editor doc={review()} />);
    fireEvent.click(node("writer, llm"));
    await user.clear(within(inspector()).getByLabelText("Name"));
    expect(problemsHead()).toBe("1 error");
});
