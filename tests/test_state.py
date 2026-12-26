"""The state beyond the units: the score, the counters, the map's current state, and what happened."""

from contextlib import closing
from itertools import count
from typing import Any, cast

import pytest
from s2clientprotocol import common_pb2, data_pb2, debug_pb2, raw_pb2, sc2api_pb2, score_pb2

from sc2nachos import Api, GameTime, NotPlayingError
from sc2nachos.events import AnyChatEvent, OwnActionEvent, OwnChatEvent
from sc2nachos.gamedata import GameData, Resources
from sc2nachos.gamemap import GameMap
from sc2nachos.geometry import Point, Tile
from sc2nachos.ids import AbilityId, EffectId, UncuratedIdError, UnitTypeId, UpgradeId
from sc2nachos.ids.raw import RawAbilityId, RawEffectId, RawUpgradeId
from sc2nachos.match import Computer, Difficulty, Participant, Race, Result
from sc2nachos.protocol import Client, ProtocolError, Status, WebSocketTransport
from sc2nachos.run import GameProcess, MapFile, MapNotFoundError
from sc2nachos.state import (
    AutocastToggle,
    CameraMove,
    CategoryScore,
    Effect,
    Research,
    Supply,
    UiUnitCounts,
    UnitAction,
    ValueScore,
    VitalScore,
)
from sc2nachos.state._state import _State
from sc2nachos.units import Alliance, NotReportedError, Unit, Units
from support import (
    FakeTransport,
    RealGame,
    game_id_of,
    make_bits,
    make_bytes,
    make_game_info,
    make_observation,
    make_order,
    make_response,
    make_tables,
    make_tracker,
    make_unit,
    record,
)

_TABLES = make_tables(
    data_pb2.UnitTypeData(unit_id=UnitTypeId.ZERGLING.game_id, food_required=0.5),
    data_pb2.UnitTypeData(unit_id=UnitTypeId.BANELING.game_id, food_required=0.5),
    data_pb2.UnitTypeData(unit_id=UnitTypeId.ROACH.game_id, food_required=2),
)
_ENEMY = Alliance.ENEMY


class _Game:
    """A game on an eight by eight map, taking in observations one at a time."""

    def __init__(self, game_info: sc2api_pb2.ResponseGameInfo | None = None, tables: GameData = _TABLES) -> None:
        self.tracker = make_tracker(tables)
        self.map = GameMap(game_info or make_game_info(), start_location=Point((0.5, 0.5)))

    def observe(self, step: int = 0, **fields: Any) -> _State:
        observation = make_observation(step, **fields)
        self.tracker.update(observation.observation.raw_data, step)
        return _State(observation, self.tracker, self.map)


def _row(
    unit_type: UnitTypeId, *, structure: bool = False, minerals: int = 0, build_time: float = 0.0
) -> data_pb2.UnitTypeData:
    """A unit type's row, a structure or not, at its price in minerals, made in `build_time` steps."""
    attribute = data_pb2.Attribute.Structure if structure else data_pb2.Attribute.Biological
    return data_pb2.UnitTypeData(
        unit_id=unit_type.game_id, attributes=[attribute], mineral_cost=minerals, build_time=build_time
    )


# At the build times of the game's tables, a void ray's no whole number of steps.
_MAKING_TABLES = make_tables(
    _row(UnitTypeId.MARINE, minerals=50, build_time=400.0),
    _row(UnitTypeId.BARRACKS, structure=True, minerals=150, build_time=1040.0),
    *(
        _row(reactor, structure=True, minerals=50, build_time=800.0)
        for reactor in (UnitTypeId.REACTOR_BARRACKS, UnitTypeId.REACTOR_FACTORY, UnitTypeId.REACTOR_STARPORT)
    ),
    _row(UnitTypeId.SCV, minerals=50, build_time=272.0),
    _row(UnitTypeId.SUPPLY_DEPOT, structure=True, minerals=100, build_time=480.0),
    _row(UnitTypeId.REFINERY, structure=True, minerals=75, build_time=480.0),
    _row(UnitTypeId.COMMAND_CENTER, structure=True, minerals=400, build_time=1590.0),
    _row(UnitTypeId.ORBITAL_COMMAND, structure=True, minerals=550, build_time=560.0),
    _row(UnitTypeId.HATCHERY, structure=True, minerals=300, build_time=1590.0),
    _row(UnitTypeId.LAIR, structure=True, minerals=450, build_time=1280.0),
    _row(UnitTypeId.LARVA),
    _row(UnitTypeId.EGG),
    _row(UnitTypeId.DRONE, minerals=50, build_time=272.0),
    _row(UnitTypeId.ZERGLING, minerals=25, build_time=384.0),
    _row(UnitTypeId.BANELING_COCOON),
    _row(UnitTypeId.BANELING, minerals=50, build_time=320.0),
    _row(UnitTypeId.ZEALOT, minerals=100, build_time=608.0),
    _row(UnitTypeId.PYLON, structure=True, minerals=100, build_time=400.0),
    _row(UnitTypeId.STARGATE, structure=True, minerals=150, build_time=960.0),
    _row(UnitTypeId.VOID_RAY, minerals=250, build_time=963.2),
    _row(UnitTypeId.SPAWNING_POOL, structure=True, minerals=200, build_time=1040.0),
    # As the game's row gives it: no build time, though a merge takes 192 steps (in game).
    _row(UnitTypeId.ARCHON),
    _row(UnitTypeId.SIEGE_TANK, minerals=150),
    _row(UnitTypeId.SIEGE_TANK_SIEGED, minerals=150),
    _row(UnitTypeId.ENGINEERING_BAY, structure=True, minerals=125),
    abilities=[
        data_pb2.AbilityData(ability_id=AbilityId.BARRACKS_TRAIN_MARINE.game_id),
        data_pb2.AbilityData(ability_id=AbilityId.STARGATE_TRAIN_VOID_RAY.game_id),
        data_pb2.AbilityData(ability_id=AbilityId.BUILD_REACTOR.game_id, is_building=True),
        data_pb2.AbilityData(
            ability_id=AbilityId.SCV_BUILD_SUPPLY_DEPOT.game_id,
            target=data_pb2.AbilityData.Target.Point,
            is_building=True,
        ),
        data_pb2.AbilityData(
            ability_id=AbilityId.SCV_BUILD_REFINERY.game_id,
            target=data_pb2.AbilityData.Target.Unit,
            is_building=True,
        ),
        data_pb2.AbilityData(ability_id=AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND.game_id),
        data_pb2.AbilityData(ability_id=AbilityId.HATCHERY_MORPH_LAIR.game_id),
        data_pb2.AbilityData(ability_id=AbilityId.LARVA_MORPH_DRONE.game_id),
        data_pb2.AbilityData(
            ability_id=AbilityId.DRONE_MORPH_SPAWNING_POOL.game_id,
            target=data_pb2.AbilityData.Target.Point,
            is_building=True,
        ),
        data_pb2.AbilityData(ability_id=AbilityId.ZERGLING_MORPH_BANELING.game_id),
        data_pb2.AbilityData(ability_id=RawAbilityId.SiegeMode_SiegeMode),
        data_pb2.AbilityData(ability_id=AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1.game_id),
        data_pb2.AbilityData(ability_id=AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_ARMOR_1.game_id),
    ],
    upgrades=[
        data_pb2.UpgradeData(
            upgrade_id=UpgradeId.TERRAN_INFANTRY_WEAPONS_1.game_id,
            mineral_cost=100,
            vespene_cost=100,
            research_time=2560.0,
        ),
        data_pb2.UpgradeData(
            upgrade_id=UpgradeId.TERRAN_INFANTRY_ARMOR_1.game_id,
            mineral_cost=100,
            vespene_cost=100,
            research_time=2560.0,
        ),
    ],
)


