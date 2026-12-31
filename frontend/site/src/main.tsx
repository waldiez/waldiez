/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import "./site.css";
import { visitorStore } from "./theme";

const root = document.getElementById("root");
if (root !== null) {
    createRoot(root).render(
        <StrictMode>
            <App search={window.location.search} storage={visitorStore()} />
        </StrictMode>,
    );
}
