/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, renderHook, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";

import { dragFiles } from "../../testing/dropping";
import { example } from "../../testing/flows";
import { saving } from "../../testing/saving";
import { docOf, EXPORT_ROUTE, POLICY_ROUTE, TOOLS_ROUTE } from "./EditView";
import { FLOWS_ROUTE } from "./flows";
import type { Answer, PanelHost } from "./host";
import { EDIT, PanelApp } from "./PanelApp";
import { KEPT_KEY, sessionStore, useEdited } from "./useEdited";

beforeEach(() => {
    sessionStorage.clear(); // the tab keeps its flow there
});

const POLICY = {
    actor_allowlist: null,
    model_allowlist: null,
    max_turns: 25,
    max_depth: 3,
    max_run_turns: 250,
    max_concurrency: 4,
    min_schedule_s: 300,
};
const CATALOG = {
    tools: [{ name: "web.search", description: "Searches the web.", tools: [], needs: [], problem: null }],
    servers: [],
    problem: null,
};

/** A dashboard answering by route, with an address a test moves. */
class Dashboard implements PanelHost {
    readonly apiVersion = 1;
    path: string[];
    readonly asked: string[] = [];
    /** The bodies posted. */
    readonly posted: unknown[] = [];
    private readonly routeHandlers = new Set<(path: string[]) => void>();

    constructor(
        private readonly answers: Readonly<Record<string, Answer<unknown>>>,
        path: string[] = [],
    ) {
        this.path = path;
    }

    route(): string[] {
        return this.path;
    }
    onRoute(handler: (path: string[]) => void): () => void {
        this.routeHandlers.add(handler);
        return () => this.routeHandlers.delete(handler);
    }
    navigate(path: string[]): void {
        this.path = path;
        for (const handler of this.routeHandlers) {
            handler(path);
        }
    }
    subscribe(): () => void {
        return () => undefined;
    }
    async request(path: string, init?: RequestInit): Promise<Answer<unknown>> {
        this.asked.push(path);
        if (typeof init?.body === "string") {
            this.posted.push(JSON.parse(init.body));
        }
        return Promise.resolve(this.answers[path] ?? { ok: false, error: "not here" });
    }
}

const LISTED: Answer<unknown> = {
    ok: true,
    value: { flows: [{ agent: "desk", flow: example("support.waldiez") }] },
};
const HERE: Readonly<Record<string, Answer<unknown>>> = {
    [FLOWS_ROUTE]: LISTED,
    [POLICY_ROUTE]: { ok: true, value: { policy: POLICY } },
    [TOOLS_ROUTE]: { ok: true, value: CATALOG },
};

const flowName = (): HTMLInputElement => screen.getByRole("textbox", { name: "Name" });

