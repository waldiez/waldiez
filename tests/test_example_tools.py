# SPDX-License-Identifier: Apache-2.0
"""The examples' own tools (``examples/<name>/tools.py``), called as their flows call them."""

import chess
import pytest
from pydantic import JsonValue

from scripts.notebooks import EXAMPLES
from tests.conftest import obj
from waldiez.engine.tools import Toolset
from waldiez.flow import load
from waldiez.tools import resolve


@pytest.fixture(name="board")
def chess_tools() -> dict[str, Toolset]:
    """The chess flow's tools, by name."""
    folder = EXAMPLES / "chess-game"
    return resolve(load(folder / "chess-game.waldiez").flow, folder=folder)


async def played(tools: dict[str, Toolset], *moves: str) -> dict[str, JsonValue]:
    """The game after ``moves``, each made on the board the one before left."""
    game: dict[str, JsonValue] = {"board": chess.STARTING_FEN}
    for move in moves:
        args = {"board": game["board"], "move": move}
        game = obj(await tools["make_move"].call("make_move", args))
    return game


async def test_chess_lists_the_legal_moves(board: dict[str, Toolset]) -> None:
    moves = await board["legal_moves"].call("legal_moves", {"board": chess.STARTING_FEN})
    assert isinstance(moves, list)
    assert {"e2e4", "g1f3"} < set(moves)
    assert "e2e5" not in moves


async def test_chess_plays_a_move_and_turns_the_board(board: dict[str, Toolset]) -> None:
    game = await played(board, " `e2e4`.\n")
    assert (game["turn"], game["over"]) == ("black", False)
    assert game["note"] == "white played e4 (e2e4)."
    assert (await played(board, "e2e4", "Nf6"))["note"] == "black played Nf6 (g8f6)."


@pytest.mark.parametrize("move", ["e2e5", "e7e5", "I play e4", "", "0000", "--"])
async def test_chess_leaves_the_board_on_a_move_that_is_not_legal(
    board: dict[str, Toolset], move: str
) -> None:
    game = await played(board, move)
    assert (game["board"], game["turn"], game["over"]) == (chess.STARTING_FEN, "white", False)
    assert "is not a legal move for white" in str(game["note"])


async def test_chess_says_when_the_game_is_over(board: dict[str, Toolset]) -> None:
    game = await played(board, "f2f3", "e7e5", "g2g4", "d8h4")
    assert (game["turn"], game["over"]) == ("white", True)
    assert game["note"] == "black played Qh4# (d8h4). Checkmate: 0-1."
