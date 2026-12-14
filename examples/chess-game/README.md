# Chess with tools

Two players, White and Black, play chess. Each looks up the legal moves with a tool, picks
one and says it. The board is a participant too: it plays the move with a tool of its own,
and what it returns says whose turn it is. The game stops when it is over, or after twelve
turns: six moves, when each is legal.

![Chess with tools, drawn in the editor](canvas-light.webp)

Shows: module tools (functions in [tools.py](tools.py), beside the flow), one offered to a
model and one called by a `function` participant; its result kept in the context (`writes`)
and read in a prompt (`{context.game.board}`); routing on it (`context_equals`). A move that
is not legal leaves the board as it was, so the same player is asked again.

## Run it

Its tools need the `chess` package. From the repository's root:

```sh
pip install chess
waldiez run examples/chess-game/chess-game.waldiez -i "Let's play chess! Your move."
waldiez edit examples/chess-game/chess-game.waldiez
```

Without `-i`, the run asks for its input. `--llm fake` tries it with no model or key (its
replies are no moves, so the board refuses each). For a longer game, raise the
conversation's `max_turns`: a move takes two turns.
[chess-game.ipynb](chess-game.ipynb) runs it in a notebook
(`pip install "waldiez[notebook]>=0.8.0a0"`), drawn live in the cell;
[chess-game.waldiez](chess-game.waldiez) is the flow.
