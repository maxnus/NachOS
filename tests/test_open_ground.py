"""The open ground the in-game tools claim, `OpenGround` in `tools/_sandbox.py`, over the corpus's games at their
start."""

from pathlib import Path
from types import ModuleType

import numpy
import pytest
from s2clientprotocol import raw_pb2

from sc2nachos.gamemap import GameMap
from sc2nachos.geometry import Point
from sc2nachos.protocol import Recording
from support import PYLON_CORPUS_GAME, TOOLS, load_tool

CORPUS = sorted((Path(__file__).parent / "corpus").glob("*.sc2rec"))


@pytest.fixture(scope="module")
def sandbox() -> ModuleType:
    """The `tools/_sandbox.py` module."""
    return load_tool("_sandbox")


def _map_and_units_at_the_start(path: Path) -> tuple[GameMap, list[raw_pb2.Unit]]:
    """The map of the recorded game at `path` and the units of its first observation."""
    recording = Recording(path)
    info = next(exchange.response.game_info for exchange in recording if exchange.response.HasField("game_info"))
    first = next(exchange.response.observation for exchange in recording if exchange.response.HasField("observation"))
    return GameMap._from_game(info, first), list(first.observation.raw_data.units)


def _tiles_claimed(game_map: GameMap, center: Point, *, half_width: int, half_height: int) -> list[tuple[int, int]]:
    """Every tile of the rectangle claimed around `center`, counted from the placement grid's origin."""
    origin = game_map.placement.origin
    x = int(center.x) - origin.x
    y = int(center.y) - origin.y
    return [
        (column, row)
        for column in range(x - half_width, x + half_width + 1)
        for row in range(y - half_height, y + half_height + 1)
    ]


@pytest.mark.parametrize("path", CORPUS, ids=lambda path: path.stem)
def test_every_map_of_the_pool_has_the_largest_open_square_at_a_games_start(sandbox: ModuleType, path: Path) -> None:
    """A sweep that claims more than the map has stops as its game starts, which only a run in the game shows."""
    game_map, units = _map_and_units_at_the_start(path)
    open_ground = sandbox.OpenGround(game_map, units)
    assert open_ground.claim(game_map.start_location, sandbox.LARGEST_OPEN_SQUARE_HALF_WIDTH) in game_map.playable_area


def test_the_sandbox_map_has_no_open_square_of_the_next_size_up(sandbox: ModuleType) -> None:
    game_map, units = _map_and_units_at_the_start(PYLON_CORPUS_GAME)
    open_ground = sandbox.OpenGround(game_map, units)
    with pytest.raises(RuntimeError, match="no free ground 17 tiles wide and 17 tall is left"):
        open_ground.claim(game_map.start_location, sandbox.LARGEST_OPEN_SQUARE_HALF_WIDTH + 1)


def test_the_sandbox_map_has_the_ground_the_range_trials_across_claim(
    sandbox: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(TOOLS))
    sweep_combat = load_tool("sweep_combat")
    game_map, units = _map_and_units_at_the_start(PYLON_CORPUS_GAME)
    open_ground = sandbox.OpenGround(game_map, units)
    half_width = sweep_combat._ACROSS_GROUND_HALF_WIDTH
    half_height = sweep_combat._ACROSS_GROUND_HALF_HEIGHT
    across = open_ground.claim_rectangle(game_map.start_location, half_width=half_width, half_height=half_height)
    assert across in game_map.playable_area


class TestClaimRectangle:
    def test_the_rectangle_is_placeable_ground_with_no_unit_within_two_tiles(self, sandbox: ModuleType) -> None:
        game_map, units = _map_and_units_at_the_start(PYLON_CORPUS_GAME)
        center = sandbox.OpenGround(game_map, units).claim_rectangle(
            game_map.start_location, half_width=9, half_height=3
        )
        claimed = _tiles_claimed(game_map, center, half_width=9, half_height=3)
        placeable = numpy.asarray(game_map.placement.values)
        assert len(claimed) == 19 * 7
        assert all(placeable[tile] for tile in claimed)
        origin = game_map.placement.origin
        columns = [column for column, _ in claimed]
        rows = [row for _, row in claimed]
        for unit in units:
            x = int(unit.pos.x) - origin.x
            y = int(unit.pos.y) - origin.y
            assert not (min(columns) - 2 <= x <= max(columns) + 2 and min(rows) - 2 <= y <= max(rows) + 2)

    def test_a_second_claim_takes_none_of_the_first(self, sandbox: ModuleType) -> None:
        game_map, units = _map_and_units_at_the_start(PYLON_CORPUS_GAME)
        open_ground = sandbox.OpenGround(game_map, units)
        first = open_ground.claim_rectangle(game_map.start_location, half_width=9, half_height=3)
        second = open_ground.claim_rectangle(game_map.start_location, half_width=3, half_height=9)
        first_tiles = set(_tiles_claimed(game_map, first, half_width=9, half_height=3))
        assert not first_tiles & set(_tiles_claimed(game_map, second, half_width=3, half_height=9))

    def test_ground_released_is_claimed_again(self, sandbox: ModuleType) -> None:
        game_map, units = _map_and_units_at_the_start(PYLON_CORPUS_GAME)
        open_ground = sandbox.OpenGround(game_map, units)
        first = open_ground.claim_rectangle(game_map.start_location, half_width=9, half_height=3)
        open_ground.release(first)
        assert open_ground.claim_rectangle(game_map.start_location, half_width=9, half_height=3) == first
