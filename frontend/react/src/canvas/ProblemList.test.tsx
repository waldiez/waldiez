/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen, within } from "@testing-library/react";

import type { Problem } from "../flow";
import { ProblemList, problemCount } from "./ProblemList";

const WARNING: Problem = { pointer: "/models/default/model", message: "ignored", severity: "warning" };
const ERROR: Problem = {
    pointer: "/participants/writer/model",
    message: "no model 'missing'",
    severity: "error",
};
const WHOLE: Problem = { pointer: "", message: "not JSON", severity: "error" };

test.each([
    [[], "no problems"],
    [[ERROR], "1 error"],
    [[WARNING, WARNING], "2 warnings"],
    [[ERROR, WHOLE, WARNING], "2 errors, 1 warning"],
])("%j is counted in words", (problems, words) => {
    expect(problemCount(problems)).toBe(words);
});

test("nothing is shown when nothing is wrong", () => {
    const { container } = render(<ProblemList problems={[]} />);
    expect(container.innerHTML).toBe("");
});

test("errors come first, each with where it is", () => {
    render(<ProblemList problems={[WARNING, ERROR, WHOLE]} />);
    const list = screen.getByRole("region", { name: "Problems" });
    expect(within(list).getByRole("heading").textContent).toBe("2 errors, 1 warning");
    const rows = within(list)
        .getAllByRole("listitem")
        .map(row => row.textContent);
    expect(rows).toEqual([
        "error/participants/writer/modelno model 'missing'",
        "error/not JSON",
        "warning/models/default/modelignored",
    ]);
});
