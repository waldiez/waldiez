/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What the page builds (the site and the dashboard tab) share. */
import type { BuildEnvironmentOptions } from "vite";

type RolldownOptions = NonNullable<BuildEnvironmentOptions["rolldownOptions"]>;

/**
 * The bundler's messages, less one: `@xyflow/react` ships React's compiler
 * runtime, whose `"use no memo"` directive the bundler says it may not keep.
 * The directive only tells React's compiler to leave that file alone, and no
 * compiler runs on a built bundle, so it is not this build's to act on.
 */
export const onLog: NonNullable<RolldownOptions["onLog"]> = (level, log, handler) => {
    if (log.code === "MODULE_LEVEL_DIRECTIVE" && (log.id ?? "").includes("react-compiler-runtime")) {
        return;
    }
    handler(level, log);
};
