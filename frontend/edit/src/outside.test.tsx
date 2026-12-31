/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What the page makes of a folder that changes under it, and of a save that ends late: nothing typed is lost. */
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { exampleText } from "../../testing/flows";
import { Memory } from "../../testing/folder";
import { EditApp } from "./EditApp";

type User = ReturnType<typeof userEvent.setup>;

const review = exampleText("review.waldiez");
const support = exampleText("support.waldiez");
const CTRL_S = "{Control>}s{/Control}";
const picker = (): HTMLSelectElement => screen.getByLabelText("Flow");
const options = (): (string | null)[] => [...picker().options].map(o => o.textContent);
const status = (): string | null => screen.getByRole("status").textContent;
const heading = async (name: string): Promise<HTMLElement> => screen.findByRole("heading", { name });

async function rename(user: User, name: string): Promise<void> {
    const field = within(screen.getByRole("complementary", { name: "Inspector" })).getByLabelText("Name");
    await user.clear(field);
    await user.type(field, name);
    await user.tab();
}

/** Coming back to the page from another. */
async function back(): Promise<void> {
    await act(async () => {
        window.dispatchEvent(new Event("focus"));
        await new Promise(done => setTimeout(done, 0));
    });
}

/** Holds the saves of ``api`` until what it gives is called. */
function hold(api: Memory): () => Promise<void> {
    let open: () => void = () => undefined;
    api.held = new Promise(done => {
        open = done;
    });
    return async () => {
        await act(async () => {
            open();
            await new Promise(done => setTimeout(done, 0));
        });
    };
}

async function make(user: User, name: string): Promise<void> {
    await user.type(await screen.findByLabelText("New flow's name"), name);
    await user.click(screen.getByRole("button", { name: "New" }));
}

test("a save that ends once another flow is open leaves that one as it is, and its file is in the list", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "support.waldiez": support });
    render(<EditApp api={api} />);
    await make(user, "Slow one");
    const land = hold(api);
    await user.keyboard(CTRL_S);
    await user.selectOptions(picker(), "support.waldiez");
    await heading("Support desk");
    await rename(user, "An hour's work");
    await land();
    expect(await heading("An hour's work")).toBeDefined();
    expect([picker().value, status()]).toEqual(["support.waldiez", "Changes not saved"]);
    expect(options()).toEqual(["slow-one.waldiez", "support.waldiez"]);
    // Saved after: over its own version.
    await user.keyboard(CTRL_S);
    expect(await screen.findByText("Saved support.waldiez")).toBeDefined();
    // One that is refused once left names whose it was.
    await rename(user, "More work");
    const refuse = hold(api);
    await user.keyboard(CTRL_S);
    api.put("support.waldiez", support);
    await user.selectOptions(picker(), "slow-one.waldiez");
    await user.click(screen.getByRole("button", { name: "Discard them" }));
    await heading("Slow one");
    await refuse();
    expect(status()).toMatch(/^support\.waldiez was not saved: support\.waldiez was changed outside/u);
    expect(screen.queryByRole("alert")).toBeNull();
});

test("what is typed during a save is said not to be saved, and Ctrl+S meanwhile saves it after", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await heading("Draft review");
    await rename(user, "One");
    let land = hold(api);
    await user.keyboard(CTRL_S);
    await rename(user, "Two");
    await land();
    expect(api.written.get("review.waldiez")).toContain('"name": "One"');
    expect(status()).toBe("Changes not saved");
    land = hold(api);
    await user.keyboard(CTRL_S);
    await rename(user, "Three");
    await user.keyboard(CTRL_S);
    await land();
    expect(api.written.get("review.waldiez")).toContain('"name": "Three"');
    expect(status()).toBe("Saved review.waldiez");
});

test("a new flow whose name was taken since is saved under the next free one, and says so", async () => {
    const user = userEvent.setup();
    const api = new Memory({});
    render(<EditApp api={api} />);
    await make(user, "Team chat");
    api.put("team-chat.waldiez", review);
    await user.keyboard(CTRL_S);
    expect(
        await screen.findByText(
            "Saved team-chat-2.waldiez: another team-chat.waldiez was made in the folder meanwhile",
        ),
    ).toBeDefined();
    expect(api.written.get("team-chat.waldiez")).toBe(review);
    expect(picker().value).toBe("team-chat-2.waldiez");
    // Seen on coming back, before any save: the list names each once.
    await make(user, "Notes");
    await back();
    expect(options()).toContain("notes.waldiez (not saved yet)");
    api.put("notes.waldiez", review);
    await back();
    expect(options()).toContain("notes.waldiez");
    expect(options()).toContain("notes-2.waldiez (not saved yet)");
    await user.keyboard(CTRL_S);
    expect(await screen.findByText("Saved notes-2.waldiez")).toBeDefined();
});

