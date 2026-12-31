/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The notebook view's script (`waldiez/widget.py`'s `FlowWidget`), as anywidget
 * loads one: a module whose default export renders into the cell's element.
 * Everything is in it, React included: a notebook serves a widget one module.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import type { WidgetModel } from "./model";
import { WidgetApp } from "./WidgetApp";

/** How tall the view is to start with; its bottom edge resizes it. */
export const HEIGHT = "560px";

/** Draw the view of ``model`` into ``el``; the function returned takes it out again. */
function render({ model, el }: { readonly model: WidgetModel; readonly el: HTMLElement }): () => void {
    const view = document.createElement("div");
    view.className = "wz-widget";
    Object.assign(view.style, {
        height: HEIGHT,
        resize: "vertical",
        overflow: "hidden",
        display: "flex",
        flexDirection: "column",
    });
    el.append(view);
    const app = createRoot(view);
    app.render(
        <StrictMode>
            <WidgetApp model={model} />
        </StrictMode>,
    );
    return () => {
        app.unmount();
        view.remove();
    };
}

export default { render };
