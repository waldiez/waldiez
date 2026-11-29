/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { RELIST_GAP_MS, Relister, SYSTEM_CLOCK, type Clock } from "./relist";

/** A clock a test moves by hand. */
class HandClock implements Clock {
    at = 0;
    private waiting: { at: number; run: () => void }[] = [];

    now(): number {
        return this.at;
    }

    later(run: () => void, ms: number): () => void {
        const entry = { at: this.at + ms, run };
        this.waiting.push(entry);
        return () => {
            this.waiting = this.waiting.filter(w => w !== entry);
        };
    }

    get pending(): number {
        return this.waiting.length;
    }

    advance(ms: number): void {
        this.at += ms;
        const due = this.waiting.filter(w => w.at <= this.at);
        this.waiting = this.waiting.filter(w => w.at > this.at);
        for (const w of due) {
            w.run();
        }
    }
}

/** A server whose readings a test answers one at a time. */
class Server {
    asked = 0;
    private readonly answers: ((names: readonly string[] | undefined) => void)[] = [];

    read = async (): Promise<readonly string[] | undefined> => {
        this.asked += 1;
        return new Promise(resolve => {
            this.answers.push(resolve);
        });
    };

    async answer(names: readonly string[] | undefined): Promise<void> {
        this.answers.shift()?.(names);
        await Promise.resolve();
        await Promise.resolve();
    }
}

function setup(): { server: Server; clock: HandClock; kept: ReadonlySet<string>[]; relister: Relister } {
    const server = new Server();
    const clock = new HandClock();
    const kept: ReadonlySet<string>[] = [];
    const relister = new Relister({ read: server.read, kept: agents => kept.push(agents), clock });
    return { server, clock, kept, relister };
}

test("events heard before the first reading are answered by it", async () => {
    const { server, kept, relister } = setup();
    void relister.readNow();
    relister.heard("review");
    void relister.readNow(); // already out: not asked twice
    await server.answer(["review"]);
    expect(server.asked).toBe(1);
    expect(kept).toEqual([new Set(["review"])]);
    relister.heard("review");
    expect(server.asked).toBe(1);
});

test("an agent no reading named asks at once, then at most once a gap", async () => {
    const { server, clock, kept, relister } = setup();
    void relister.readNow();
    await server.answer(["review"]);
    relister.heard("desk"); // started since: read again at once
    expect(server.asked).toBe(2);
    relister.heard("desk"); // heard while it is out
    await server.answer(["review"]); // not running after all, but heard while asked
    expect(kept.at(-1)).toEqual(new Set(["review", "desk"]));
    expect(server.asked).toBe(2); // waits out the gap
    relister.heard("desk");
    relister.heard("desk");
    expect(clock.pending).toBe(1);
    clock.advance(RELIST_GAP_MS);
    expect(server.asked).toBe(3);
    await server.answer(["review"]);
    expect(kept.at(-1)).toEqual(new Set(["review"])); // its runs are dropped
});

test("a reading that fails keeps what was kept, and asks nothing more", async () => {
    const { server, clock, kept, relister } = setup();
    void relister.readNow();
    await server.answer(undefined);
    expect(kept).toEqual([]);
    relister.heard("desk");
    expect(server.asked).toBe(2);
    await server.answer(undefined);
    expect(clock.pending).toBe(0);
});

test("stopping cancels the reading that waits", async () => {
    const { server, clock, relister } = setup();
    void relister.readNow();
    await server.answer([]);
    relister.heard("a");
    await server.answer([]);
    relister.heard("a");
    expect(clock.pending).toBe(1);
    relister.stop();
    expect(clock.pending).toBe(0);
    relister.stop();
    expect(server.asked).toBe(2);
});

test("the system clock waits, and can be told not to", async () => {
    expect(Math.abs(SYSTEM_CLOCK.now() - Date.now())).toBeLessThan(1000);
    const ran: string[] = [];
    const cancel = SYSTEM_CLOCK.later(() => ran.push("cancelled"), 0);
    cancel();
    await new Promise<void>(resolve => {
        SYSTEM_CLOCK.later(resolve, 0);
    });
    expect(ran).toEqual([]);
});
