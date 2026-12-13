# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The chess flow's tools: the moves a board allows, and playing one.

Neither keeps anything between calls: the board is given, as FEN (one line that says
where every piece is and whose turn it is). The flow keeps it in the conversation's
context, so games running at once never share one.
"""

from typing import TypedDict

import chess


class Game(TypedDict):
    """The game after a move: what the flow keeps, and routes on."""

    board: str
    turn: str
    over: bool
    note: str


def legal_moves(board: str) -> list[str]:
    """List every legal move, as UCI (e2e4), for the side to play on a board given as FEN."""
    return [move.uci() for move in chess.Board(board).legal_moves]


def make_move(board: str, move: str) -> Game:
    """Play a move (UCI or SAN) on a board given as FEN; one that is not legal changes nothing."""
    position = chess.Board(board)
    side = _side(position)
    said = move.strip().strip("`*\"'.")
    try:
        played = position.parse_san(said)  # reads UCI too
    except ValueError:
        played = chess.Move.null()
    if played == chess.Move.null():  # a pass ("0000") reads as a move, and is not one to make
        note = f"{said[:40]!r} is not a legal move for {side}: the board is as it was."
        return _game(position, note)
    note = f"{side} played {position.san(played)} ({played.uci()})."
    position.push(played)
    outcome = position.outcome()
    if outcome is not None:
        note += f" {outcome.termination.name.replace('_', ' ').capitalize()}: {outcome.result()}."
    return _game(position, note)


def _side(position: chess.Board) -> str:
    return chess.COLOR_NAMES[position.turn]


def _game(position: chess.Board, note: str) -> Game:
    return {
        "board": position.fen(),
        "turn": _side(position),
        "over": position.is_game_over(),
        "note": note,
    }
