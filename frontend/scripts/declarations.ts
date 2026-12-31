/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Makes a folder of declarations one that every way of resolving modules
 * reads: `bun declarations.ts <folder>`, after `tsc` wrote them. It writes the
 * imports as the source has them (`./canvas`), which a bundler resolves and
 * Node's own rules (`"module": "nodenext"`) do not: they name the file.
 */
import { existsSync, globSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

const IMPORTED = /(\bfrom |\bimport\(|\bimport )"(\.{1,2}\/[^"]*|\.{1,2})"/gu;

/** The module ``name`` beside ``file``, by its file's name. */
function named(file: string, name: string): string {
    const found = [`${name}.js`, `${name}/index.js`].find(one =>
        existsSync(join(dirname(file), one.replace(/\.js$/u, ".d.ts"))),
    );
    if (found === undefined) {
        throw new Error(`${file} imports ${name}, which has no declarations`);
    }
    return found;
}

const [folder] = process.argv.slice(2);
if (folder === undefined) {
    throw new Error("which folder?");
}
for (const file of globSync(`${folder}/**/*.d.ts`)) {
    const text = readFileSync(file, "utf8");
    writeFileSync(
        file,
        text.replace(IMPORTED, (_all, before: string, name: string) => `${before}"${named(file, name)}"`),
    );
}
