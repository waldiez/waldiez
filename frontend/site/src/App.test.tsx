/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";

import { exampleText } from "../../testing/flows";
import { App } from "./App";

function file(text: string, name: string): File {
    return new File([text], name, { type: "application/json" });
}

/** ``files`` as the browser hands them over: a list read with ``item``. */
function fileList(files: File[]): Pick<FileList, "item" | "length"> {
    return { item: (i: number) => files[i] ?? null, length: files.length };
}

/** A drop event carrying ``files``, as a browser fires one. */
function dragEvent(type: string, files: File[] = []): Event {
    const event = new Event(type, { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files: fileList(files) } });
    return event;
}

test("before anything is open, the page says how to open a flow", () => {
    render(<App search="" />);
    expect(screen.getByRole("heading", { name: "Waldiez canvas" })).toBeDefined();
    expect(screen.getByText(/drop one here, or choose an example/)).toBeDefined();
});

test("an example opens", async () => {
    const user = userEvent.setup();
    render(<App search="" />);
    await user.selectOptions(screen.getByLabelText("or an example"), "Support desk");
    expect(screen.getByRole("heading", { name: "Support desk" })).toBeDefined();
});

test("the picker shows the example on show, until a file replaces it", async () => {
    const user = userEvent.setup();
    render(<App search="" />);
    const picker = screen.getByLabelText<HTMLSelectElement>("or an example");
    await user.selectOptions(picker, "Support desk");
    expect(picker.value).toBe("Support desk");
    await user.upload(
        screen.getByLabelText("Open a file…"),
        file(exampleText("review.waldiez"), "review.waldiez"),
    );
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(picker.value).toBe("");
});

test("a picked file opens, and one that is not a flow says why", async () => {
    const user = userEvent.setup();
    render(<App search="" />);
    await user.upload(
        screen.getByLabelText("Open a file…"),
        file(exampleText("review.waldiez"), "review.waldiez"),
    );
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    await user.upload(screen.getByLabelText("Open a file…"), file('{"type": "flow"}', "old.waldiez"));
    expect(
        await screen.findByRole("heading", { name: "old.waldiez is not a flow this page can draw" }),
    ).toBeDefined();
    expect(screen.getByText("/")).toBeDefined();
});

test("a flow with problems lists each where it is", async () => {
    const user = userEvent.setup();
    render(<App search="" />);
    const broken = exampleText("review.waldiez").replace('"max_turns": 6', '"max_turns": 0');
    await user.upload(screen.getByLabelText("Open a file…"), file(broken, "broken.waldiez"));
    expect(await screen.findByText("/conversations/review/max_turns")).toBeDefined();
    expect(screen.getByText(/is below the least, 1/)).toBeDefined();
});

test("a choice that is no example opens nothing", () => {
    render(<App search="" />);
    fireEvent.change(screen.getByLabelText("or an example"), { target: { value: "" } });
    expect(screen.getByText(/drop one here/)).toBeDefined();
});

test("choosing no file leaves what is open", () => {
    render(<App search="" />);
    fireEvent.change(screen.getByLabelText("Open a file…"), { target: { files: fileList([]) } });
    expect(screen.getByText(/drop one here/)).toBeDefined();
});

test("the address can ask for a flow", async () => {
    const asked: string[] = [];
    const fetchText = async (url: string): Promise<Response> => {
        asked.push(url);
        return Promise.resolve(new Response(exampleText("incident.waldiez")));
    };
    render(<App search="?flow=https://example.test/incident.waldiez" fetchText={fetchText} />);
    expect(await screen.findByRole("heading", { name: "Incident desk" })).toBeDefined();
    expect(asked).toEqual(["https://example.test/incident.waldiez"]);
});

test("a file dropped on the page opens, and the page shows it is a place to drop", async () => {
    render(<App search="" />);
    const main = screen.getByRole("main");
    act(() => {
        window.dispatchEvent(dragEvent("dragover"));
    });
    expect(main.getAttribute("data-dragging")).toBe("true");
    act(() => {
        window.dispatchEvent(dragEvent("dragleave"));
    });
    expect(main.getAttribute("data-dragging")).toBe("false");
    act(() => {
        window.dispatchEvent(dragEvent("drop", [file(exampleText("review.waldiez"), "review.waldiez")]));
    });
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    act(() => {
        window.dispatchEvent(dragEvent("drop"));
    });
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
});

test("a drop without a file list does nothing", () => {
    render(<App search="" />);
    act(() => {
        window.dispatchEvent(new Event("drop", { cancelable: true }));
    });
    expect(screen.getByText(/drop one here/)).toBeDefined();
});

test("leaving the page stops listening for drops", () => {
    const removed = vi.spyOn(window, "removeEventListener");
    const { unmount } = render(<App search="" />);
    unmount();
    expect(removed.mock.calls.map(([type]) => type)).toEqual(
        expect.arrayContaining(["dragover", "dragleave", "drop"]),
    );
});

test("nothing an accessibility check finds", async () => {
    const user = userEvent.setup();
    const { container } = render(<App search="" />);
    await user.selectOptions(screen.getByLabelText("or an example"), "Draft review");
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map(v => v.id)).toEqual([]);
});

test("a flow the loader would refuse is drawn, with what is wrong listed under it", async () => {
    const user = userEvent.setup();
    render(<App search="" />);
    const broken = JSON.parse(exampleText("review.waldiez")) as {
        participants: { writer: { model: string } };
    };
    broken.participants.writer.model = "missing";
    await user.upload(screen.getByLabelText("Open a file…"), file(JSON.stringify(broken), "broken.waldiez"));
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    const list = screen.getByRole("region", { name: "Problems" });
    expect(list.textContent).toContain("no model 'missing'");
});

test("the theme: the one kept, chosen and kept again, and handed to the editor", async () => {
    const kept: Record<string, string> = { "waldiez.theme": "dark" };
    const storage = {
        getItem: (key: string) => kept[key] ?? null,
        setItem: (key: string, value: string) => {
            kept[key] = value;
        },
    };
    const user = userEvent.setup();
    const { container } = render(<App search="" storage={storage} />);
    expect(container.querySelector(".wz-site")?.getAttribute("data-color-mode")).toBe("dark");
    await user.selectOptions(screen.getByLabelText("or an example"), "Support desk");
    expect(container.querySelector(".waldiez")?.getAttribute("data-color-mode")).toBe("dark");
    await user.selectOptions(screen.getByLabelText("Theme"), "light");
    expect(kept["waldiez.theme"]).toBe("light");
    expect(container.querySelector(".waldiez")?.getAttribute("data-color-mode")).toBe("light");
});

test("a theme the page does not offer is not taken", () => {
    const { container } = render(<App search="" />);
    const theme = screen.getByLabelText<HTMLSelectElement>("Theme");
    const odd = document.createElement("option");
    odd.value = "sepia";
    theme.append(odd);
    fireEvent.change(theme, { target: { value: "sepia" } });
    expect(container.querySelector(".wz-site")?.getAttribute("data-color-mode")).toBe("system");
});
