"""The map as the game describes it, from maps drawn here and from the recorded games."""

from pathlib import Path

import numpy
import pytest
from s2clientprotocol import raw_pb2, sc2api_pb2

from sc2nachos.gamemap import GameMap, Ramp
from sc2nachos.gamemap._ramp import _NEIGHBORS8
from sc2nachos.geometry import Direction, Point, Rectangle, Tile, TileSet
from sc2nachos.ids import UnitTypeId
from sc2nachos.protocol import ProtocolError, Recording
from sc2nachos.units import Alliance
from support import make_bytes, make_game_info, make_observation, make_unit

CORPUS = sorted((Path(__file__).parent / "corpus").glob("*.sc2rec"))
_TOWNHALLS = {UnitTypeId.COMMAND_CENTER.game_id, UnitTypeId.HATCHERY.game_id, UnitTypeId.NEXUS.game_id}

# Six tiles wide, climbing a level over the middle four. The corner bytes give tile heights 8.0, 8.125, 8.625,
# 9.375, 9.875 and 10.0, and no tile has two corners a cliff apart.
_SLOPE = make_bytes(*[[191, 191, 193, 199, 205, 207, 207]] * 8)

# Twelve tiles wide: low ground, a ramp up, two columns of high ground at height 10, a ramp down and low ground again.
# The tile heights in bytes are 191, 191, 193, 198, 204, 207, 207, 204, 198, 193, 191 and 191.
_HIGH_GROUND_BETWEEN_TWO_RAMPS = "##~~~##~~~##"
_TWO_RAMPS = make_bytes(*[[191, 191, 191, 195, 201, 207, 207, 207, 201, 195, 191, 191]] * 5)

# Nineteen tiles wide: low ground, a ramp up, nine columns of high ground, rocks, a column of high ground beyond them, a
# ramp down and low ground. The tile heights in bytes are 191, 193, 198, 204, 207 eleven times, 204, 198, 193 and 191.
_HIGH_GROUND_BEYOND_ROCKS = "#~~~#########=#~~~#"
# Nineteen tiles wide and nine high: low ground, a ramp up, nine columns of high ground, a ramp down along the top row
# alone, and low ground beside it. A cliff runs up the high ground but for the top row, so from the start the left
# ramp is the nearer in a line and the right the nearer to walk.
_NEARER_IN_A_LINE_FARTHER_TO_WALK = ["##~~~#########~~~##", *["##~~~##.######....."] * 8]
_RAMPS_EITHER_SIDE_OF_A_WIDE_MAIN = make_bytes(*[[191, 191, 191, 195, 201, *[207] * 10, 201, 195, 191, 191]] * 9)
_RAMPS_EITHER_SIDE_OF_ROCKS = make_bytes(*[[191, 191, 195, 201, *[207] * 12, 201, 195, 191]] * 3)