def _done(tag: int, unit_type: UnitTypeId, *orders: raw_pb2.UnitOrder, **fields: Any) -> raw_pb2.Unit:
    """One of this player's finished units of `unit_type`, carrying out `orders`."""
    return make_unit(tag, unit_type, orders=orders, build_progress=1.0, **fields)


def _made(state: _State, unit_type: UnitTypeId) -> list[tuple[int | None, int | None, float]]:
    """For each `unit_type` in production, the tag of what makes it and of the unit itself, and its progress."""
    return [
        (
            None if item.producer is None else item.producer.tag,
            None if item.unit is None else item.unit.tag,
            item.fraction,
        )
        for item in state.production.of_types({unit_type})
    ]


def _positions(state: _State, unit_type: UnitTypeId) -> list[Point | None]:
    """Where each `unit_type` in production stands or is to stand."""
    return [item.position for item in state.production.of_types({unit_type})]


def _timed(state: _State, unit_type: UnitTypeId) -> list[tuple[float, float]]:
    """For each `unit_type` in production, the steps the whole of it takes and the steps it has left."""
    return [(item.total_time.steps, item.time_left.steps) for item in state.production.of_types({unit_type})]


class TestProduction:
    def test_each_train_a_structure_shows_is_one_made_by_it_with_its_time_left(self) -> None:
        train = AbilityId.BARRACKS_TRAIN_MARINE
        state = _Game(tables=_MAKING_TABLES).observe(
            units=[
                _done(
                    1,
                    UnitTypeId.BARRACKS,
                    make_order(train, progress=0.5),
                    make_order(train, progress=0.25),
                    add_on_tag=2,
                ),
                _done(2, UnitTypeId.REACTOR_BARRACKS),
            ]
        )
        assert _made(state, UnitTypeId.MARINE) == [(1, None, 0.5), (1, None, 0.25)]
        assert _timed(state, UnitTypeId.MARINE) == [(400, 200), (400, 300)]

    def test_a_train_queued_behind_another_has_all_its_time_left(self) -> None:
        train = AbilityId.BARRACKS_TRAIN_MARINE
        state = _Game(tables=_MAKING_TABLES).observe(
            units=[_done(1, UnitTypeId.BARRACKS, make_order(train, progress=0.5), make_order(train))]
        )
        assert _timed(state, UnitTypeId.MARINE) == [(400, 200), (400, 400)]

    def test_a_train_whose_build_time_is_no_whole_step_takes_it_rounded_up(self) -> None:
        """The progress is the steps done over the tables' 963.2, sent as a 32-bit float; the void ray comes out after
        964 (in game)."""
        train = AbilityId.STARGATE_TRAIN_VOID_RAY
        game = _Game(tables=_MAKING_TABLES)
        begun = game.observe(units=[_done(1, UnitTypeId.STARGATE, make_order(train, progress=1 / 963.2))])
        assert _timed(begun, UnitTypeId.VOID_RAY) == [(964, 963)]
        ending = game.observe(962, units=[_done(1, UnitTypeId.STARGATE, make_order(train, progress=963 / 963.2))])
        assert _timed(ending, UnitTypeId.VOID_RAY) == [(964, 1)]

    def test_an_egg_is_what_it_becomes_made_by_the_egg_with_its_time_left(self) -> None:
        state = _Game(tables=_MAKING_TABLES).observe(
            units=[_done(1, UnitTypeId.EGG, make_order(AbilityId.LARVA_MORPH_DRONE, progress=0.375))]
        )
        assert _made(state, UnitTypeId.DRONE) == [(1, None, 0.375)]
        assert _timed(state, UnitTypeId.DRONE) == [(272, 170)]
        assert _made(state, UnitTypeId.EGG) == []

    def test_a_worker_on_its_way_to_build_is_one_until_the_structure_stands_which_its_builder_makes(self) -> None:
        build = make_order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, at=(20.0, 20.0))
        game = _Game(tables=_MAKING_TABLES)
        walking = game.observe(units=[_done(1, UnitTypeId.SCV, build, at=(10.0, 10.0))])
        assert _made(walking, UnitTypeId.SUPPLY_DEPOT) == [(1, None, 0.0)]
        assert _timed(walking, UnitTypeId.SUPPLY_DEPOT) == [(480, 480)]
        depot = make_unit(2, UnitTypeId.SUPPLY_DEPOT, at=(20.0, 20.0), build_progress=0.25)
        building = game.observe(16, units=[_done(1, UnitTypeId.SCV, build, at=(19.0, 20.0)), depot])
        assert _made(building, UnitTypeId.SUPPLY_DEPOT) == [(1, 2, 0.25)]
        assert _timed(building, UnitTypeId.SUPPLY_DEPOT) == [(480, 360)]

    def test_a_build_stands_where_its_order_is_aimed_until_the_structure_stands_there(self) -> None:
        build = make_order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, at=(20.0, 20.0))
        game = _Game(tables=_MAKING_TABLES)
        walking = game.observe(units=[_done(1, UnitTypeId.SCV, build, at=(10.0, 10.0))])
        assert _positions(walking, UnitTypeId.SUPPLY_DEPOT) == [Point((20.0, 20.0))]
        depot = make_unit(2, UnitTypeId.SUPPLY_DEPOT, at=(20.0, 20.0), build_progress=0.25)
        building = game.observe(16, units=[_done(1, UnitTypeId.SCV, build, at=(19.0, 20.0)), depot])
        assert _positions(building, UnitTypeId.SUPPLY_DEPOT) == [Point((20.0, 20.0))]

    def test_each_of_a_worker_s_builds_not_begun_stands_where_its_own_order_is_aimed(self) -> None:
        first = make_order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, at=(20.0, 20.0))
        second = make_order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, at=(30.0, 24.0))
        state = _Game(tables=_MAKING_TABLES).observe(units=[_done(1, UnitTypeId.SCV, first, second)])
        assert _positions(state, UnitTypeId.SUPPLY_DEPOT) == [Point((20.0, 20.0)), Point((30.0, 24.0))]

    def test_a_refinery_not_begun_stands_where_the_geyser_its_order_is_aimed_at_does(self) -> None:
        geyser = make_unit(7, UnitTypeId.VESPENE_GEYSER, at=(31.5, 27.5), alliance=Alliance.NEUTRAL)
        build = make_order(AbilityId.SCV_BUILD_REFINERY, at_unit_tag=7)
        state = _Game(tables=_MAKING_TABLES).observe(units=[_done(1, UnitTypeId.SCV, build), geyser])
        assert _positions(state, UnitTypeId.REFINERY) == [Point((31.5, 27.5))]

    def test_a_refinery_whose_geyser_the_game_reports_under_no_tag_stands_nowhere_known(self) -> None:
        build = make_order(AbilityId.SCV_BUILD_REFINERY, at_unit_tag=7)
        state = _Game(tables=_MAKING_TABLES).observe(units=[_done(1, UnitTypeId.SCV, build)])
        assert _positions(state, UnitTypeId.REFINERY) == [None]

    def test_a_train_and_a_morph_are_aimed_at_nothing_and_stand_nowhere(self) -> None:
        state = _Game(tables=_MAKING_TABLES).observe(
            units=[
                _done(1, UnitTypeId.BARRACKS, make_order(AbilityId.BARRACKS_TRAIN_MARINE, progress=0.5)),
                _done(2, UnitTypeId.EGG, make_order(AbilityId.LARVA_MORPH_DRONE, progress=0.375)),
            ]
        )
        assert _positions(state, UnitTypeId.MARINE) == [None]
        assert _positions(state, UnitTypeId.DRONE) == [None]

    def test_a_structure_going_up_by_itself_stands_where_it_is(self) -> None:
        pylon = make_unit(1, UnitTypeId.PYLON, at=(14.0, 18.0), build_progress=0.5)
        state = _Game(tables=_MAKING_TABLES).observe(units=[pylon])
        assert _positions(state, UnitTypeId.PYLON) == [Point((14.0, 18.0))]

    def test_a_structure_nobody_builds_goes_up_by_itself(self) -> None:
        pylon = make_unit(1, UnitTypeId.PYLON, build_progress=0.5)
        state = _Game(tables=_MAKING_TABLES).observe(units=[pylon])
        assert _made(state, UnitTypeId.PYLON) == [(None, 1, 0.5)]
        assert _timed(state, UnitTypeId.PYLON) == [(400, 200)]

    def test_a_zerg_structure_going_up_is_made_by_the_drone_that_became_it(self) -> None:
        build = make_order(AbilityId.DRONE_MORPH_SPAWNING_POOL, at=(20.5, 20.5))
        game = _Game(tables=_MAKING_TABLES)
        game.observe(units=[_done(1, UnitTypeId.DRONE, build, at=(19.0, 20.5))])
        pool = make_unit(2, UnitTypeId.SPAWNING_POOL, at=(20.5, 20.5), build_progress=0.25)
        state = game.observe(16, units=[pool])
        assert _made(state, UnitTypeId.SPAWNING_POOL) == [(1, 2, 0.25)]
        assert _timed(state, UnitTypeId.SPAWNING_POOL) == [(1040, 780)]

    def test_an_add_on_is_one_by_its_order_until_it_stands_which_then_is(self) -> None:
        """As the game shows it: the host's order is aimed at the host's own center, and the host names its add-on
        only once the add-on is finished (in game)."""
        game = _Game(tables=_MAKING_TABLES)
        build = make_order(AbilityId.BUILD_REACTOR, at=(20.5, 20.5))
        ordered = game.observe(units=[_done(1, UnitTypeId.BARRACKS, build, at=(20.5, 20.5))])
        assert _made(ordered, UnitTypeId.REACTOR_BARRACKS) == [(1, None, 0.0)]
        assert _timed(ordered, UnitTypeId.REACTOR_BARRACKS) == [(800, 800)]
        going_up = game.observe(
            16,
            units=[
                _done(1, UnitTypeId.BARRACKS, build, at=(20.5, 20.5)),
                make_unit(2, UnitTypeId.REACTOR_BARRACKS, at=(23.0, 20.0), build_progress=0.125),
            ],
        )
        assert _made(going_up, UnitTypeId.REACTOR_BARRACKS) == [(1, 2, 0.125)]
        assert _timed(going_up, UnitTypeId.REACTOR_BARRACKS) == [(800, 700)]
        standing = game.observe(
            32,
            units=[
                _done(1, UnitTypeId.BARRACKS, at=(20.5, 20.5), add_on_tag=2),
                _done(2, UnitTypeId.REACTOR_BARRACKS, at=(23.0, 20.0)),
            ],
        )
        assert _made(standing, UnitTypeId.REACTOR_BARRACKS) == []

    def test_a_structure_morphing_is_what_it_becomes_at_its_morph_progress(self) -> None:
        game = _Game(tables=_MAKING_TABLES)
        game.observe(0, units=[_done(1, UnitTypeId.COMMAND_CENTER)])
        morph = make_order(AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND)
        state = game.observe(140, units=[_done(1, UnitTypeId.COMMAND_CENTER, morph)])
        assert _made(state, UnitTypeId.ORBITAL_COMMAND) == [(1, None, 0.25)]
        assert _timed(state, UnitTypeId.ORBITAL_COMMAND) == [(560, 420)]

    def test_a_cocoon_is_what_it_becomes_at_its_morph_progress(self) -> None:
        game = _Game(tables=_MAKING_TABLES)
        game.observe(0, units=[_done(1, UnitTypeId.ZERGLING)])
        morph = make_order(AbilityId.ZERGLING_MORPH_BANELING)
        state = game.observe(80, units=[_done(1, UnitTypeId.BANELING_COCOON, morph)])
        assert _made(state, UnitTypeId.BANELING) == [(1, None, 0.25)]
        assert _timed(state, UnitTypeId.BANELING) == [(320, 240)]

    def test_a_morph_under_way_in_the_first_observation_was_not_seen_to_begin(self) -> None:
        """No game has one, since a game's first observation shows nothing morphing."""
        morph = make_order(AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND)
        state = _Game(tables=_MAKING_TABLES).observe(units=[_done(1, UnitTypeId.COMMAND_CENTER, morph)])
        with pytest.raises(NotReportedError, match="not seen to begin"):
            _ = state.production

    def test_a_lair_still_showing_its_morph_in_its_last_step_is_one_lair_going_up(self) -> None:
        """A hatchery reads a lair, unfinished, a step before it is done, and still shows the lair morph (in game)."""
        morph = make_order(AbilityId.HATCHERY_MORPH_LAIR)
        game = _Game(tables=_MAKING_TABLES)
        game.observe(0, units=[_done(1, UnitTypeId.HATCHERY)])
        game.observe(1, units=[_done(1, UnitTypeId.HATCHERY, morph)])
        state = game.observe(1279, units=[make_unit(1, UnitTypeId.LAIR, orders=[morph], build_progress=1279 / 1280)])
        assert _made(state, UnitTypeId.LAIR) == [(None, 1, pytest.approx(1279 / 1280))]
        assert _timed(state, UnitTypeId.LAIR) == [(1280, 1)]

    def test_a_unit_warping_in_is_one_made_by_nothing_slow_or_fast_by_how_far_it_has_risen(self) -> None:
        """One far from any warp gate rises 1/256 a step and is done after 256 steps; one among warp gates rises 1/80 a
        step and is done a step after it reads 80/80 (in game). Its row, which a zealot's gives a gateway's time and an
        adept's none here, plays no part."""
        game = _Game(tables=_MAKING_TABLES)
        game.observe(0)
        slow = make_unit(1, UnitTypeId.ZEALOT, build_progress=10 / 256)
        fast = make_unit(2, UnitTypeId.ADEPT, build_progress=10 / 80)
        state = game.observe(10, units=[slow, fast])
        assert _made(state, UnitTypeId.ZEALOT) == [(None, 1, 10 / 256)]
        assert _timed(state, UnitTypeId.ZEALOT) == [(256, 246)]
        assert _made(state, UnitTypeId.ADEPT) == [(None, 2, 10 / 80)]
        assert _timed(state, UnitTypeId.ADEPT) == [(81, 71)]

    def test_a_unit_warping_in_in_the_first_observation_was_not_seen_to_begin(self) -> None:
        """No game has one, since a game's first observation shows nothing warping in."""
        state = _Game(tables=_MAKING_TABLES).observe(units=[make_unit(1, UnitTypeId.ZEALOT, build_progress=0.5)])
        with pytest.raises(NotReportedError, match="not seen to begin"):
            _ = state.production

    def test_an_archon_merging_is_one_made_by_nothing_in_the_time_it_takes(self) -> None:
        """First listed at 0, it rises 1/192 a step, and its row gives no time (in game)."""
        state = _Game(tables=_MAKING_TABLES).observe(units=[make_unit(1, UnitTypeId.ARCHON, build_progress=0.5)])
        assert _made(state, UnitTypeId.ARCHON) == [(None, 1, 0.5)]
        assert _timed(state, UnitTypeId.ARCHON) == [(192, 96)]

    def test_a_free_order_that_makes_a_form_is_none(self) -> None:
        siege = make_order(RawAbilityId.SiegeMode_SiegeMode)
        state = _Game(tables=_MAKING_TABLES).observe(units=[_done(1, UnitTypeId.SIEGE_TANK_SIEGED, siege)])
        assert _made(state, UnitTypeId.SIEGE_TANK_SIEGED) == []

    def test_an_enemys_production_is_none(self) -> None:
        enemy = make_unit(1, UnitTypeId.ZEALOT, build_progress=0.5, alliance=_ENEMY)
        state = _Game(tables=_MAKING_TABLES).observe(units=[enemy])
        assert _made(state, UnitTypeId.ZEALOT) == []

    def test_each_research_running_or_queued_is_one_by_upgrade_with_its_structure_progress_and_time(self) -> None:
        weapons = make_order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, progress=0.25)
        armor = make_order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_ARMOR_1)
        bays = [_done(1, UnitTypeId.ENGINEERING_BAY, weapons, armor), _done(2, UnitTypeId.ENGINEERING_BAY)]
        researches = _Game(tables=_MAKING_TABLES).observe(units=bays).production.researches
        assert [
            (upgrade, research.unit.tag, research.total_time.steps, research.time_left.steps, research.fraction)
            for upgrade, research in researches.items()
        ] == [
            (UpgradeId.TERRAN_INFANTRY_WEAPONS_1, 1, 2560, 1920, 0.25),
            (UpgradeId.TERRAN_INFANTRY_ARMOR_1, 1, 2560, 2560, 0.0),
        ]
        assert all(upgrade is research.product for upgrade, research in researches.items())
        assert UpgradeId.TERRAN_INFANTRY_WEAPONS_2 not in researches

    def test_the_researches_cannot_be_changed_through_what_is_handed_out(self) -> None:
        weapons = make_order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, progress=0.25)
        state = _Game(tables=_MAKING_TABLES).observe(units=[_done(1, UnitTypeId.ENGINEERING_BAY, weapons)])
        handed_out = cast("dict[UpgradeId, Research]", state.production.researches)
        with pytest.raises(TypeError):
            del handed_out[UpgradeId.TERRAN_INFANTRY_WEAPONS_1]
        assert UpgradeId.TERRAN_INFANTRY_WEAPONS_1 in state.production.researches


