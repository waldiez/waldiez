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

/** Rules that name an animation, which cannot be inside another rule. */
const ANIMATIONS = /@keyframes[^{]+\{(?:[^{}]*\{[^{}]*\})*\s*\}/g;

/**
 * Everything the views need drawn. The canvas library's rules are put inside `.waldiez`, so
 * that a canvas of the page's own keeps its looks; `:where`, so they weigh what they did.
 */
const STYLES = [
    ...(canvasStyles.match(ANIMATIONS) ?? []),
    `:where(.waldiez) {\n${canvasStyles.replaceAll(ANIMATIONS, "")}\n}`,
    ownStyles,
].join("\n");

export function Styles(): ReactElement {
    return (
        <style href="waldiez-react" precedence="default">
            {STYLES}
        </style>
    );
}
