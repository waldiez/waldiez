/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactElement } from "react";

import type { JsonValue } from "../flow";
import { JsonField, ListField } from "./values";

function List({ told }: { readonly told: (readonly string[])[] }): ReactElement {
    const [values, setValues] = useState<readonly string[]>(["a"]);
    return (
        <ListField
            label="Topics"
            values={values}
            placeholder="x/y"
            hint="Some."
            onChange={next => {
                told.push(next);
                setValues(next);
            }}
        />
    );
}

test("a list: typed and added with Enter or the button, trimmed, once; added by leaving the box; taken out with ×", async () => {
    const told: (readonly string[])[] = [];
    render(<List told={told} />);
    const box = screen.getByLabelText("Topics");
    await userEvent.type(box, " b {Enter}");
    await userEvent.type(box, "c");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    await userEvent.type(box, "a{Enter}");
    await userEvent.type(box, "   {Enter}");
    await userEvent.type(box, "x");
    await userEvent.click(screen.getByRole("button", { name: "Take a out" }));
    expect(told).toEqual([
        ["a", "b"],
        ["a", "b", "c"],
        ["a", "b", "c", "x"],
        ["b", "c", "x"],
    ]);
    expect((box as HTMLInputElement).value).toBe("");
    expect(screen.getByText("Some.")).toBeTruthy();
});

/** A JSON field over a value held here, as the store holds the document; ``outside`` changes it as undo would. */
function Json({ puts }: { readonly puts: (JsonValue | undefined)[] }): ReactElement {
    const [value, setValue] = useState<JsonValue | undefined>({ a: 1 });
    return (
        <>
            <JsonField
                label="Schema"
                path={["x"]}
                value={value}
                put={(_path, next) => {
                    puts.push(next);
                    setValue(next);
                }}
                settle={() => undefined}
                placeholder="{}"
            />
            <button
                type="button"
                onClick={() => {
                    setValue({ b: 2 });
                }}
            >
                outside
            </button>
        </>
    );
}

test("JSON: put when it reads as an object, said why when not, emptied to nothing", () => {
    const puts: (JsonValue | undefined)[] = [];
    render(<Json puts={puts} />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Schema");
    expect(box.value).toBe('{\n  "a": 1\n}');
    fireEvent.change(box, { target: { value: '{"a": 2' } });
    expect(screen.getByText(/^Not JSON yet: /u)).toBeTruthy();
    expect(box.value).toBe('{"a": 2');
    fireEvent.change(box, { target: { value: '{"a": 1e999}' } });
    expect(screen.getByText("Not kept: 1e999 is a number too large to be kept as it is here.")).toBeTruthy();
    fireEvent.change(box, { target: { value: "[1]" } });
    expect(screen.getByText(/^Not an object/u)).toBeTruthy();
    fireEvent.change(box, { target: { value: '{"a":2}' } });
    expect(box.value).toBe('{"a":2}');
    fireEvent.blur(box);
    expect(box.value).toBe('{\n  "a": 2\n}');
    fireEvent.change(box, { target: { value: " " } });
    expect(puts).toEqual([{ a: 2 }, undefined]);
});

test("JSON: what does not read stays through leaving the box, until the value changes elsewhere", () => {
    render(<Json puts={[]} />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Schema");
    fireEvent.change(box, { target: { value: "{" } });
    fireEvent.blur(box);
    expect(box.value).toBe("{");
    fireEvent.click(screen.getByRole("button", { name: "outside" }));
    expect(box.value).toBe('{\n  "b": 2\n}');
    expect(screen.queryByText(/^Not JSON yet/u)).toBeNull();
});

test("Enter that ends a composition adds nothing: the word is not finished", () => {
    const told: (readonly string[])[] = [];
    render(<List told={told} />);
    const box = screen.getByLabelText("Topics");
    fireEvent.change(box, { target: { value: "\u3068" } });
    fireEvent.keyDown(box, { key: "Enter", isComposing: true });
    expect(told).toEqual([]);
    fireEvent.keyDown(box, { key: "Enter" });
    expect(told).toEqual([["a", "\u3068"]]);
    expect(box.getAttribute("aria-describedby")).toBe(screen.getByText("Some.").id);
});
