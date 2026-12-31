/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { defined, example } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { Editor } from "./Editor";

const inspector = (): HTMLElement => screen.getByRole("complementary", { name: "Inspector" });

test("a button gone with what it did leaves the focus in the editor, whose keys go on", async () => {
    const user = userEvent.setup();
    render(<Editor doc={example("review.waldiez") as JsonObject} />);
    const before = screen.getAllByRole("button", { name: /writer/i }).length;
    const [writer] = screen.getAllByRole("button", { name: /writer/i });
    await user.click(defined(writer));
    await user.click(within(inspector()).getByRole("button", { name: /^delete/i }));
    expect(document.activeElement).toBe(inspector());
    await user.keyboard("{Control>}z{/Control}");
    expect(screen.getAllByRole("button", { name: /writer/i })).toHaveLength(before);
});

test("the focus the reader took elsewhere is left there", async () => {
    const user = userEvent.setup();
    const doc = example("review.waldiez") as JsonObject;
    const { rerender } = render(<Editor doc={doc} />);
    await user.click(screen.getByLabelText("Name"));
    await user.click(document.body);
    rerender(<Editor doc={{ ...doc, name: "Another" }} />);
    expect(document.activeElement).toBe(document.body);
});