class TestScore:
    def test_every_amount_is_read_as_the_game_reports_it(self) -> None:
        values = count(1)
        details = score_pb2.ScoreDetails()
        for field in score_pb2.ScoreDetails.DESCRIPTOR.fields:
            if field.message_type is None:
                setattr(details, field.name, next(values))
            else:
                for part in field.message_type.fields:
                    setattr(getattr(details, field.name), part.name, next(values))
        score = _Game().observe(score=score_pb2.Score(score=12345, score_details=details)).score

        assert score.score == 12345
        assert (score.total_value, score.killed_value) == (
            ValueScore(details.total_value_units, details.total_value_structures),
            ValueScore(details.killed_value_units, details.killed_value_structures),
        )
        assert (score.collected, score.collection_rate, score.spent) == (
            Resources(details.collected_minerals, details.collected_vespene),
            Resources(details.collection_rate_minerals, details.collection_rate_vespene),
            Resources(details.spent_minerals, details.spent_vespene),
        )
        # The scalar fields are all read above or in the test below, except the APM.
        singles = {field.name for field in score_pb2.ScoreDetails.DESCRIPTOR.fields if field.message_type is None}
        assert len(singles) == 14
        for field in score_pb2.ScoreDetails.DESCRIPTOR.fields:
            if field.message_type is not None:
                expected = getattr(details, field.name)
                parts = tuple(getattr(expected, part.name) for part in field.message_type.fields)
                expected = CategoryScore(*parts) if len(parts) == 5 else VitalScore(*parts)
                assert getattr(score, field.name) == expected, field.name

    def test_the_idle_times_are_in_steps(self) -> None:
        """Measured in game: two idle drones add 20 to the idle worker time over 160 steps."""
        details = score_pb2.ScoreDetails(idle_production_time=10.0, idle_worker_time=20.0)
        score = _Game().observe(score=score_pb2.Score(score_details=details)).score
        assert (score.idle_production_time.steps, score.idle_worker_time.steps) == (160, 320)

    def test_a_split_amount_totals_its_parts(self) -> None:
        assert CategoryScore(1.0, 2.0, 3.0, 4.0, 5.0).total == 15.0
        assert VitalScore(10.0, 20.0, 5.0).total == 35.0
        assert ValueScore(100.0, 400.0).total == 500.0


