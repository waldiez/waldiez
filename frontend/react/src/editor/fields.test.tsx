/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactElement } from "react";

import type { JsonValue } from "../flow";
import type { Path } from "./doc";
import { TextField } from "./fields";

test("a single-line field puts an expression at its end", async () => {
    const puts: [Path, JsonValue | undefined][] = [];
    render(
        <TextField
            label="Topic"
            path={["topic"]}
            value="about "
            put={(path, value) => {
                puts.push([path, value]);
            }}
            settle={() => undefined}
            offers={[{ text: "{input}", says: "the run's input" }]}
        />,
    );
    await userEvent.click(screen.getByRole("button", { name: "{input}" }));
    expect(puts).toEqual([[["topic"], "about {input}"]]);
});

const OFFERS = [
    { text: "{last.text}", says: "the last turn's text" },
    { text: "{input.topic}", says: "the input's topic", warning: "empty on the first turn" },
    { text: "{input}", says: "the run's input" },
];

/** A prompt box as the inspector has it: what is put is what it shows; each put and settle logged. */
function Prompt({ log }: { readonly log: string[] }): ReactElement {
    const [value, setValue] = useState<string>();
    return (
        <>
            <TextField
                label="Prompt"
                path={["prompt"]}
                value={value}
                put={(_path, put) => {
                    log.push(`put ${JSON.stringify(put)}`);
                    setValue(typeof put === "string" ? put : undefined);
                }}
                settle={() => {
                    log.push("settle");
                }}
                lines={3}
                offers={OFFERS}
            />
            <button type="button">elsewhere</button>
        </>
    );
}

const box = (): HTMLTextAreaElement => screen.getByRole("textbox", { name: "Prompt" });
const options = (): string[] =>
    screen.queryAllByRole("option").map(option => within(option).getByRole("code").textContent);

test("typing { lists the templates; what follows narrows them, Enter puts the marked one in", async () => {
    const user = userEvent.setup();
    render(<Prompt log={[]} />);
    expect(screen.queryByRole("listbox")).toBeNull();
    await user.type(box(), "Write about {{");
    expect(options()).toEqual(["{last.text}", "{input.topic}", "{input}"]);
    expect(box().getAttribute("aria-controls")).toBe(screen.getByRole("listbox", { name: "Templates" }).id);
    await user.type(box(), "in");
    expect(options()).toEqual(["{input.topic}", "{input}"]);
    const marked = (): string | null => box().getAttribute("aria-activedescendant");
    expect(marked()).toBe(screen.getAllByRole("option")[0]?.id);
    await user.keyboard("{ArrowDown}");
    expect(screen.getAllByRole("option")[1]?.getAttribute("aria-selected")).toBe("true");
    await user.keyboard("{ArrowDown}"); // round to the first
    await user.keyboard("{ArrowUp}"); // and back to the last
    expect(marked()).toBe(screen.getAllByRole("option")[1]?.id);
    await user.keyboard("{Enter}");
    expect(box().value).toBe("Write about {input}");
    expect(screen.queryByRole("listbox")).toBeNull(); // closed: nothing begun
    await user.type(box(), " then {{la");
    await user.keyboard("{Tab}");
    expect(box().value).toBe("Write about {input} then {last.text}");
    expect(document.activeElement).toBe(box()); // Tab picked, rather than leaving
});

test("Escape closes the list until another is begun; a click picks; leaving the box closes it", async () => {
    const user = userEvent.setup();
    const log: string[] = [];
    render(<Prompt log={log} />);
    await user.type(box(), "{{in");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).toBeNull();
    await user.type(box(), "p"); // the same expression: still closed
    expect(screen.queryByRole("listbox")).toBeNull();
    await user.type(box(), " {{");
    await user.click(screen.getByRole("option", { name: /input\.topic/ }));
    expect(box().value).toBe("{inp {input.topic}");
    expect(log.slice(-2)).toEqual(['put "{inp {input.topic}"', "settle"]); // its own step to undo
    expect(screen.getByRole("option", { name: /input\.topic/ }).title).toBe("empty on the first turn");
    await user.type(box(), " {{");
    expect(screen.getByRole("listbox")).toBeDefined();
    await user.click(screen.getByRole("button", { name: "elsewhere" }));
    expect(screen.queryByRole("listbox")).toBeNull();
});

test("nothing that matches lists nothing, and keys are the box's own", async () => {
    const user = userEvent.setup();
    render(<Prompt log={[]} />);
    await user.type(box(), "{{zz");
    expect(screen.queryByRole("listbox")).toBeNull();
    await user.keyboard("{Enter}");
    expect(box().value).toBe("{zz\n");
    expect(box().hasAttribute("aria-activedescendant")).toBe(false);
});
