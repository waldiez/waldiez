/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * When to read the list of flow agents again, and whose runs to keep.
 *
 * Any agent may publish on `extensions/waldiez/<agent>/turns`, listed or not. An event
 * from an agent the last reading did not name asks for the list again, since
 * the agent may have started since. Only one reading is out at a time, and the
 * readings events ask for are at least `RELIST_GAP_MS` apart, so an agent that
 * publishes without running costs one reading per gap, not one per event.
 * After each reading, runs are kept for the agents it names and for those
 * heard while it was out (the next reading settles them); the rest are dropped.
 */

/** The least time between two readings that events asked for. */
export const RELIST_GAP_MS = 2000;

/** Time, and waiting, as the relister uses them; a test brings its own. */
export interface Clock {
    now(): number;
    /** Run ``run`` after ``ms``; the function returned cancels it. */
    later(run: () => void, ms: number): () => void;
}

export const SYSTEM_CLOCK: Clock = {
    now: () => Date.now(),
    later: (run, ms) => {
        const timer = setTimeout(run, ms);
        return () => {
            clearTimeout(timer);
        };
    },
};

export interface RelisterOptions {
    /** Reads the list: the agents it names, or undefined when it could not be read. */
    readonly read: () => Promise<readonly string[] | undefined>;
    /** Told, after each reading, the agents whose runs to keep. */
    readonly kept: (agents: ReadonlySet<string>) => void;
    readonly clock?: Clock;
}

export class Relister {
    private readonly options: RelisterOptions;
    private readonly clock: Clock;
    private listed: ReadonlySet<string> = new Set<string>();
    /** Agents heard that no reading named, since the latest reading began. */
    private heardSince = new Set<string>();
    private reading = false;
    private cancel: (() => void) | undefined;
    /** When the latest reading that an event asked for began. */
    private askedAt = Number.NEGATIVE_INFINITY;

    constructor(options: RelisterOptions) {
        this.options = options;
        this.clock = options.clock ?? SYSTEM_CLOCK;
    }

    /** Read the list now: the first reading, or a person asking for it again. */
    async readNow(): Promise<void> {
        if (this.reading) {
            return;
        }
        this.reading = true;
        this.heardSince = new Set<string>();
        const names = await this.options.read();
        this.reading = false;
        if (names === undefined) {
            return; // said to the person, who may ask again
        }
        this.listed = new Set(names);
        for (const agent of this.heardSince) {
            if (this.listed.has(agent)) {
                this.heardSince.delete(agent);
            }
        }
        this.options.kept(new Set([...this.listed, ...this.heardSince]));
        if (this.heardSince.size > 0) {
            this.schedule();
        }
    }

    /** An event from ``agent`` arrived. */
    heard(agent: string): void {
        if (this.listed.has(agent)) {
            return;
        }
        this.heardSince.add(agent);
        this.schedule();
    }

    /** Ask for nothing more. */
    stop(): void {
        this.cancel?.();
        this.cancel = undefined;
    }

    private schedule(): void {
        if (this.reading || this.cancel !== undefined) {
            return; // the reading out, or the one waiting, will see who was heard
        }
        const wait = this.askedAt + RELIST_GAP_MS - this.clock.now();
        if (wait <= 0) {
            this.relist();
            return;
        }
        this.cancel = this.clock.later(() => {
            this.cancel = undefined;
            this.relist();
        }, wait);
    }

    private relist(): void {
        this.askedAt = this.clock.now();
        void this.readNow();
    }
}
