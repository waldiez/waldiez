/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** Download: the document saved as a file, where the host does not save it itself. */
import type { ReactElement } from "react";

import type { JsonObject } from "../flow";
import { download } from "./download";
import type { EditorHost } from "./host";

interface DownloadButtonProps {
    /** The document, as it is when the button is pressed. */
    readonly doc: () => JsonObject;
    readonly host: EditorHost | undefined;
}

export function DownloadButton({ doc, host }: DownloadButtonProps): ReactElement | null {
    if (host?.savesFile === true) {
        return null;
    }
    return (
        <button
            type="button"
            onClick={() => {
                const now = doc();
                download(now);
                host?.onDownload?.(now);
            }}
        >
            Download
        </button>
    );
}
