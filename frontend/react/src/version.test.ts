/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { defined } from "../../testing/flows";
import { VERSION } from "./version";

test("the version is the Python package's", () => {
    const written = readFileSync(join(defined(process.env["WALDIEZ_REPO"]), "waldiez/_version.py"), "utf8");
    expect(written).toContain(`__version__ = "${VERSION}"`);
});