test("Open a copy opens the running flow in the editor, kept while the tab shows another", async () => {
    const host = new Dashboard(HERE);
    const user = userEvent.setup();
    render(<PanelApp host={host} />);
    await user.click(await screen.findByRole("button", { name: "Open a copy in the editor" }));
    expect(host.path).toEqual([EDIT]);
    expect(screen.getByRole("button", { name: "Editor" }).getAttribute("aria-current")).toBe("page");
    expect(await screen.findByText(/judged by this deployment's settings/)).toBeDefined();
    expect(host.asked).toEqual(expect.arrayContaining([POLICY_ROUTE, TOOLS_ROUTE]));
    await user.clear(flowName());
    await user.paste("Support desk, again"); // into the name, cleared and focused: typed, each key redraws the editor
    act(() => {
        host.navigate(["desk"]);
    });
    expect(screen.getByRole("button", { name: "Run" })).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Editor" }));
    expect(flowName().value).toBe("Support desk, again");
    // Run here says how to run it: a flow is run on this wactorz once deployed.
    await user.click(within(screen.getByRole("toolbar")).getByRole("button", { name: "Run" }));
    expect(screen.getByRole("dialog", { name: /Run this flow/ })).toBeDefined();
});

test("New starts again, and a file from this computer opens when it is a flow's", async () => {
    const host = new Dashboard(HERE, [EDIT]);
    const user = userEvent.setup();
    render(
        <StrictMode>
            <PanelApp host={host} />
        </StrictMode>,
    );
    expect((await screen.findByRole("textbox", { name: "Name" })).getAttribute("value")).toBe("New flow");
    const file = screen.getByLabelText("Open a file…");
    await user.upload(file, new File([JSON.stringify(example("support.waldiez"))], "support.waldiez"));
    expect(await screen.findByDisplayValue("Support desk")).toBeDefined();
    await user.upload(file, new File(["not json"], "notes.waldiez"));
    expect((await screen.findByRole("alert")).textContent).toBe(
        "notes.waldiez is not JSON, so not a flow to edit",
    );
    expect(screen.getByDisplayValue("Support desk")).toBeDefined();
    fireEvent.change(file, { target: { files: [] } }); // the chooser closed with none chosen
    expect(screen.getByDisplayValue("Support desk")).toBeDefined();
    await user.click(screen.getByRole("button", { name: "New" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(flowName().value).toBe("New flow");
});

test("a file dropped on the page opens, and the editor shows it takes one", async () => {
    const { container } = render(<PanelApp host={new Dashboard(HERE, [EDIT])} />);
    await screen.findByDisplayValue("New flow");
    const dragging = (): string | null | undefined =>
        container.querySelector(".wz-panel-editing")?.getAttribute("data-dragging");
    dragFiles("dragover");
    expect(dragging()).toBe("true");
    dragFiles("drop", [new File([JSON.stringify(example("support.waldiez"))], "support.waldiez")]);
    expect(await screen.findByDisplayValue("Support desk")).toBeDefined();
    expect(dragging()).toBe("false");
});

test("a file dragged the moment the editor is on the page is taken", async () => {
    let taken: boolean | undefined;
    const observer = new MutationObserver(() => {
        if (taken === undefined && document.querySelector(".wz-panel-editing") !== null) {
            taken = dragFiles("dragover").defaultPrevented;
        }
    });
    observer.observe(document.body, { childList: true, subtree: true });
    render(<PanelApp host={new Dashboard(HERE, [EDIT])} />);
    await screen.findByDisplayValue("New flow");
    observer.disconnect();
    expect(taken).toBe(true);
});

test("settings that cannot be read are said; with none read, a flow runner's defaults judge", async () => {
    const unread = new Dashboard(
        {
            ...HERE,
            [POLICY_ROUTE]: {
                ok: true,
                value: { policy: null, policy_problems: ["WALDIEZ_MAX_TURNS: not a number", 3] },
            },
        },
        [EDIT],
    );
    const { unmount } = render(<PanelApp host={unread} />);
    expect(
        await screen.findByText(
            "This wactorz's WALDIEZ_* settings cannot be read (WALDIEZ_MAX_TURNS: not a number), so a flow" +
                " runner's defaults judge the flow.",
        ),
    ).toBeDefined();
    unmount();
    const bare = new Dashboard({ [FLOWS_ROUTE]: LISTED, [POLICY_ROUTE]: { ok: true, value: "?" } });
    const user = userEvent.setup();
    render(<PanelApp host={bare} />);
    await user.click(await screen.findByRole("button", { name: "Open a copy in the editor" }));
    expect(await screen.findByText(/judged by a flow runner's default settings/)).toBeDefined();
});

test("with no flow running, the tab says how to make one; with nothing to judge by, it edits all the same", async () => {
    const host = new Dashboard({ [FLOWS_ROUTE]: { ok: true, value: { flows: [] } } });
    const user = userEvent.setup();
    render(<PanelApp host={host} />);
    expect(
        await screen.findByText(/No flow runs on this wactorz yet\. Make one in the Editor/),
    ).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Editor" }));
    expect(await screen.findByDisplayValue("New flow")).toBeDefined();
    expect(host.asked).toEqual([FLOWS_ROUTE, POLICY_ROUTE, TOOLS_ROUTE]);
});

test.each([
    ["[1]", "a.waldiez is not a JSON object, so not a flow to edit"],
    ["{", "a.waldiez is not JSON, so not a flow to edit"],
    ["[1e999]", "a.waldiez is not opened: 1e999 is a number too large to be kept as it is here"],
])("%s is no flow to open", (text, said) => {
    expect(docOf("a.waldiez", text)).toBe(said);
    expect(docOf("a.waldiez", "{}")).toEqual({});
});

async function rename(user: ReturnType<typeof userEvent.setup>, name: string): Promise<void> {
    await user.clear(flowName());
    await user.type(flowName(), name);
    await user.tab();
}

test("changes not downloaded: replacing them asks, Download keeps them, a reload keeps them", async () => {
    const host = new Dashboard(HERE, [EDIT]);
    const user = userEvent.setup();
    URL.createObjectURL = (): string => "blob:flow";
    URL.revokeObjectURL = (): void => undefined;
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const { unmount } = render(<PanelApp host={host} />);
    await screen.findByRole("textbox", { name: "Name" });
    expect(document.querySelector(".wz-panel-unkept")).toBeNull();
    await rename(user, "Mine");
    expect(document.querySelector(".wz-panel-unkept")).not.toBeNull();
    const leaving = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leaving);
    expect(leaving.defaultPrevented).toBe(true);
    // New asks; staying keeps them.
    await user.click(screen.getByRole("button", { name: "New" }));
    expect(screen.getByRole("alert").textContent).toContain("has changes not downloaded");
    await user.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(flowName().value).toBe("Mine");
    // A reload: still there, still not kept.
    unmount();
    render(<PanelApp host={host} />);
    expect((await screen.findByRole("textbox", { name: "Name" })).getAttribute("value")).toBe("Mine");
    expect(document.querySelector(".wz-panel-unkept")).not.toBeNull();
    // A copy of a running flow asks too; discarding opens it.
    await user.click(screen.getByRole("button", { name: "desk" }));
    await user.click(await screen.findByRole("button", { name: "Open a copy in the editor" }));
    expect(host.path).toEqual(["desk"]);
    await user.click(screen.getByRole("button", { name: "Discard them" }));
    expect(host.path).toEqual([EDIT]);
    expect(await screen.findByDisplayValue("Support desk")).toBeDefined();
    // Downloaded: nothing to lose, New asks nothing.
    await rename(user, "Theirs");
    await user.click(screen.getByRole("button", { name: "Download" }));
    expect(document.querySelector(".wz-panel-unkept")).toBeNull();
    await user.click(screen.getByRole("button", { name: "New" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(flowName().value).toBe("New flow");
    click.mockRestore();
});

test("Export downloads the flow's folder, made by this wactorz, or says why it cannot", async () => {
    const user = userEvent.setup();
    const { saved, done } = saving();
    const made = { ok: true, value: { file: "new-flow.zip", zip: btoa("PK"), warnings: [] } } as const;
    const host = new Dashboard({ ...HERE, [EXPORT_ROUTE]: made }, [EDIT]);
    const { unmount } = render(<PanelApp host={host} />);
    await screen.findByRole("textbox", { name: "Name" });
    await rename(user, "Mine");
    await user.click(screen.getByRole("button", { name: "Export" }));
    expect(await screen.findByText("Exported as new-flow.zip")).toBeDefined();
    expect(host.posted).toEqual([expect.objectContaining({ name: "Mine" })]);
    expect(saved.map(file => file.name)).toEqual(["new-flow.zip"]);
    expect(document.querySelector(".wz-panel-unkept")).not.toBeNull(); // the .waldiez is not in it
    unmount();
    render(<PanelApp host={new Dashboard(HERE, [EDIT])} />);
    await screen.findByRole("textbox", { name: "Name" });
    await user.click(screen.getByRole("button", { name: "Export" }));
    expect(await screen.findByText("Not exported: not here")).toBeDefined();
    expect(saved).toHaveLength(1);
    done();
});

test("a flow kept that cannot be read, or storage that refuses, starts a new flow", () => {
    sessionStorage.setItem(KEPT_KEY, "{not json");
    expect(renderHook(() => useEdited()).result.current.edited.doc["name"]).toBe("New flow");
    sessionStorage.setItem(KEPT_KEY, JSON.stringify({ doc: [] }));
    expect(renderHook(() => useEdited()).result.current.unkept).toBe(false);
    sessionStorage.setItem(KEPT_KEY, JSON.stringify({ doc: { name: "Kept" }, unkept: false }));
    const kept = renderHook(() => useEdited()).result.current;
    expect([kept.edited.doc["name"], kept.unkept]).toEqual(["Kept", false]);
    const refusing = {
        getItem: () => null,
        setItem: () => {
            throw new Error("full");
        },
    } as unknown as Storage;
    expect(renderHook(() => useEdited(refusing)).result.current.unkept).toBe(false);
    expect(renderHook(() => useEdited(null)).result.current.unkept).toBe(false);
    const blocked = vi.spyOn(window, "sessionStorage", "get").mockImplementation(() => {
        throw new DOMException("blocked", "SecurityError");
    });
    expect(sessionStore()).toBeNull();
    blocked.mockRestore();
    expect(sessionStore()).toBe(sessionStorage);
});
