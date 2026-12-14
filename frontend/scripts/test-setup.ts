/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// How long a `findBy` or `waitFor` looks for what is never drawn: a busy machine draws late.
configure({ asyncUtilTimeout: 20_000 });

afterEach(() => {
    cleanup();
});