class TestCounters:
    def test_the_counters_are_the_players(self) -> None:
        common = sc2api_pb2.PlayerCommon(
            minerals=375,
            vespene=120,
            food_cap=46,
            food_used=31,
            food_army=12,
            food_workers=19,
            idle_worker_count=2,
            army_count=6,
            warp_gate_count=3,
        )
        state = _Game().observe(common=common)
        assert state.resources == Resources(375, 120)
        assert state.supply == Supply(used=31, cap=46, army=12, workers=19)
        assert state.ui_unit_counts == UiUnitCounts(idle_workers=2, army=6, warp_gates=3)

    def test_the_half_supply_the_game_rounds_away_is_added_back(self) -> None:
        """Measured in game: one zergling leaves the supply in use where it was, and a second adds one."""
        common = sc2api_pb2.PlayerCommon(food_used=16, food_army=4)
        units = [
            make_unit(1, UnitTypeId.ZERGLING),
            make_unit(2, UnitTypeId.ZERGLING),
            make_unit(3, UnitTypeId.BANELING),
            make_unit(4, UnitTypeId.ROACH),
            make_unit(5, UnitTypeId.ZERGLING, alliance=_ENEMY),
        ]
        state = _Game().observe(units=units, common=common)
        assert (state.supply.used, state.supply.army) == (16.5, 4.5)

    def test_the_half_supply_counts_the_units_first_seen_as_this_players_and_not_dead(self) -> None:
        game = _Game()
        game.observe(
            0,
            units=[
                make_unit(1, UnitTypeId.ZERGLING),
                make_unit(2, UnitTypeId.ZERGLING),
                make_unit(3, UnitTypeId.ZERGLING, alliance=_ENEMY),
            ],
        )
        # The first zergling goes into a transport, the second dies, and the enemy's is taken over.
        state = game.observe(
            16, units=[make_unit(3, UnitTypeId.ZERGLING)], dead=(2,), common=sc2api_pb2.PlayerCommon(food_used=10)
        )
        assert state.supply.used == 10.5

    def test_what_is_left_is_under_the_cap(self) -> None:
        assert Supply(used=14.5, cap=14, army=0.5, workers=14).left == -0.5


