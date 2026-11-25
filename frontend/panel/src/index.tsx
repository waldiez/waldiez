/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The waldiez tab's script: the wactorz dashboard loads it when the tab opens
 * and calls `mount`. One module with everything in it, React included, since
 * the dashboard serves a panel one script and allows nothing from elsewhere.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { API_VERSION, type PanelHost } from "./host";
import { PanelApp } from "./PanelApp";
import styles from "./panel.css?inline";

export const apiVersion = API_VERSION;

/** Draw the tab into ``root``; the function returned takes it out again. */
export function mount(root: HTMLElement, host: PanelHost): () => void {
    const style = document.createElement("style");
    style.textContent = styles;
    const view = document.createElement("div");
    view.className = "wz-panel-root";
    root.append(style, view);
    const app = createRoot(view);
    app.render(
        <StrictMode>
            <PanelApp host={host} />
        </StrictMode>,
    );
    return () => {
        app.unmount();
        style.remove();
        view.remove();
    };
}
