/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { exampleText } from "../../testing/flows";
import type { Api } from "./api";
import { EditApp } from "./EditApp";

const nothing = async (): Promise<never> => Promise.reject(new Error("not asked for"));
const files: Readonly<Record<string, string>> = {
    "review.waldiez": exampleText("review.waldiez"),
    "support.waldiez": exampleText("support.waldiez"),
};
const api: Api = {
    state: async () =>
        Promise.resolve({
            folder: "flows",
            files: Object.keys(files),
            opened: null,
            policy: null,
            policy_problems: [],
        }),
    read: async name => Promise.resolve({ text: files[name] ?? "", version: "v1" }),
    write: async () => Promise.resolve("v2"),
    tools: nothing,
    exported: nothing,
    runs: () => ({ send: () => undefined, close: () => undefined }),
};
const UNREAD = "JSON typed that does not read is not saved";
const box = (): HTMLTextAreaElement => screen.getByLabelText<HTMLTextAreaElement>("Input schema");

test("JSON typed that does not read is kept while something else is picked, and said not to be saved", async () => {
    const user = userEvent.setup();
    render(<EditApp api={api} />);
    await screen.findByRole("heading", { name: "Draft review" });
    const before = box().value;
    fireEvent.change(box(), { target: { value: "{" } });
    fireEvent.blur(box());
    expect(screen.getByText(UNREAD)).toBeDefined();

    fireEvent.click(screen.getByRole("group", { name: "Conversation review" }));
    expect(screen.queryByLabelText("Input schema")).toBeNull();
    const leaving = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leaving);
    expect(leaving.defaultPrevented).toBe(true);
    await user.selectOptions(screen.getByRole("combobox", { name: "Flow" }), "support.waldiez");
    await user.click(screen.getByRole("button", { name: "Keep editing" }));

    fireEvent.keyDown(screen.getByRole("toolbar", { name: "Edit" }), { key: "Escape" });
    expect(box().value).toBe("{");
    await act(async () => {
        fireEvent.keyDown(window, { key: "s", ctrlKey: true });
        await Promise.resolve();
    });
    expect(screen.getByText(`Saved review.waldiez · ${UNREAD}`)).toBeDefined();
    fireEvent.change(box(), { target: { value: before } });
    expect(screen.queryByText(UNREAD)).toBeNull();
});
