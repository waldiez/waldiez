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

test("the input's templates are said beside the count, the heading kept to it; with none, nothing", () => {
    const { unmount } = render(
        <ProblemList problems={[]} refusals={[]} templates={["{input.text}", "{input.id}"]} />,
    );
    const said = screen.getByText(/^Templates:/);
    expect(said.textContent).toBe("Templates: {input.text}, {input.id} from input_schema");
    expect(screen.getByRole("heading").textContent).toBe(
        "no problems · runs on wactorz's flow runner, and exported",
    );
    unmount();
    const { unmount: gone } = render(
        <ProblemList
            problems={[{ pointer: "", message: "x", severity: "error" }]}
            templates={["{input.a}"]}
        />,
    );
    expect(screen.getByText(/^Templates:/).textContent).toBe("Templates: {input.a} from input_schema");
    gone();
    const { unmount: alone } = render(<ProblemList problems={[]} templates={["{input.a}"]} />);
    expect(screen.getByText(/^Templates: /)).toBeDefined();
    alone();
    render(<ProblemList problems={[]} refusals={[]} templates={[]} />);
    expect(screen.queryByText(/^Templates:/)).toBeNull();
});

test("refusals are listed after the problems as export only; with none the flow runs either way", () => {
    const refusal = { pointer: "/tools/t", message: "a module tool is code", severity: "error" } as const;
    const { unmount } = render(<ProblemList problems={[]} refusals={[refusal]} />);
    expect(screen.getByRole("heading").textContent).toBe(
        "no problems · runs only exported: the flow runner refuses 1 thing",
    );
    expect(
        screen.getByText("wactorz's flow runner refuses these; exported, the flow runs them."),
    ).toBeDefined();
    expect(within(screen.getByRole("list", { name: "Export only" })).getByText("export only")).toBeDefined();
    unmount();
    render(<ProblemList problems={[]} refusals={[]} />);
    expect(screen.getByRole("heading").textContent).toBe(
        "no problems · runs on wactorz's flow runner, and exported",
    );
});

test("the list folds under its count: open with errors, closed with warnings alone, a line with nothing to list", () => {
    const warning = { pointer: "/a", message: "m", severity: "warning" } as const;
    const error = { pointer: "/b", message: "m", severity: "error" } as const;
    const { container, rerender } = render(<ProblemList problems={[warning]} />);
    expect(container.querySelector("details")?.open).toBe(false);
    rerender(<ProblemList problems={[warning, error]} />);
    expect(container.querySelector("details")?.open).toBe(true);
    rerender(<ProblemList problems={[]} refusals={[]} />);
    expect(container.querySelector("details")).toBeNull();
    expect(container.textContent).toContain("no problems");
});
