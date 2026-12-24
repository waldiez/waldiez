/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { saving } from "../../../testing/saving";
import { defined } from "../../../testing/flows";
import { VERSION } from "../version";
import { downloadExport, fileText } from "./download";

test("an exported folder is saved as its zip, with what the exporter warns of", async () => {
    const { saved, done } = saving();
    const zip = btoa("PK\u00ff\u0003");
    expect(downloadExport({ file: "desk.zip", zip, warnings: [] })).toBe("Exported as desk.zip");
    expect(downloadExport({ file: "desk.zip", zip, warnings: ["warning: a", 3, "warning: b"] })).toBe(
        "Exported as desk.zip; warning: a; warning: b",
    );
    expect(downloadExport({ file: "desk.zip", zip })).toBe("Exported as desk.zip");
    done();
    expect(saved.map(file => file.name)).toEqual(["desk.zip", "desk.zip", "desk.zip"]);
    const { blob } = defined(saved[0]);
    expect(blob.type).toBe("application/zip");
    expect([...new Uint8Array(await blob.arrayBuffer())]).toEqual([0x50, 0x4b, 0xff, 0x03]);
});

test.each([null, "a zip", {}, { file: "desk.zip" }, { file: 1, zip: "" }])(
    "an answer that is no folder (%j) is said, and saves nothing",
    answer => {
        const { saved, done } = saving();
        expect(downloadExport(answer)).toBe("Not exported: the server's answer is not a folder");
        done();
        expect(saved).toEqual([]);
    },
);

test("a flow's file says which waldiez wrote it, beside its schema", () => {
    const text = (version: string): string =>
        `{\n  "schema": 1,\n  "version": "${version}",\n  "id": "desk"\n}\n`;
    expect(fileText({ schema: 1, id: "desk" })).toBe(text(VERSION));
    // What an older one said gives way, and the document is left as it was.
    const doc = { schema: 1, version: "0.8.0", id: "desk" };
    expect(fileText(doc)).toBe(text(VERSION));
    expect(doc.version).toBe("0.8.0");
});
