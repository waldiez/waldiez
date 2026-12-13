/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What a page saves as the reader's download, kept for a test to look at. */

export interface Saved {
    readonly name: string;
    readonly blob: Blob;
}

/** Keeps each file saved from now on, until ``done``. */
export function saving(): { readonly saved: readonly Saved[]; readonly done: () => void } {
    const saved: Saved[] = [];
    const blobs: Blob[] = [];
    URL.createObjectURL = (blob: Blob): string => `blob:${String(blobs.push(blob) - 1)}`;
    URL.revokeObjectURL = (): void => undefined;
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
        this: HTMLAnchorElement,
    ) {
        const blob = blobs[Number(this.href.slice("blob:".length))];
        if (blob !== undefined) {
            saved.push({ name: this.download, blob });
        }
    });
    return {
        saved,
        done: () => {
            click.mockRestore();
        },
    };
}