class TestTheMapAsItStands:
    _GAME_INFO = make_game_info(*("#" * 4,) * 4, playable=(1, 1, 3, 4))

    def test_vision_and_what_was_explored_cover_the_playable_area(self) -> None:
        visibility = make_bytes([0, 0, 0, 0], [0, 2, 1, 0], [0, 1, 0, 0], [0, 0, 2, 0])
        state = _Game(self._GAME_INFO).observe(visibility=visibility)
        for grid in (state.vision, state.explored):
            assert (grid.origin, grid.width, grid.height) == (Tile(1, 1), 2, 3)
            assert grid.readonly
            assert grid[Point((0.5, 0.5))] is False
        # A row for each y from the bottom of the playable area up.
        assert state.vision.values.T.tolist() == [[False, False], [True, False], [False, False]]
        assert state.explored.values.T.tolist() == [[True, False], [True, True], [False, False]]

    def test_creep_is_read_from_an_image_of_a_bit_a_pixel(self) -> None:
        creep = make_bits("....", ".#..", "..#.", "....")
        grid = _Game(self._GAME_INFO).observe(creep=creep).creep
        assert grid.values.T.tolist() == [[False, True], [True, False], [False, False]]
        assert grid[Point((2.5, 1.5))] is True

    def test_upgrades_are_the_curated_ids(self) -> None:
        state = _Game().observe(upgrades=[UpgradeId.ZERG_MELEE_WEAPONS_1, UpgradeId.ZERG_GROUND_ARMOR_1])
        assert state.upgrades == {UpgradeId.ZERG_MELEE_WEAPONS_1, UpgradeId.ZERG_GROUND_ARMOR_1}

    def test_an_uncurated_upgrade_raises_as_the_observation_is_taken_in(self) -> None:
        """An upgrade this player holds belongs among the curated ids, so a missing one is a mistake to fix, not to
        skip."""
        with pytest.raises(UncuratedIdError):
            _Game().observe(upgrades=[RawUpgradeId.CarrierLaunchSpeedUpgrade])

    def test_an_effect_is_where_it_is_and_whose(self) -> None:
        spines = raw_pb2.Effect(
            effect_id=EffectId.LURKER_SPINES.game_id,
            pos=[common_pb2.Point2D(x=10.0, y=10.0), common_pb2.Point2D(x=11.0, y=10.5)],
            alliance=_ENEMY.value,
            owner=2,
            radius=0.5,
        )
        (effect,) = _Game().observe(effects=[spines]).effects
        assert effect == Effect(EffectId.LURKER_SPINES, (Point((10.0, 10.0)), Point((11.0, 10.5))), 0.5, _ENEMY, 2)

    def test_an_uncurated_effect_raises_when_read(self) -> None:
        uncurated = next(raw for raw in RawEffectId if raw.value not in {member.game_id for member in EffectId})
        state = _Game().observe(effects=[raw_pb2.Effect(effect_id=uncurated)])
        with pytest.raises(UncuratedIdError):
            _ = state.effects


