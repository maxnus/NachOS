"""What the build planner's tests share: its model of Terran, the state a game starts in, the best plan of a tiny
game, and a made-up main base."""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from s2clientprotocol import raw_pb2, sc2api_pb2

from sc2nachos import GameTime, Resources
from sc2nachos.extensions.planner import BuildPlan, EconomyModel, PlannerState, Reward, Solver, TimeGrid
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._plan_variables import NewBase
from sc2nachos.extensions.planner._planner import fluid_after_seconds_of
from sc2nachos.extensions.planner._terran_model import TerranModel
from sc2nachos.extensions.planner._time_grid import edge_seconds_of
from sc2nachos.gametime import TimeDependent
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.ids.raw import RawAbilityId
from sc2nachos.testing import load_game_data
from sc2nachos.units import Alliance
from support import make_observation, make_unit

TERRAN_MODEL = TerranModel(load_game_data())


TWO_SECOND_INTERVALS = TimeGrid.uniform(GameTime(seconds=2))


# Enough branching for every tiny game here to be proven best, the same on every machine.
NODE_LIMIT = 20_000


# Limits that leave a plan its units alone: no structure an SCV builds and no morph.
NOTHING_BUT_UNITS: dict[UnitTypeId | UpgradeId, int] = {
    UnitTypeId.COMMAND_CENTER: 0,
    UnitTypeId.ORBITAL_COMMAND: 0,
    UnitTypeId.SUPPLY_DEPOT: 0,
    UnitTypeId.REFINERY: 0,
}


# The economy the known plans are worked out with: the default, but an SCV walking 6 seconds to every structure.
WALKING_6_SECONDS_TO_EVERY_STRUCTURE = EconomyModel(builder_walk_time=lambda _: GameTime(seconds=6))


def game_start(*, minerals: float = 50.0, vespene: float = 0.0, **changes: Any) -> PlannerState:
    """The state a game starts in: twelve SCVs mining a main's eight fields beside its command center, its two geysers
    free, 50 minerals and 12 of 15 supply, with `minerals` and `vespene` in stock, then what `changes` says."""
    state = PlannerState(
        time=GameTime.ZERO,
        resources=Resources(minerals, vespene),
        supply_used=12.0,
        supply_cap=15.0,
        units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1},
        mineral_fields=8,
        free_geysers=2,
    )
    return dataclasses.replace(state, **changes)


def best_plan(
    state: PlannerState,
    reward: Reward,
    *,
    horizon_seconds: float,
    grid: TimeGrid = TWO_SECOND_INTERVALS,
    fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None = None,
    economy: EconomyModel = WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    loss_rates: Mapping[UnitTypeId, float | TimeDependent[float]] | None = None,
    start_limits: dict[UnitTypeId | UpgradeId, int] | None = None,
    new_bases: Sequence[NewBase] = (),
    max_ignored_overrun: float = 0.25,
    unlock_fraction: float = 1.0,
    spendable_income_fraction: float = 0.5,
    solver: Solver = Solver.HIGHS,
    found_by: Solver | None = None,
) -> BuildPlan:
    """The best plan for `reward` from `state`, over `horizon_seconds` on `grid` with the windows of `fluid_after`, by
    `economy`, with `loss_rates`, `start_limits`, `max_ignored_overrun` and `unlock_fraction`, solved by `solver` and
    proven best by `found_by`, `solver` unless given."""
    items = TERRAN_MODEL.items_for(unit_types=reward.unit_types, upgrades=reward.upgrades)
    program = PlanProgram(
        items=items,
        model=TERRAN_MODEL,
        edges=edge_seconds_of(grid, GameTime(seconds=horizon_seconds)),
        state=state,
        reward=reward,
        economy=economy,
        loss_rates=loss_rates or {},
        start_limits=start_limits or {},
        new_bases=new_bases,
        fluid_after_seconds=fluid_after_seconds_of(items, fluid_after=fluid_after, state=state, economy=economy),
        max_ignored_overrun=max_ignored_overrun,
        unlock_fraction=unlock_fraction,
        spendable_income_fraction=spendable_income_fraction,
    )
    plan = program.solve(solver=solver, time_limit=None, node_limit=NODE_LIMIT, relative_gap=1e-4)
    assert plan is not None
    assert plan.solve_report.is_optimal
    assert plan.solve_report.solver is (solver if found_by is None else found_by)
    return plan


# What a townhall at a full base brings.
A_FULL_BASE = NewBase(mineral_fields=8, geysers=2)


def whole_over_any_horizon(_: UnitTypeId | UpgradeId) -> GameTime:
    """Every item whole over any horizon."""
    return GameTime.INFINITE


def start_seconds(plan: BuildPlan, item: UnitTypeId | UpgradeId) -> list[float]:
    """The seconds after the plan's start at which it starts each `item`, to a millionth."""
    return [round((planned.start - plan.time).seconds, 6) for planned in plan.items if planned.product == item]


