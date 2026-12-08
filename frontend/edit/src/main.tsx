/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { connect, tokenOf } from "./api";
import { EditApp } from "./EditApp";
import "./edit.css";

const root = document.getElementById("root");
if (root !== null) {
    const token = tokenOf(window.location.search);
    createRoot(root).render(
        <StrictMode>
            {token === undefined ? (
                <p className="wz-edit-empty">
                    Open the address <code>waldiez edit</code> printed: it carries the token this page needs.
                </p>
            ) : (
                <EditApp api={connect(token)} />
            )}
        </StrictMode>,
    );
}