def _command(ability: int, *tags: int, queued: bool = False, **target: Any) -> sc2api_pb2.Action:
    command = raw_pb2.ActionRawUnitCommand(
        ability_id=game_id_of(ability), unit_tags=tags, queue_command=queued, **target
    )
    return sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(unit_command=command), game_loop=15)


class TestWhatHappened:
    def test_a_unit_command_names_its_units_and_its_target(self) -> None:
        game = _Game()
        game.observe(0, units=[make_unit(1), make_unit(2), make_unit(9, alliance=_ENEMY)])
        present = game.tracker.unit_tracker.present
        marine, other, enemy = present.by_id(100001), present.by_id(100002), present.by_id(400001)
        actions = [
            # The id a move runs as, which reads as the move.
            _command(RawAbilityId.Move_Move, 1, 2, target_world_space_pos=common_pb2.Point2D(x=5.0, y=6.0)),
            _command(AbilityId.ATTACK, 1, target_unit_tag=9),
            _command(AbilityId.STOP, 2, queued=True),
        ]
        state = game.observe(16, units=[make_unit(1), make_unit(2)], dead=(9,), actions=actions)
        assert state.actions == (
            UnitAction(GameTime(steps=15), AbilityId.MOVE, Units([marine, other]), Point((5.0, 6.0)), queued=False),
            UnitAction(GameTime(steps=15), AbilityId.ATTACK, Units([marine]), enemy, queued=False),
            UnitAction(GameTime(steps=15), AbilityId.STOP, Units([other]), None, queued=True),
        )
        # Hashed as their fields are, their units among them.
        assert len(set(state.actions)) == 3
        assert enemy.is_dead
        assert [cast(UnitAction, action).known_target for action in state.actions] == [Point((5.0, 6.0)), enemy, None]

    def test_a_command_aimed_at_a_unit_the_game_never_reported_has_its_target_not_reported(self) -> None:
        """As a gather sent to a mineral field in the fog by its snapshot's tag comes back, aimed at a tag no
        observation lists (in game)."""
        game = _Game()
        game.observe(0, units=[make_unit(1, UnitTypeId.SCV)])
        scv = game.tracker.unit_tracker.present.by_id(100001)
        gather = _command(RawAbilityId.Harvest_Gather_SCV, 1, target_unit_tag=8614707213)
        (command,) = game.observe(16, units=[make_unit(1, UnitTypeId.SCV)], actions=[gather]).actions
        assert isinstance(command, UnitAction)
        assert (command.ability, command.units, command.known_target) == (AbilityId.GATHER, Units([scv]), None)
        with pytest.raises(NotReportedError, match="this GATHER was aimed at by no tag it reports"):
            _ = command.target

    def test_a_command_and_a_toggle_leave_out_a_unit_the_game_never_reported(self) -> None:
        game = _Game()
        game.observe(0, units=[make_unit(1, UnitTypeId.MEDIVAC)])
        medivac: Unit[Any] = game.tracker.unit_tracker.present[0]
        toggle = raw_pb2.ActionRawToggleAutocast(ability_id=AbilityId.MEDIVAC_HEAL.game_id, unit_tags=[1, 77])
        actions = [
            _command(AbilityId.STOP, 77, 1),
            sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(toggle_autocast=toggle), game_loop=3),
        ]
        state = game.observe(16, units=[make_unit(1, UnitTypeId.MEDIVAC)], actions=actions)
        assert [cast(UnitAction | AutocastToggle, action).units for action in state.actions] == [
            Units([medivac]),
            Units([medivac]),
        ]

    def test_an_autocast_toggle_and_a_camera_move(self) -> None:
        game = _Game()
        game.observe(0, units=[make_unit(1, UnitTypeId.MEDIVAC)])
        medivac: Unit[Any] = game.tracker.unit_tracker.present[0]
        toggle = raw_pb2.ActionRawToggleAutocast(ability_id=AbilityId.MEDIVAC_HEAL.game_id, unit_tags=[1])
        camera = raw_pb2.ActionRawCameraMove(center_world_space=common_pb2.Point(x=30.75, y=139.0))
        actions = [
            sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(toggle_autocast=toggle), game_loop=3),
            sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(camera_move=camera), game_loop=2),
            sc2api_pb2.Action(action_chat=sc2api_pb2.ActionChat(message="not a raw action"), game_loop=4),
        ]
        state = game.observe(16, units=[make_unit(1, UnitTypeId.MEDIVAC)], actions=actions)
        assert state.actions == (
            AutocastToggle(GameTime(steps=3), AbilityId.MEDIVAC_HEAL, Units([medivac])),
            CameraMove(GameTime(steps=2), Point((30.75, 139.0))),
        )


