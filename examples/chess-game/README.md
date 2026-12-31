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
(`pip install "waldiez[notebook,llm]>=0.8.0a0"`), drawn live in the cell;
[chess-game.waldiez](chess-game.waldiez) is the flow.

<!-- walkthrough: written from walkthrough/steps.toml by python -m scripts.walkthroughs -->

## Build it in the editor

In a folder with a copy of [tools.py](tools.py), start the editor: `waldiez edit .`. Then, step by
step:

### 1. Start a flow

The folder has the tools' code, [tools.py](tools.py), beside the flow. The name typed here
names the file, `chess-game.waldiez`, and is the flow's id. The name people read is set in
the inspector, where the new flow is selected, with what it does, and tags to find it by.

- Type *chess-game* in **New flow's name**, and press **New**.
- Set **Name** to `Chess with tools`.
- Set **Description** to:

> Two players look up the legal moves with a tool and pick one; a board, itself a tool, plays it
> and says whose turn it is.

- Add `example` and `tools` to **Tags**.

### 2. Clear what a new flow has

A new flow is a chat between a person and an assistant. This one has neither, so take out
both, and their conversation, to start from nothing.

- Select **you** in the Library.
- Press **Delete participant**.
- Select **assistant** in the Library.
- Press **Delete participant**.
- Select **chat** in the Library.
- Press **Delete conversation**.

### 3. Two tools, from tools.py

A Python function tool is a function of a module beside the flow, named as
`module:function`: here `tools.py`'s `legal_moves`, which lists a board's legal moves, and
`make_move`, which plays one. A tool's id is its name in the flow. Both need the `chess`
package, installed with an export. Code runs where the flow is exported or run with
`waldiez run`; the flow runner refuses it, as the editor says.

- Press **+ Python function**.
- Set **Id** to `legal_moves`.
- Set **Function** to `tools:legal_moves`.
- Add `chess>=1.11` to **Packages it needs**.
- Press **+ Python function**.
- Set **Id** to `make_move`.
- Set **Function** to `tools:make_move`.
- Add `chess>=1.11` to **Packages it needs**.

![Two tools, from tools.py](walkthrough/03.webp)

### 4. The game, and where it stands

The conversation keeps the game in its context, as `game`: the board, as FEN, whose turn it
is, and whether it is over. It starts as a new game. The players read the board as
`{context.game.board}`, and the board's turns change it.

- Press **+ Conversation**.
- Set **Name** to `Game`.
- Set **Start message** to `{input.text}`.
- Set **Starting context** to:

```json
{
  "game": {
    "board": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "turn": "white",
    "over": false
  }
}
```

![The game, and where it stands](walkthrough/04.webp)

### 5. The players, each with a tool

Each player is a model that may call `legal_moves` before it answers. What a tool returns
goes back to the model, not into the conversation: what the others see is the move it
replies with.

- Select **llm-1** in the Library.
- Set **Name** to `White`.
- Set **Description** to `Plays white.`
- Set **Prompt** to:

> You play chess as white. The board, as FEN: {context.game.board}
>
> First call legal_moves with that board, copied exactly. Then pick the best of the moves it
> lists, and reply with that move only, as it is listed (for example e2e4): no other words.

- Set **Add a tool** to *legal_moves*.
- Select **Game** in the Library.
- Press **+ llm**.
- Set **Name** to `Black`.
- Set **Description** to `Plays black.`
- Set **Prompt** to:

> You play chess as black. The board, as FEN: {context.game.board}
>
> First call legal_moves with that board, copied exactly. Then pick the best of the moves it
> lists, and reply with that move only, as it is listed (for example e2e4): no other words.

- Set **Add a tool** to *legal_moves*.

![The players, each with a tool](walkthrough/05.webp)

### 6. The board, a tool that takes turns

A `function` participant takes its turn by calling a tool, with arguments that are
templates: here the board and the move just said. What `make_move` returns, the board after
the move, whose turn it is, and whether the game is over, is kept as `game` in the context,
in place of what was there.

- Select **Game** in the Library.
- Press **+ function**.
- Set **Name** to `Board`.
- Set **Description** to `Plays the move said, if it is legal.`
- Set **Calls** to *make_move · module*.
- Set **With** to `{"board": "{context.game.board}", "move": "{last.text}"}`.
- Set **Keeps its answer as** to `game`.

![The board, a tool that takes turns](walkthrough/06.webp)

### 7. Each move goes to the board

After a player's turn, the board's: a transition for each player.

- Select **Game** in the Library.
- Press **+ transition**.
- Set **Id** to `white-moves`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *White*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Board*.
- Select **Game** in the Library.
- Press **+ transition**.
- Set **Id** to `black-moves`.
- Under **When**, set **Kind** to *by*.
- Under **When**, set **Participant** to *Black*.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Board*.

### 8. The board says who plays next

After the board's turn, the context says what happens: the game ends when `game.over` is
true; otherwise whoever's turn `game.turn` says plays. Transitions are tried in their
order, so the end is checked first.

- Select **Game** in the Library.
- Press **+ transition**.
- Set **Id** to `over`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Board*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `game.over`.
- Under **Condition 2**, set **Value** to `true`.
- Under **Then**, set **Kind** to *end*.
- Under **Then**, set **Reason** to `the game is over`.
- Select **Game** in the Library.
- Press **+ transition**.
- Set **Id** to `white-to-play`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Board*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `game.turn`.
- Under **Condition 2**, set **Value** to `white`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *White*.
- Select **Game** in the Library.
- Press **+ transition**.
- Set **Id** to `black-to-play`.
- Under **When**, set **Kind** to *all of*.
- Under **Condition 1**, set **Kind** to *by*.
- Under **Condition 1**, set **Participant** to *Board*.
- Under **When**, press **+ condition**.
- Under **Condition 2**, set **Kind** to *context*.
- Under **Condition 2**, set **Key** to `game.turn`.
- Under **Condition 2**, set **Value** to `black`.
- Under **Then**, set **Kind** to *speaker*.
- Under **Then**, set **Participant** to *Black*.

![The board says who plays next](walkthrough/08.webp)

### 9. Twelve turns at most

Every turn is routed by a transition, so *otherwise* the conversation ends. Twelve turns
are six moves, three each; the result is the board's last turn, the game as it stands.

- Select **Game** in the Library.
- Under **Otherwise**, set **Kind** to *the conversation ends (no route)*.
- Set **Result** to *a participant's last turn*.
- Set **Whose last turn** to *Board*.
- Set **Most turns** to `12`.

### 10. What a run takes and gives

A run's input is how the game opens, as `text`; its output is the game, as the board left
it: an object, not text, as the board's turns are.

- Select **Flow settings** in the Library.
- Set **Input schema** to:

```json
{
  "type": "object",
  "required": ["text"],
  "properties": {
    "text": { "type": "string", "description": "How the game opens." }
  },
  "examples": [{ "text": "Let's play chess! Your move." }]
}
```

- Set **Output** to `{"game": "{result}"}`.

<!-- walkthrough: end -->
