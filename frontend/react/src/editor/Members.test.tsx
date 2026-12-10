/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactElement } from "react";

import { Members, moved } from "./Members";

test("one is put at another place; the rest keep their order", () => {
    expect(moved(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(moved(["a", "b", "c"], 2, 1)).toEqual(["a", "c", "b"]);
    expect(moved(["a", "b", "c"], 0, 2)).toEqual(["b", "c", "a"]);
    expect(moved(["a", "b", "a"], 2, 0)).toEqual(["a", "a", "b"]);
});

function Ordered({ start }: { readonly start: readonly string[] }): ReactElement {
    const [ids, setIds] = useState(start);
    return (
        <Members
            label="In order"
            ids={ids}
            others={[]}
            adding="Add"
            pick={() => undefined}
            add={() => undefined}
            remove={() => undefined}
            move={(from, to) => {
                setIds(moved(ids, from, to));
            }}
        />
    );
}

const button = (name: string): HTMLElement => screen.getByRole("button", { name });

test("the focus goes with the one moved, to the other way's button once at an end", async () => {
    render(<Ordered start={["a", "b", "c"]} />);
    await userEvent.click(button("Move a later"));
    expect(document.activeElement).toBe(button("Move a later"));
    await userEvent.click(button("Move a later"));
    // At the end, later is off: the focus is on earlier.
    expect(button("Move a later")).toHaveProperty("disabled", true);
    expect(document.activeElement).toBe(button("Move a earlier"));
    // [b, c, a]: a one place earlier, and the focus with it.
    await userEvent.click(button("Move a earlier"));
    expect(document.activeElement).toBe(button("Move a earlier"));
    // Moved to the start: earlier is off, the focus on later.
    await userEvent.click(button("Move a earlier"));
    expect(document.activeElement).toBe(button("Move a later"));
    expect(
        screen.getAllByRole("button", { name: /^Move \w earlier$/ }).map(b => b.getAttribute("aria-label")),
    ).toEqual(["Move a earlier", "Move b earlier", "Move c earlier"]);
});

test("a move that leaves no button to go to breaks nothing", async () => {
    render(
        <Members
            label="In"
            ids={["a", "b"]}
            others={[]}
            adding="Add"
            pick={() => undefined}
            add={() => undefined}
            remove={() => undefined}
            move={() => {
                document.body.replaceChildren();
            }}
        />,
    );
    await userEvent.click(button("Move a later"));
    expect(document.activeElement).toBe(document.body);
});

test("without a way to move them, none is offered", () => {
    render(
        <Members
            label="In"
            ids={["a"]}
            others={[]}
            adding="Add"
            pick={() => undefined}
            add={() => undefined}
            remove={() => undefined}
        />,
    );
    expect(screen.queryByRole("button", { name: "Move a earlier" })).toBeNull();
});