class TestThroughTheApi:
    @staticmethod
    def _play(api: Api, *observations: sc2api_pb2.ResponseObservation) -> None:
        responses = [make_response(game_info=make_game_info()), make_response(data=sc2api_pb2.ResponseData())]
        for index, observation in enumerate(observations):
            final = index == len(observations) - 1
            responses.append(make_response(Status.ENDED if final else Status.IN_GAME, observation=observation))
            if not final:
                responses.append(make_response(step=sc2api_pb2.ResponseStep()))
        transport = FakeTransport(make_response(join_game=sc2api_pb2.ResponseJoinGame(player_id=1)), *responses)
        client = Client(transport)
        client.join_game(Race.TERRAN)
        api.play(client)

    _READS = (
        "score",
        "resources",
        "supply",
        "budget",
        "ui_unit_counts",
        "upgrades",
        "vision",
        "creep",
        "placement",
        "pathing",
        "camera",
        "effects",
    )

    @pytest.mark.parametrize("read", _READS)
    def test_before_any_game_each_read_raises(self, read: str) -> None:
        with pytest.raises(NotPlayingError):
            getattr(Api(), read)

    def test_each_read_answers_from_the_last_observation(self) -> None:
        api = Api()
        self._play(
            api,
            make_observation(0, common=sc2api_pb2.PlayerCommon(minerals=50, food_used=12)),
            make_observation(16, (1, Result.VICTORY), common=sc2api_pb2.PlayerCommon(minerals=75, food_used=13)),
        )
        assert api.resources == Resources(75, 0)
        assert api.supply.used == 13

    def test_a_command_aimed_at_a_unit_the_game_never_reported_is_handed_out_and_the_game_plays_on(self) -> None:
        """The gather that ended AvocaDOS's smoke games (in game), through the turn that hands it out."""
        api = Api()
        handed_out: list[UnitAction] = []
        api.on(OwnActionEvent)(lambda event: handed_out.append(cast(UnitAction, event.action)))
        gather = _command(RawAbilityId.Harvest_Gather_SCV, 1, target_unit_tag=8614707213)
        self._play(
            api,
            make_observation(0, units=[make_unit(1, UnitTypeId.SCV)]),
            make_observation(16, units=[make_unit(1, UnitTypeId.SCV)], actions=[gather]),
            make_observation(32, (1, Result.VICTORY), units=[make_unit(1, UnitTypeId.SCV)]),
        )
        assert [(command.ability, command.known_target) for command in handed_out] == [(AbilityId.GATHER, None)]
        assert api.step == 32

    def test_nothing_is_read_out_of_an_observation_until_it_is_asked_for(self) -> None:
        """An observation without map state plays, and the grid it lacks raises only when read."""
        api = Api()
        self._play(api, make_observation(0, (1, Result.VICTORY)))
        with pytest.raises(ProtocolError):
            _ = api.vision.in_sight