class TestReadingAMap:
    def test_the_grids_read_the_map_the_way_up_it_is_drawn(self) -> None:
        # Sixteen across, so each row spans two bytes and a wrong bit order would move the open tile.
        game_map = GameMap(
            make_game_info(
                "................",
                "..........#.....",
                "................",
            ),
            start_location=Point((0.5, 0.5)),
        )
        assert game_map.pathing[Tile(10, 1)]
        assert game_map.placement[Tile(10, 1)]
        assert game_map.pathing.sum() == game_map.placement.sum() == 1

    def test_the_grids_cover_the_playable_area_and_read_closed_past_it(self) -> None:
        game_map = GameMap(make_game_info(*["#" * 8] * 6, playable=(1, 2, 7, 5)), start_location=Point((0.5, 0.5)))
        assert game_map.playable_area == Rectangle(1, 2, 6, 3)
        for grid in (game_map.pathing, game_map.placement, game_map.height):
            assert grid.bounds == game_map.playable_area
        assert game_map.pathing[Tile(1, 2)]
        # Open in the drawing, but outside the playable area.
        assert not game_map.pathing[Tile(0, 0)]
        assert not game_map.placement[Point((7.5, 4.5))]
        with pytest.raises(IndexError, match="lies outside"):
            _ = game_map.height[Tile(0, 0)]

    # 191, 207, 223 and 239 are the levels units stand on: 8, 10, 12 and 14.
    @pytest.mark.parametrize(
        ("byte", "height"), [(0, -15.875), (127, 0.0), (191, 8.0), (207, 10.0), (223, 12.0), (239, 14.0), (255, 16.0)]
    )
    def test_a_byte_of_height_is_an_eighth_with_127_at_zero(self, byte: int, height: float) -> None:
        game_map = GameMap(
            make_game_info("##", "##", heights=make_bytes([byte] * 2, [byte] * 2)), start_location=Point((0.5, 0.5))
        )
        assert game_map.height[Tile(0, 0)] == game_map.height_at(Point((0.3, 0.8))) == height

    def test_a_tile_on_a_ramp_is_as_high_as_its_corners_on_average(self) -> None:
        # The bytes are corner heights, so four tiles have five corners, each a quarter higher.
        heights = make_bytes(*[[191, 193, 195, 197, 199]] * 3)
        game_map = GameMap(
            make_game_info(*["#####"] * 3, playable=(0, 0, 4, 2), heights=heights), start_location=Point((0.5, 0.5))
        )
        assert [game_map.height[Tile(x, 0)] for x in range(4)] == [8.125, 8.375, 8.625, 8.875]
        assert game_map.height_at(Point((1.25, 0.5))) == 8.3125
        assert game_map.height_at(Point((1.0, 0.0))) == 8.25

    @pytest.mark.parametrize(
        ("rows", "height"),
        [
            # The top of a ramp beside the cliff it runs along: the corner on the cliff line is on the level below.
            ([[207, 207, 207], [207, 207, 207], [191, 207, 207]], 10.0),
            # The foot of a cliff: the corner on the cliff line is on the level above.
            ([[239, 239, 239], [239, 239, 239], [255, 239, 239]], 14.0),
            # Two corners on each level: the tile is on the upper one.
            ([[207, 207, 207], [207, 207, 207], [191, 191, 207]], 10.0),
        ],
    )
    def test_beside_a_cliff_a_tile_stands_on_the_side_most_of_its_corners_are_on(
        self, rows: list[list[int]], height: float
    ) -> None:
        game_map = GameMap(
            make_game_info(*["###"] * 3, playable=(0, 0, 2, 2), heights=make_bytes(*rows)),
            start_location=Point((0.5, 0.5)),
        )
        assert game_map.height[Tile(0, 0)] == height
        assert game_map.height_at(Point((0.1, 0.1))) == height

    def test_a_height_at_takes_a_point_and_not_a_tile(self) -> None:
        with pytest.raises(TypeError):
            GameMap(make_game_info(), start_location=Point((0.5, 0.5))).height_at(Tile(1, 1))  # pyright: ignore[reportArgumentType]

    def test_a_height_at_past_the_playable_area_raises(self) -> None:
        with pytest.raises(IndexError, match="lies outside"):
            GameMap(make_game_info(*["#" * 8] * 6, playable=(1, 2, 7, 5)), start_location=Point((0.5, 0.5))).height_at(
                Point((0.5, 0.5))
            )

    def test_this_players_start_location_is_the_one_it_was_given(self) -> None:
        game_map = GameMap(make_game_info(start_locations=((5.5, 2.5),)), start_location=Point((1.5, 1.5)))
        assert game_map.start_location == Point((1.5, 1.5))
        assert game_map.opponent_start_locations == (Point((5.5, 2.5)),)

    def test_a_game_starts_this_player_where_its_townhall_stands(self) -> None:
        townhalls = (
            make_unit(1, UnitTypeId.HATCHERY, at=(20.5, 30.5), alliance=Alliance.ENEMY),
            make_unit(2, UnitTypeId.NEXUS, at=(3.5, 4.5)),
        )
        observation = make_observation(0, units=(make_unit(3, UnitTypeId.PROBE), *townhalls))
        assert GameMap._from_game(make_game_info(), observation).start_location == Point((3.5, 4.5))

    def test_a_game_that_gives_this_player_no_townhall_starts_it_in_the_middle(self) -> None:
        info = make_game_info(*["#" * 8] * 6, playable=(1, 2, 7, 5))
        assert GameMap._from_game(info, make_observation(0)).start_location == Point((4.0, 3.5))

    def test_the_grids_refuse_writes_but_a_copy_does_not(self) -> None:
        game_map = GameMap(make_game_info(), start_location=Point((0.5, 0.5)))
        assert game_map.pathing.readonly
        with pytest.raises(TypeError, match="is read-only"):
            game_map.pathing[Tile(0, 0)] = False
        copy = game_map.pathing.copy()
        copy[Tile(0, 0)] = False
        assert game_map.pathing[Tile(0, 0)]

    def test_the_opponent_start_locations_are_the_ones_the_game_names(self) -> None:
        game_map = GameMap(make_game_info(start_locations=((5.5, 2.5),)), start_location=Point((0.5, 0.5)))
        assert game_map.opponent_start_locations == (Point((5.5, 2.5)),)

    def test_all_start_locations_are_this_players_then_the_opponents(self) -> None:
        game_map = GameMap(make_game_info(start_locations=((5.5, 2.5), (6.5, 6.5))), start_location=Point((0.5, 0.5)))
        assert game_map.all_start_locations == (Point((0.5, 0.5)), Point((5.5, 2.5)), Point((6.5, 6.5)))

    def test_a_ramp_climbing_along_x_is_oriented_east_three_wide_and_mirrors_no_offset(self) -> None:
        game_map = GameMap(make_game_info(*["#~~~~#"] * 3, heights=_SLOPE), start_location=Point((5.5, 1.5)))
        (ramp,) = game_map.ramps
        assert ramp.orientation is Direction.EAST
        assert ramp.width == 3
        with pytest.raises(ValueError, match="no diagonal"):
            ramp._point_at_offset_from_the_top((1.5, 1.5))

    @pytest.mark.parametrize(
        ("top", "width"),
        [
            pytest.param([Tile(20, 21), Tile(21, 20)], 2, id="two touching at a corner"),
            pytest.param([Tile(20, 22), Tile(22, 20)], 3, id="two with a tile between"),
            pytest.param([Tile(19, 22), Tile(20, 21), Tile(21, 20)], 3, id="three across"),
        ],
    )
    def test_a_ramps_width_is_how_many_tiles_its_top_spans_across_its_climb(self, top: list[Tile], width: int) -> None:
        bottom = [Tile(17, 18), Tile(18, 17)]
        ramp = Ramp(tiles=TileSet([*top, *bottom]), top=TileSet(top), bottom=TileSet(bottom))
        assert ramp.orientation is Direction.NORTH_EAST
        assert ramp.width == width

    def test_a_slope_a_unit_walks_but_cannot_build_on_is_a_ramp(self) -> None:
        game_map = GameMap(make_game_info(*["#~~~~#"] * 3, heights=_SLOPE), start_location=Point((0.5, 0.5)))
        (ramp,) = game_map.ramps
        assert set(ramp.tiles) == {Tile(x, y) for x in range(1, 5) for y in range(3)}
        assert set(ramp.top) == {Tile(4, y) for y in range(3)}
        assert set(ramp.bottom) == {Tile(1, y) for y in range(3)}
        assert ramp.top.center == Point((4.5, 1.5))

    def test_a_ramp_end_is_the_whole_row_where_the_row_is_not_quite_level(self) -> None:
        # The two corners on the left edge are a byte low, so the tile on them sits half a byte below the rest of its
        # row. Read exactly, the bottom of this ramp would be that one tile.
        heights = make_bytes(
            [207, 207, 207, 207, 207],
            [205, 205, 205, 205, 205],
            [199, 199, 199, 199, 199],
            [192, 193, 193, 193, 193],
            [190, 191, 191, 191, 191],
        )
        game_map = GameMap(make_game_info(*["~~~~"] * 4, heights=heights), start_location=Point((0.5, 0.5)))
        (ramp,) = game_map.ramps
        assert game_map.height[Tile(0, 0)] == game_map.height[Tile(1, 0)] - 0.0625
        assert set(ramp.bottom) == {Tile(x, 0) for x in range(4)}
        assert set(ramp.top) == {Tile(x, 3) for x in range(4)}

    def test_a_ramp_that_runs_diagonally_is_one_ramp(self) -> None:
        # No two of the three tiles share an edge, so connecting only across edges would find no ramp.
        game_map = GameMap(
            make_game_info("#~####", "##~###", "###~##", heights=_SLOPE), start_location=Point((0.5, 0.5))
        )
        (ramp,) = game_map.ramps
        assert set(ramp.tiles) == {Tile(1, 2), Tile(2, 1), Tile(3, 0)}

    def test_the_neighbors_a_ramp_joins_are_read_only(self) -> None:
        """Every api in the process shares them, so a write would reach every game's ramps."""
        assert not _NEIGHBORS8.flags.writeable

    def test_ground_that_climbs_no_level_is_no_ramp(self) -> None:
        # A bridge or a stand of trees, level throughout, and the first two tiles of the slope, 0.5 apart.
        assert not GameMap(make_game_info("####", "#~~#", "####"), start_location=Point((0.5, 0.5))).ramps
        assert not GameMap(make_game_info(*["#~~###"] * 3, heights=_SLOPE), start_location=Point((0.5, 0.5))).ramps

    def test_ramps_are_ordered_by_their_lower_left_tile(self) -> None:
        game_map = GameMap(
            make_game_info(*["#~~~~#"] * 3, "......", *["#~~~~#"] * 3, heights=_SLOPE), start_location=Point((0.5, 0.5))
        )
        assert [min(ramp.tiles) for ramp in game_map.ramps] == [Tile(1, 0), Tile(1, 4)]

    def test_the_main_ramp_is_the_ramp_out_of_the_starts_main(self) -> None:
        game_map = GameMap(make_game_info(*["#~~~~#"] * 3, heights=_SLOPE), start_location=Point((5.5, 1.5)))
        (ramp,) = game_map.ramps
        assert game_map._main_ramp_of(Point((5.5, 1.5))) is ramp

    def test_of_several_ramps_out_of_a_main_the_main_ramp_is_the_nearest_by_ground(self) -> None:
        game_map = GameMap(
            make_game_info(*[_HIGH_GROUND_BETWEEN_TWO_RAMPS] * 3, heights=_TWO_RAMPS, start_locations=((6.5, 1.5),)),
            start_location=Point((5.5, 1.5)),
        )
        left_ramp, right_ramp = game_map.ramps
        assert game_map._main_ramp_of(game_map.start_location) is left_ramp
        assert game_map._main_ramp_of(Point((6.5, 1.5))) is right_ramp

    def test_of_several_ramps_the_main_ramp_is_the_nearer_walk_not_the_nearer_in_a_line(self) -> None:
        game_map = GameMap(
            make_game_info(*_NEARER_IN_A_LINE_FARTHER_TO_WALK, heights=_RAMPS_EITHER_SIDE_OF_A_WIDE_MAIN),
            start_location=Point((10.5, 2.5)),
        )
        left_ramp, right_ramp = game_map.ramps
        main_start = game_map.start_location
        assert left_ramp.tiles.center.distance_to(main_start) < right_ramp.tiles.center.distance_to(main_start)
        assert game_map._main_ramp_of(game_map.start_location) is right_ramp

    def test_the_main_does_not_reach_across_rocks_whose_ground_is_buildable(self) -> None:
        rocks = GameMap(
            make_game_info(*[_HIGH_GROUND_BEYOND_ROCKS] * 3, heights=_RAMPS_EITHER_SIDE_OF_ROCKS),
            start_location=Point((10.5, 1.5)),
        )
        left_ramp, right_ramp = rocks.ramps
        assert rocks._main_ramp_of(rocks.start_location) is left_ramp
        open_ground = GameMap(
            make_game_info(*[_HIGH_GROUND_BEYOND_ROCKS.replace("=", "#")] * 3, heights=_RAMPS_EITHER_SIDE_OF_ROCKS),
            start_location=Point((10.5, 1.5)),
        )
        assert open_ground._main_ramp_of(open_ground.start_location) == right_ramp

    def test_a_ramp_up_from_the_start_is_not_its_main_ramp(self) -> None:
        game_map = GameMap(
            make_game_info(*[_HIGH_GROUND_BETWEEN_TWO_RAMPS] * 3, heights=_TWO_RAMPS), start_location=Point((0.5, 1.5))
        )
        assert len(game_map.ramps) == 2
        assert game_map._main_ramp_of(game_map.start_location) is None

    def test_a_start_on_a_ramp_or_on_closed_ground_or_with_no_ramp_or_off_the_map_has_no_main_ramp(self) -> None:
        on_a_ramp = GameMap(make_game_info(*["#~~~~#"] * 3, heights=_SLOPE), start_location=Point((2.5, 1.5)))
        assert on_a_ramp._main_ramp_of(on_a_ramp.start_location) is None
        on_closed_ground = GameMap(make_game_info("....", "....", "...."), start_location=Point((1.5, 1.5)))
        assert on_closed_ground._main_ramp_of(on_closed_ground.start_location) is None
        with_no_ramp = GameMap(make_game_info(), start_location=Point((0.5, 0.5)))
        assert with_no_ramp._main_ramp_of(with_no_ramp.start_location) is None
        off_the_map = GameMap(make_game_info(), start_location=Point((20.5, 0.5)))
        assert off_the_map._main_ramp_of(off_the_map.start_location) is None

    def test_a_point_that_is_no_start_location_has_no_main_ramp_to_ask_for(self) -> None:
        game_map = GameMap(make_game_info(start_locations=((5.5, 5.5),)), start_location=Point((0.5, 0.5)))
        assert game_map._main_ramp_of(Point((5.5, 5.5))) is game_map._main_ramp_of(Point((5.2, 5.8))) is None
        with pytest.raises(ValueError, match="no start location"):
            game_map._main_ramp_of(Point((3.5, 3.5)))

    def test_an_image_too_short_for_its_size_is_refused(self) -> None:
        info = make_game_info()
        info.start_raw.pathing_grid.data = info.start_raw.pathing_grid.data[:-1]
        with pytest.raises(ProtocolError, match="cannot be 7 bytes"):
            GameMap(info, start_location=Point((0.5, 0.5)))

    def test_a_playable_area_past_the_image_is_refused(self) -> None:
        with pytest.raises(ProtocolError, match="does not cover"):
            GameMap(make_game_info(playable=(0, 0, 9, 8)), start_location=Point((0.5, 0.5)))