test("coming back to a file changed elsewhere shows it as it is now, or asks when there are changes to lose", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await heading("Draft review");
    await back();
    expect(status()).toBe("");
    api.put("review.waldiez", review.replace("Draft review", "Theirs"));
    await back();
    expect(await heading("Theirs")).toBeDefined();
    expect(status()).toBe("review.waldiez was changed outside this page: this is how it is now");
    // Nothing to save, and undo gives what was there before.
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(true);
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(await heading("Draft review")).toBeDefined();
    expect(status()).toBe("Changes not saved");
    const mine = api.versions.get("review.waldiez") ?? "";
    api.put("review.waldiez", review);
    await back();
    expect(screen.getByRole("alert").textContent).toContain("review.waldiez was changed outside this page");
    expect(await heading("Draft review")).toBeDefined();
    // Put back as it was: nothing to say.
    api.versions.set("review.waldiez", mine);
    await back();
    expect(screen.queryByRole("alert")).toBeNull();
});

test("coming back to a file that is no flow any more says so", async () => {
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await heading("Draft review");
    api.put("review.waldiez", "<<<<<<< HEAD");
    await back();
    expect(screen.getByText("review.waldiez is not a JSON object, so not a flow to edit")).toBeDefined();
    await back(); // no flow is open: nothing to compare
});

test("a file deleted elsewhere is said to be, and can be written again", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await heading("Draft review");
    api.remove("review.waldiez");
    await back();
    expect(screen.getByRole("alert").textContent).toContain("review.waldiez was deleted outside this page");
    expect(screen.queryByRole("button", { name: "Open it as it is now" })).toBeNull();
    expect(options()).toEqual(["review.waldiez"]);
    await user.click(screen.getByRole("button", { name: "Write it again" }));
    expect(await screen.findByText("Saved review.waldiez")).toBeDefined();
    expect(api.written.has("review.waldiez")).toBe(true);
    // Found by the save itself.
    await rename(user, "Mine");
    api.remove("review.waldiez");
    await user.keyboard(CTRL_S);
    expect(await screen.findByRole("button", { name: "Write it again" })).toBeDefined();
    // Changed, by a save, in a folder that cannot be read just then.
    api.put("review.waldiez", review);
    api.unreadable = true;
    await user.keyboard(CTRL_S);
    expect(await screen.findByRole("button", { name: "Save over it" })).toBeDefined();
});

test("a file read on coming back is let go of once another flow is open", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review, "support.waldiez": support });
    render(<EditApp api={api} />);
    await heading("Draft review");
    api.put("review.waldiez", review.replace("Draft review", "Theirs"));
    let read: () => void = () => undefined;
    const slow = new Promise<void>(done => {
        read = done;
    });
    const now = api.read;
    const spied = vi.spyOn(api, "read").mockImplementationOnce(async name => {
        await slow;
        return now(name);
    });
    await back();
    await user.selectOptions(picker(), "support.waldiez");
    await heading("Support desk");
    await act(async () => {
        read();
        await new Promise(done => setTimeout(done, 0));
    });
    expect(spied).toHaveBeenCalledTimes(2);
    expect(await heading("Support desk")).toBeDefined();
    expect(picker().value).toBe("support.waldiez");
});

test("coming back while a save is under way leaves the file to it", async () => {
    const user = userEvent.setup();
    const api = new Memory({ "review.waldiez": review });
    render(<EditApp api={api} />);
    await heading("Draft review");
    await rename(user, "Mine");
    const land = hold(api);
    await user.keyboard(CTRL_S);
    await back();
    await land();
    expect(status()).toBe("Saved review.waldiez");
});

test("a name taken in a folder that then cannot be read is a save refused", async () => {
    const user = userEvent.setup();
    const api = new Memory({});
    render(<EditApp api={api} />);
    await make(user, "Team chat");
    api.put("team-chat.waldiez", review);
    api.unreadable = true;
    await user.keyboard(CTRL_S);
    expect(await screen.findByText(/^Not saved \(Download keeps your changes\)/u)).toBeDefined();
});
