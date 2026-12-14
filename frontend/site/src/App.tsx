/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page: start a flow or open one (a file, a drop, an address, an
 * example), see it drawn, edit it, and download it. A file that is not a flow says what is wrong with it,
 * where.
 */
import { blankFlow, Editor, own, useFileDrop, type ColorScheme } from "@waldiez/react";
import { useCallback, useEffect, useId, useState, type ReactElement } from "react";

import logo from "../../assets/logo.svg";
import { askedFor, EXAMPLES, openAddress, openFile, openText } from "./open";
import { keepTheme, keptTheme, THEMES } from "./theme";
import { useOpened, type OpenedPage } from "./useOpened";

export interface AppProps {
    /** What the page's address asks for, `location.search`. */
    readonly search: string;
    /** How an address is read; the page's own `fetch` unless a test says otherwise. */
    readonly fetchText?: (url: string) => Promise<Response>;
    /** Where the theme is kept between visits; the page's `localStorage` unless a test says otherwise. */
    readonly storage?: Pick<Storage, "getItem" | "setItem">;
}

export function App({ search, fetchText, storage }: AppProps): ReactElement {
    const page = useOpened();
    const { open } = page;
    const [theme, setTheme] = useState<ColorScheme>(() => keptTheme(storage));
    const fileId = useId();
    const exampleId = useId();
    const themeId = useId();

    useEffect(() => {
        const address = askedFor(search);
        if (address !== undefined) {
            void openAddress(address, fetchText).then(opened => {
                open(opened);
            });
        }
    }, [search, fetchText, open]);

    // A file dropped anywhere on the page opens, beside the picker that is the way in for everyone.
    const pick = useCallback(
        (file: File) => {
            void openFile(file).then(opened => {
                open(opened);
            });
        },
        [open],
    );
    const dragging = useFileDrop(pick);

    return (
        <main className="wz-site" data-dragging={dragging} data-color-mode={theme}>
            <header className="wz-site-bar">
                <h1>
                    <img src={logo} alt="" />
                    Waldiez canvas
                </h1>
                <button
                    type="button"
                    className="wz-site-button"
                    onClick={() => {
                        open(openText(JSON.stringify(blankFlow("New flow")), "New flow"));
                    }}
                >
                    New flow
                </button>
                <label htmlFor={fileId} className="wz-site-button">
                    Open a file…
                </label>
                <input
                    id={fileId}
                    className="wz-site-file"
                    type="file"
                    accept=".waldiez,.json,application/json"
                    onChange={event => {
                        const file = event.target.files?.[0];
                        event.target.value = ""; // the same file again is opened again
                        if (file !== undefined) {
                            pick(file);
                        }
                    }}
                />
                <label htmlFor={exampleId}>or an example</label>
                <select
                    id={exampleId}
                    value={page.example}
                    onChange={event => {
                        const name = event.target.value;
                        const text = own(EXAMPLES, name);
                        if (text !== undefined) {
                            open(openText(text, name), name);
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
            {page.asking ? <Leaving page={page} /> : null}
            <Shown key={page.openings} page={page} theme={theme} />
        </main>
    );
}

function Leaving({ page }: { readonly page: OpenedPage }): ReactElement {
    return (
        <div className="wz-site-leaving" role="alert">
            <span>This flow has changes not downloaded.</span>
            <button type="button" className="wz-site-button" onClick={page.discard}>
                Discard them
            </button>
            <button type="button" className="wz-site-button" onClick={page.stay}>
                Keep editing
            </button>
        </div>
    );
}

function Shown({ page, theme }: { readonly page: OpenedPage; readonly theme: ColorScheme }): ReactElement {
    const { opened } = page;
    if (opened === undefined) {
        return (
            <p className="wz-site-empty">
                Start a new flow, open a <code>.waldiez</code> file, drop one here, or choose an example.
                Nothing leaves this page: Download keeps what you make.
            </p>
        );
    }
    if (opened.ok) {
        return (
            <div className="wz-site-stage">
                <Editor
                    doc={opened.doc}
                    colorMode={theme}
                    host={{ onDownload: page.downloaded }}
                    onChange={page.change}
                />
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
