/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { saving } from "../../../testing/saving";
import { defined } from "../../../testing/flows";
import { downloadExport } from "./download";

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