@pytest.mark.integration
def test_in_a_real_game_the_state_is_what_was_done_and_seen() -> None:
    """Run with `pytest -m integration`. Plays half a minute of a game as zerg."""
    try:
        game_map = MapFile.find("PylonAIE_v4")
    except MapNotFoundError as missing:
        pytest.skip(str(missing))

    with (
        GameProcess.launch(window=(640, 480)) as process,
        closing(Client(WebSocketTransport.connect(process.url))) as client,
    ):
        client.create_game(game_map.path, [Participant(), Computer(Race.TERRAN, Difficulty.VERY_EASY)])
        game = RealGame(client, client.join_game(Race.ZERG))
        units = game.turn(1)
        home = units.own.of_type(UnitTypeId.HATCHERY)[0].position
        middle = game.map.playable_area.center
        out_there = home.towards(middle, 15)

        # The map's current state.
        assert game.state.creep[home] and game.state.vision[home] and game.state.explored[home]
        (opponent_start,) = game.map.opponent_start_locations
        assert not game.state.explored[opponent_start]

        # The half supply the game rounds away.
        used = game.state.supply.used
        game.debug(game.create(UnitTypeId.ZERGLING, out_there))
        game.turn(2)
        assert (game.state.supply.used, game.state.supply.army) == (used + 0.5, 0.5)
        zergling = game.newest(UnitTypeId.ZERGLING)

        # A unit command, as the game runs it.
        drone = units.own.of_type(UnitTypeId.DRONE)[0]
        game.order(AbilityId.MOVE, drone, target=out_there)
        game.turn(1)
        (command,) = game.state.actions
        assert isinstance(command, UnitAction)
        assert (command.ability, command.units) == (AbilityId.MOVE, Units([drone]))
        # The game sends points in single precision.
        assert command.target == pytest.approx(out_there, abs=1e-3)

        # A message sent to the chat comes back, once.
        chat = sc2api_pb2.ActionChat(channel=sc2api_pb2.ActionChat.Broadcast, message="gl hf")
        client.act([sc2api_pb2.Action(action_chat=chat)])
        messages = record(game.events, AnyChatEvent)
        game.turn(1)
        game.turn(1)
        assert messages == [OwnChatEvent(game.player, "gl hf", time=messages[0].time)]

        # A unit that dies is among the dead units in one observation only.
        game.debug(game.kill(zergling))
        while not zergling.is_dead:
            game.turn(1)
        assert game.tracker.last_changes.units_died == [zergling]
        game.turn(1)
        assert not game.tracker.last_changes.units_died

        # An upgrade once researched. The `tech_tree` cheat would grant dozens of upgrades besides.
        game.debug(
            debug_pb2.DebugCommand(game_state=debug_pb2.DebugGameState.free),
            debug_pb2.DebugCommand(game_state=debug_pb2.DebugGameState.fast_build),
            game.create(UnitTypeId.EVOLUTION_CHAMBER, game.open_ground(home.towards(middle, 9))),
        )
        game.turn(4)
        chamber = game.newest(UnitTypeId.EVOLUTION_CHAMBER)
        game.order(AbilityId.EVOLUTION_CHAMBER_RESEARCH_MELEE_WEAPONS_1, chamber)
        game.turn(1)
        (research,) = game.state.actions
        assert isinstance(research, UnitAction)
        assert research.ability is AbilityId.EVOLUTION_CHAMBER_RESEARCH_MELEE_WEAPONS_1
        game.turn(240)
        assert game.state.upgrades == {UpgradeId.ZERG_MELEE_WEAPONS_1}
        client.leave_game()
        client.quit()


@pytest.mark.integration
@pytest.mark.parametrize("steps_per_turn", [1, 7])
def test_in_a_real_game_a_warp_in_and_an_archon_are_timed_until_they_are_done(steps_per_turn: int) -> None:
    """Run with `pytest -m integration`. Warps a zealot in at a pylon among warp gates and one at a pylon far from any,
    and merges two high templar into an archon, observing every step or every 7: each one's step plus its time left is
    the step it is first read done, 81, 256 and 192 steps after it began (in game)."""
    try:
        game_map = MapFile.find("PylonAIE_v4")
    except MapNotFoundError as missing:
        pytest.skip(str(missing))

    with (
        GameProcess.launch(window=(640, 480)) as process,
        closing(Client(WebSocketTransport.connect(process.url))) as client,
    ):
        client.create_game(game_map.path, [Participant(), Computer(Race.ZERG, Difficulty.VERY_EASY)])
        game = RealGame(client, client.join_game(Race.TERRAN))
        home = game.turn(1).own.of_type(UnitTypeId.COMMAND_CENTER)[0].position
        middle = game.map.playable_area.center
        # A pylon between two warp gates, and one far from them; `free` pays for the warp-ins.
        gate_pylon_at = game.open_ground(home.towards(middle, 10), size=10)
        lone_pylon_at = game.open_ground(home.towards(middle, 34), size=8)
        templar_at = game.open_ground(home.towards(middle, 22), size=4)
        game.debug(
            debug_pb2.DebugCommand(game_state=debug_pb2.DebugGameState.free),
            game.create(UnitTypeId.PYLON, gate_pylon_at),
            game.create(UnitTypeId.WARP_GATE, gate_pylon_at + (-3.5, 0.5)),
            game.create(UnitTypeId.WARP_GATE, gate_pylon_at + (3.5, 0.5)),
            game.create(UnitTypeId.PYLON, lone_pylon_at),
            game.create(UnitTypeId.HIGH_TEMPLAR, templar_at),
            game.create(UnitTypeId.HIGH_TEMPLAR, templar_at + (1, 0)),
        )
        game.turn(8)
        present = game.tracker.unit_tracker.present.own
        gates = sorted(present.of_type(UnitTypeId.WARP_GATE), key=lambda gate: gate.id)
        templar = present.of_type(UnitTypeId.HIGH_TEMPLAR)
        game.order(AbilityId.WARP_GATE_WARP_IN_ZEALOT, gates[0], target=gate_pylon_at + (0, 3))
        game.order(AbilityId.WARP_GATE_WARP_IN_ZEALOT, gates[1], target=lone_pylon_at + (0, 2.5))
        merge = raw_pb2.ActionRawUnitCommand(
            ability_id=AbilityId.MORPH_ARCHON.game_id, unit_tags=[unit.tag for unit in templar]
        )
        client.act([sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(unit_command=merge))])
        reads: dict[int, list[tuple[int, int]]] = {}
        totals: dict[int, int] = {}
        first_read_done: dict[int, int] = {}
        made = (UnitTypeId.ZEALOT, UnitTypeId.ARCHON)
        ordered_after = game.step
        while game.step < ordered_after + 300:
            game.turn(steps_per_turn)
            for item in game.state.production.of_types(made):
                assert item.unit is not None
                reads.setdefault(item.unit.id, []).append((game.step, item.time_left.nearest_step))
                totals[item.unit.id] = item.total_time.nearest_step
            for unit in game.tracker.unit_tracker.present.own.of_type(made):
                if unit.id in reads and unit.is_complete:
                    first_read_done.setdefault(unit.id, game.step)
        client.leave_game()
        client.quit()

    assert sorted(totals.values()) == [81, 192, 256]
    for unit_id, unit_reads in reads.items():
        (done_at,) = {step + steps_left for step, steps_left in unit_reads}
        assert all(step < done_at for step, _ in unit_reads)
        assert done_at <= first_read_done[unit_id] < done_at + steps_per_turn
