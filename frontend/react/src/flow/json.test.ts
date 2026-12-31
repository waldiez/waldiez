/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { NumberError, readJson, whyNotRead } from "./json";
import { parseFlowText } from "./parse";

test("JSON is read as it is", () => {
    const text = '{"a":[1,-2.5,1e3,9007199254740991,1e20,0.1],"__proto__":{"b":null}}';
    expect(JSON.stringify(readJson(text))).toBe(
        '{"a":[1,-2.5,1000,9007199254740991,100000000000000000000,0.1],"__proto__":{"b":null}}',
    );
});

test.each(["9007199254740993", "-9007199254740993", "1e999", "-1e999"])(
    "%s, which would be saved as another value, is an error",
    written => {
        expect(() => readJson(`{"a": [${written}]}`)).toThrow(NumberError);
        expect(parseFlowText(`{"schema": ${written}}`)).toEqual({
            ok: false,
            problems: [
                {
                    pointer: "",
                    message: `${written} is a number too large to be kept as it is here`,
                    severity: "error",
                },
            ],
        });
    },
);

test("where the browser does not say how a number is written, its value is judged", () => {
    const parse = JSON.parse as (text: string, reviver: (key: string, value: unknown) => unknown) => unknown;
    const spy = vi
        .spyOn(JSON, "parse")
        .mockImplementation((text, reviver) =>
            parse(text, (key, value) => reviver?.call({}, key, value) as unknown),
        );
    try {
        expect(readJson("[1, 2.5]")).toEqual([1, 2.5]);
        expect(() => readJson("9007199254740993")).toThrow("9007199254740992 is a number too large");
    } finally {
        spy.mockRestore();
    }
});

test("text that is not JSON is said to be so", () => {
    expect(whyNotRead(new SyntaxError("why"))).toBe("not JSON: why");
});
