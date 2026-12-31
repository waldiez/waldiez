/**
 * SPDX-License-Identifier: Apache-2.0
 */
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

import { onLog } from "../scripts/build.ts";

const library = fileURLToPath(new URL("../react/src/index.ts", import.meta.url));
/** The view's script goes into the Python package, which ships it (`waldiez/widget.py`). */
const out = fileURLToPath(new URL("../../waldiez", import.meta.url));

export default defineConfig({
    plugins: [react()],
    resolve: { alias: { "@waldiez/react": library } },
    // A library build bundles the environment check out only when told which environment it is.
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
    build: {
        lib: {
            entry: fileURLToPath(new URL("./src/index.tsx", import.meta.url)),
            formats: ["es"],
            fileName: () => "widget.js",
        },
        outDir: out,
        // The folder is the Python package's: only the script is replaced.
        emptyOutDir: false,
        sourcemap: false,
        // What the script holds of others' code, whose licences ask for their notices beside it.
        license: { fileName: "widget.licenses.txt" },
        // A notebook loads it as one module: all of it minified.
        minify: true,
        rolldownOptions: { output: { minify: true }, onLog },
    },
});
