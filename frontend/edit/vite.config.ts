/**
 * SPDX-License-Identifier: Apache-2.0
 */
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

import { onLog } from "../scripts/build.ts";

const library = fileURLToPath(new URL("../react/src/index.ts", import.meta.url));
/** The page goes into the Python package, which serves and ships it (`waldiez.edit`). */
const out = fileURLToPath(new URL("../../waldiez/edit/static", import.meta.url));

export default defineConfig({
    plugins: [react()],
    resolve: { alias: { "@waldiez/react": library } },
    // Relative addresses: the server serves the page at / and its scripts under /assets.
    base: "./",
    build: {
        outDir: out,
        // The folder holds the built page only.
        emptyOutDir: true,
        sourcemap: false,
        // What the script holds of others' code, whose licences ask for their notices beside it.
        license: { fileName: "licenses.txt" },
        rolldownOptions: { onLog },
        // React, the canvas library and the live run view are most of the one script; it is
        // loaded once, from this machine.
        chunkSizeWarningLimit: 800,
    },
});
