/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page: open a flow (a file, a drop, an address, an example), see it
 * drawn, and edit it. A file that is not a flow says what is wrong with it,
 * where.
 */
import { Editor, own, type ColorScheme } from "@waldiez/react";
import { useCallback, useEffect, useId, useState, type ReactElement } from "react";

import { askedFor, EXAMPLES, openAddress, openFile, openText, type Opened } from "./open";
import { keepTheme, keptTheme, THEMES } from "./theme";

export interface AppProps {
    /** What the page's address asks for, `location.search`. */
    readonly search: string;
    /** How an address is read; the page's own `fetch` unless a test says otherwise. */
    readonly fetchText?: (url: string) => Promise<Response>;
    /** Where the theme is kept between visits; the page's `localStorage` unless a test says otherwise. */
    readonly storage?: Pick<Storage, "getItem" | "setItem">;
}

export function App({ search, fetchText, storage }: AppProps): ReactElement {
    // What was opened last, and how many openings there have been: each starts the editor afresh,
    // even of the same file again.
    const [shown, setShown] = useState<{ readonly opened?: Opened; readonly openings: number }>({
        openings: 0,
    });
    const setOpened = useCallback((opened: Opened) => {
        setShown(before => ({ opened, openings: before.openings + 1 }));
    }, []);
    const [dragging, setDragging] = useState(false);
    // The example on show, if the flow on show is one.
    const [example, setExample] = useState("");
    const [theme, setTheme] = useState<ColorScheme>(() => keptTheme(storage));
    const fileId = useId();
    const exampleId = useId();
    const themeId = useId();

    useEffect(() => {
        const address = askedFor(search);
        if (address !== undefined) {
            void openAddress(address, fetchText).then(setOpened);
        }
    }, [search, fetchText, setOpened]);

    // A file dropped anywhere on the page opens, beside the picker that is the way in for everyone.
    useEffect(() => {
        const over = (event: DragEvent): void => {
            event.preventDefault();
            setDragging(true);
        };
        const left = (): void => {
            setDragging(false);
        };
        const dropped = (event: DragEvent): void => {
            event.preventDefault();
            setDragging(false);
            const file = event.dataTransfer?.files.item(0) ?? null;
            if (file !== null) {
                setExample("");
                void openFile(file).then(setOpened);
            }
        };
        window.addEventListener("dragover", over);
        window.addEventListener("dragleave", left);
        window.addEventListener("drop", dropped);
        return () => {
            window.removeEventListener("dragover", over);
            window.removeEventListener("dragleave", left);
            window.removeEventListener("drop", dropped);
        };
    }, [setOpened]);

    return (
        <main className="wz-site" data-dragging={dragging} data-color-mode={theme}>
            <header className="wz-site-bar">
                <h1>Waldiez canvas</h1>
                <label htmlFor={fileId} className="wz-site-button">
                    Open a file…
                </label>
                <input
                    id={fileId}
                    className="wz-site-file"
                    type="file"
                    accept=".waldiez,.json,application/json"
                    onChange={event => {
                        const file = event.target.files?.item(0);
                        if (file !== null && file !== undefined) {
                            setExample("");
                            void openFile(file).then(setOpened);
                        }
                    }}
                />
                <label htmlFor={exampleId}>or an example</label>
                <select
                    id={exampleId}
                    value={example}
                    onChange={event => {
                        const name = event.target.value;
                        const text = own(EXAMPLES, name);
                        if (text !== undefined) {
                            setExample(name);
                            setOpened(openText(text, name));
                        }
                    }}
                >
                    <option value="" disabled hidden>
                        choose…
                    </option>
                    {Object.keys(EXAMPLES).map(name => (
                        <option key={name} value={name}>
                            {name}
                        </option>
                    ))}
                </select>
                <label htmlFor={themeId} className="wz-site-theme">
                    Theme
                </label>
                <select
                    id={themeId}
                    value={theme}
                    onChange={event => {
                        const chosen = THEMES.find(([scheme]) => scheme === event.target.value);
                        if (chosen !== undefined) {
                            setTheme(chosen[0]);
                            keepTheme(storage, chosen[0]);
                        }
                    }}
                >
                    {THEMES.map(([scheme, words]) => (
                        <option key={scheme} value={scheme}>
                            {words}
                        </option>
                    ))}
                </select>
            </header>
            <Shown key={shown.openings} opened={shown.opened} theme={theme} />
        </main>
    );
}

function Shown({
    opened,
    theme,
}: {
    readonly opened: Opened | undefined;
    readonly theme: ColorScheme;
}): ReactElement {
    if (opened === undefined) {
        return (
            <p className="wz-site-empty">
                Open a <code>.waldiez</code> file, drop one here, or choose an example.
            </p>
        );
    }
    if (opened.ok) {
        return (
            <div className="wz-site-stage">
                <Editor doc={opened.doc} colorMode={theme} />
            </div>
        );
    }
    return (
        <section className="wz-site-problems" aria-labelledby="problems">
            <h2 id="problems">{opened.source} is not a flow this page can draw</h2>
            <ul>
                {opened.problems.map(problem => (
                    <li key={`${problem.pointer}\n${problem.message}`}>
                        <code>{problem.pointer === "" ? "/" : problem.pointer}</code> {problem.message}
                    </li>
                ))}
            </ul>
        </section>
    );
}