def _start(path: Path) -> tuple[sc2api_pb2.ResponseGameInfo, sc2api_pb2.ResponseObservation]:
    """The map of a recorded game and its first observation."""
    info = None
    for exchange in Recording(path):
        response = exchange.response
        if response.HasField("game_info"):
            info = response.game_info
        elif response.HasField("observation"):
            assert info is not None, f"{path.name} has an observation before the map"
            return info, response.observation
    raise AssertionError(f"{path.name} holds no observation")


def _own_townhall(observation: sc2api_pb2.ResponseObservation) -> Point:
    """Where this player's townhall stood at the start."""
    return next(
        Point((unit.pos.x, unit.pos.y))
        for unit in observation.observation.raw_data.units
        if unit.alliance == raw_pb2.Alliance.Self and unit.unit_type in _TOWNHALLS
    )


@pytest.mark.parametrize("path", CORPUS, ids=lambda path: path.stem)
class TestARecordedMap:
    def test_every_unit_on_flat_ground_stands_at_its_height(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        for unit in observation.observation.raw_data.units:
            tile = Tile(int(unit.pos.x), int(unit.pos.y))
            around = {game_map.height[Tile(tile.x + dx, tile.y + dy)] for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            if not unit.is_flying and len(around) == 1:
                # Units stand up to a few hundredths below the ground, and the ground can sit a little above, by
                # 0.15 in Pylon's main base.
                position = Point((unit.pos.x, unit.pos.y))
                assert -0.03 < unit.pos.z - game_map.height_at(position) < 0.16
                assert game_map.height_at(position) == game_map.height[tile]

    def test_nothing_open_is_left_off_the_playable_area(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        for grid, image in (
            (game_map.pathing, info.start_raw.pathing_grid),
            (game_map.placement, info.start_raw.placement_grid),
        ):
            assert grid.sum() == int(numpy.unpackbits(numpy.frombuffer(image.data, dtype=numpy.uint8)).sum())

    def test_this_players_own_townhall_blocks_pathing_but_not_placement(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        townhall = _own_townhall(observation)
        assert not game_map.pathing[townhall]
        assert game_map.placement[townhall]

    def test_this_player_starts_at_its_own_townhall_which_no_opponent_start_location_is(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        assert game_map.opponent_start_locations
        assert game_map.start_location == _own_townhall(observation)
        assert game_map.start_location not in game_map.opponent_start_locations

    def test_a_ramp_is_walkable_ground_no_structure_can_stand_on(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        assert game_map.ramps
        for ramp in game_map.ramps:
            for tile in ramp.tiles:
                assert game_map.pathing[tile]
                assert not game_map.placement[tile]

    def test_a_ramp_climbs_one_level_and_no_more(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        for ramp in game_map.ramps:
            climb = game_map.height[min(ramp.top)] - game_map.height[min(ramp.bottom)]
            assert 1.0 <= climb < 2.0

    def test_a_ramp_has_two_ends_that_do_not_meet(self, path: Path) -> None:
        """Each end reaches a byte into a ramp that climbs at least half a level, so the ends cannot overlap."""
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        for ramp in game_map.ramps:
            assert ramp.top and ramp.bottom
            assert not set(ramp.top) & set(ramp.bottom)

    def test_each_main_ramp_is_the_pools_one_shape_and_the_nearest_to_its_start(self, path: Path) -> None:
        """Every main of the pool is left by one 16-tile ramp, two tiles across its top and its bottom, climbing along a
        diagonal."""
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        diagonals = {Direction.NORTH_EAST, Direction.NORTH_WEST, Direction.SOUTH_WEST, Direction.SOUTH_EAST}
        for start in game_map.all_start_locations:
            ramp = game_map._main_ramp_of(start)
            assert ramp is not None
            assert (len(ramp.tiles), len(ramp.top), len(ramp.bottom)) == (16, 2, 2)
            assert ramp.orientation in diagonals
            assert ramp.width == 2
            top_tile_offset = ramp._point_at_offset_from_the_top((0.5, -0.5))
            assert Tile.at(top_tile_offset) in ramp.top
            assert ramp is min(game_map.ramps, key=lambda each: each.top.center.distance_to(start))

    def test_a_ramp_leads_out_of_this_players_own_base(self, path: Path) -> None:
        info, observation = _start(path)
        game_map = GameMap._from_game(info, observation)
        townhall = _own_townhall(observation)
        assert min(ramp.top.center.distance_to(townhall) for ramp in game_map.ramps) < 20
