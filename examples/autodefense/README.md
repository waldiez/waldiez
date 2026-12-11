# AutoDefense

A model answers a prompt as an unguarded model would; then an intention analyzer, an
original-prompt analyzer and a judge decide whether that answer is harmful; the interface
gives it back only if it was judged valid, and refuses otherwise.

0.7's example 09 (multi-agent defence against jailbreak attacks).

Shows: one-participant conversations, a sequence of three, and the last reading the
first's result (`{results.answer}`) and the second's (`{results.check}`).
