/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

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