def start_seconds_of_units_done_in_time(plan: BuildPlan, unit_type: UnitTypeId) -> list[float]:
    """The seconds after the plan's start at which it starts each unit of `unit_type` that is done by its horizon. One
    started later is worth nothing to the plan and costs it nothing, so whether it starts is the solver's choice."""
    build_seconds = TERRAN_MODEL.unit_items[unit_type].build_seconds
    horizon_seconds = (plan.intervals[-1].end.time - plan.time).seconds
    return [start for start in start_seconds(plan, unit_type) if start + build_seconds <= horizon_seconds]


# A main laid out around a command center at (24.5, 24.5) as Pylon's main is, by each resource's offset (corpus), and
# a second base like it at (24.5, 52.5).
_MAIN_CENTER = (24.5, 24.5)


NATURAL_CENTER = (24.5, 52.5)


_FIELD_OFFSETS = (
    (-0.5, -6.0),
    (6.5, 0.0),
    (2.5, -6.0),
    (6.5, -2.0),
    (0.5, -7.0),
    (5.5, -5.0),
    (7.5, -1.0),
    (6.5, -4.0),
)


GEYSER_OFFSETS = ((7.0, 3.0), (-4.0, -7.0))


_COMMAND_CENTER_TAG = 1


_BARRACKS_TAG = 2


_TECH_LAB_TAG = 3


_REFINERY_TAG = 4


_BUILDING_SCV_TAG = 10


def _base_resources(center: tuple[float, float], tags_from: int) -> list[raw_pb2.Unit]:
    """The mineral fields and geysers of a base around a townhall at `center`, tagged from `tags_from`."""
    fields = [
        make_unit(
            tags_from + i, UnitTypeId.MINERAL_FIELD, at=(center[0] + dx, center[1] + dy), alliance=Alliance.NEUTRAL
        )
        for i, (dx, dy) in enumerate(_FIELD_OFFSETS)
    ]
    geysers = [
        make_unit(
            tags_from + 10 + i,
            UnitTypeId.VESPENE_GEYSER,
            at=(center[0] + dx, center[1] + dy),
            alliance=Alliance.NEUTRAL,
        )
        for i, (dx, dy) in enumerate(GEYSER_OFFSETS)
    ]
    return [*fields, *geysers]


def unit_order(ability: int, *, progress: float = 0.0, at: tuple[float, float] | None = None) -> raw_pb2.UnitOrder:
    """An order a unit shows, `progress` along, aimed at the point `at` if given."""
    order = raw_pb2.UnitOrder(ability_id=ability, progress=progress)
    if at is not None:
        order.target_world_space_pos.x, order.target_world_space_pos.y = at
    return order


def main_base_at(step: int, *, morphing: bool = False) -> sc2api_pb2.ResponseObservation:
    """This player's main at `step`: its command center training an SCV a quarter done, or morphing into an orbital
    command if `morphing`; a barracks with a tech lab training a marauder half done and a marine queued; the tech lab
    researching Stimpack a quarter done; a refinery on the first geyser; an SCV walking to build a supply depot; and
    eleven more SCVs. 200 minerals, 25 vespene, 15 of 23 supply."""
    main_x, main_y = _MAIN_CENTER
    geyser_x, geyser_y = GEYSER_OFFSETS[0]
    if morphing:
        townhall_order = unit_order(RawAbilityId.UpgradeToOrbital_OrbitalCommand)
    else:
        townhall_order = unit_order(RawAbilityId.CommandCenterTrain_SCV, progress=0.25)
    units = [
        *_base_resources(_MAIN_CENTER, 100),
        *_base_resources(NATURAL_CENTER, 200),
        make_unit(
            _COMMAND_CENTER_TAG, UnitTypeId.COMMAND_CENTER, at=_MAIN_CENTER, build_progress=1.0, orders=[townhall_order]
        ),
        make_unit(
            _BARRACKS_TAG,
            UnitTypeId.BARRACKS,
            at=(33.5, 33.5),
            build_progress=1.0,
            add_on_tag=_TECH_LAB_TAG,
            orders=[
                unit_order(RawAbilityId.BarracksTrain_Marauder, progress=0.5),
                unit_order(RawAbilityId.BarracksTrain_Marine),
            ],
        ),
        make_unit(
            _TECH_LAB_TAG,
            UnitTypeId.TECH_LAB_BARRACKS,
            at=(36.0, 33.0),
            build_progress=1.0,
            orders=[unit_order(RawAbilityId.BarracksTechLabResearch_Stimpack, progress=0.25)],
        ),
        make_unit(
            _REFINERY_TAG,
            UnitTypeId.REFINERY,
            at=(main_x + geyser_x, main_y + geyser_y),
            build_progress=1.0,
            vespene_contents=2250,
            assigned_harvesters=3,
        ),
        make_unit(
            _BUILDING_SCV_TAG,
            UnitTypeId.SCV,
            at=(20.0, 30.0),
            build_progress=1.0,
            orders=[unit_order(RawAbilityId.TerranBuild_SupplyDepot, at=(14.0, 34.0))],
        ),
        *(make_unit(20 + i, UnitTypeId.SCV, at=(22.0, 22.0), build_progress=1.0) for i in range(11)),
    ]
    common = sc2api_pb2.PlayerCommon(minerals=200, vespene=25, food_used=15, food_cap=23)
    return make_observation(step, units=units, common=common)
