/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The library's stylesheet, as an element: once in the page however many
 * views render it, and inline, so a page whose content policy allows no
 * stylesheet from elsewhere still draws.
 */
import canvasStyles from "@xyflow/react/dist/style.css?inline";
import type { ReactElement } from "react";

import ownStyles from "./waldiez.css?inline";

/** Everything the views need drawn. */
const STYLES = `${canvasStyles}\n${ownStyles}`;

export function Styles(): ReactElement {
    return (
        <style href="waldiez-react" precedence="default">
            {STYLES}
        </style>
    );
}
