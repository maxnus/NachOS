"""What the build planner's tests share: the game's data and its model of Terran, the state a game starts in, the best
plan of a tiny game, and a made-up main base."""

import dataclasses
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

from s2clientprotocol import raw_pb2, sc2api_pb2

from sc2nachos import GameTime, Resources
from sc2nachos.extensions.planner import (
    BuildPlan,
    EconomyModel,
    PlannedExpansion,
    PlannerState,
    Reward,
    Solver,
    StatePlanner,
    TimeGrid,
)
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._terran_model import TerranModel
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.ids.raw import RawAbilityId
from sc2nachos.testing import load_game_data
from sc2nachos.units import Alliance
from support import ScriptedGame, make_game_info, make_observation, make_order, make_unit, shipped_game_data

GAME_DATA = load_game_data()


TERRAN_MODEL = TerranModel(GAME_DATA)


UNIFORM_2_SECOND_TIME_GRID = TimeGrid.uniform(GameTime(seconds=2))


# Enough branching for every tiny game here to be proven best, the same on every machine.
NODE_LIMIT = 20_000


# Limits that leave a plan its units alone: no structure an SCV builds and no morph.
START_LIMITS_OF_NO_ECONOMY_STRUCTURES: dict[UnitTypeId | UpgradeId, int] = {
    UnitTypeId.COMMAND_CENTER: 0,
    UnitTypeId.ORBITAL_COMMAND: 0,
    UnitTypeId.SUPPLY_DEPOT: 0,
    UnitTypeId.REFINERY: 0,
}


# The economy the known plans are worked out with: the default, but an SCV walking 6 seconds to every structure.
WALKING_6_SECONDS_TO_EVERY_STRUCTURE = EconomyModel(builder_walk_time=lambda _: GameTime(seconds=6))


def make_game_start_state(*, minerals: float = 50.0, vespene: float = 0.0, **changes: Any) -> PlannerState:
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


def without_expected_losses(state: PlannerState, expected_losses: dict[UnitTypeId, int]) -> PlannerState:
    """`state` as a plan with `expected_losses` starts from it."""
    return StatePlanner(GAME_DATA)._state_without_expected_losses(state, expected_losses)


def make_best_plan(
    state: PlannerState,
    reward: Reward,
    *,
    horizon_seconds: float,
    grid: TimeGrid = UNIFORM_2_SECOND_TIME_GRID,
    fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None = None,
    add_on_hosts_apart_for: GameTime = GameTime.INFINITE,
    economy: EconomyModel = WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    start_limits: dict[UnitTypeId | UpgradeId, int] | None = None,
    earliest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] | None = None,
    latest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] | None = None,
    cancellable_types: UnitTypeId | Collection[UnitTypeId] = (),
    cancel_penalties: float | Mapping[UnitTypeId, float] = 0.0,
    cancel_restart_delay: GameTime = GameTime.ZERO,
    planned_expansions: Sequence[PlannedExpansion] = (),
    max_ignored_overrun_fraction: float = 0.25,
    unlock_fraction: float = 1.0,
    spendable_income_fraction: float = 0.5,
    solver: Solver = Solver.HIGHS,
    gurobi_presolve_with_highs: bool = True,
) -> BuildPlan:
    """The best plan for `reward` from `state`, over `horizon_seconds` on `grid`, each item whole for what `fluid_after`
    gives, a host with an add-on told from one with none for `add_on_hosts_apart_for`, by `economy`, with
    `start_limits`, `earliest_starts`, `latest_starts`, `cancellable_types`, `cancel_penalties`,
    `cancel_restart_delay`, `planned_expansions`, `max_ignored_overrun_fraction`, `unlock_fraction` and
    `spendable_income_fraction`, which `solver` proves the best, Gurobi on what HiGHS's presolve leaves unless
    `gurobi_presolve_with_highs` is off."""
    planner = StatePlanner(GAME_DATA, solver=solver, gurobi_presolve_with_highs=gurobi_presolve_with_highs)
    plan = planner.plan(
        reward,
        state,
        horizon=GameTime(seconds=horizon_seconds),
        economy=economy,
        start_limits=start_limits or {},
        earliest_starts=earliest_starts or {},
        latest_starts=latest_starts or {},
        cancellable_types=cancellable_types,
        cancel_penalties=cancel_penalties,
        cancel_restart_delay=cancel_restart_delay,
        planned_expansions=planned_expansions,
        grid=grid,
        fluid_after=fluid_after,
        add_on_hosts_apart_for=add_on_hosts_apart_for,
        max_ignored_overrun_fraction=max_ignored_overrun_fraction,
        unlock_fraction=unlock_fraction,
        spendable_income_fraction=spendable_income_fraction,
        time_limit=None,
        node_limit=NODE_LIMIT,
    )
    assert plan is not None
    assert plan.solve_report.is_optimal
    return plan


def make_plan_program(
    reward: Reward,
    state: PlannerState,
    *,
    horizon: GameTime,
    grid: TimeGrid = UNIFORM_2_SECOND_TIME_GRID,
    **changed: Any,
) -> PlanProgram:
    """The program of a plan for `reward` from `state` over `horizon` on `grid`, not solved: with the defaults of
    `StatePlanner.plan` but for `changed`, its arguments by their names."""
    arguments: dict[str, Any] = {
        "economy": EconomyModel(),
        "expected_losses": {},
        "start_limits": {},
        "earliest_starts": {},
        "latest_starts": {},
        "cancellable_types": (),
        "cancel_penalties": 0.0,
        "cancel_restart_delay": GameTime.ZERO,
        "planned_expansions": (),
        "fluid_after": None,
        "add_on_hosts_apart_for": GameTime.INFINITE,
        "max_ignored_overrun_fraction": 0.25,
        "unlock_fraction": 1.0,
        "spendable_income_fraction": 0.5,
        **changed,
    }
    return PlanProgram(
        StatePlanner(GAME_DATA)._make_plan_inputs(reward, state, horizon=horizon, grid=grid, **arguments)
    )


def count_whole_numbers(
    state: PlannerState,
    reward: Reward,
    *,
    horizon_seconds: float,
    grid: TimeGrid = UNIFORM_2_SECOND_TIME_GRID,
    fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None = None,
    add_on_hosts_apart_for: GameTime = GameTime.INFINITE,
    economy: EconomyModel = EconomyModel(),
    unlock_fraction: float = 1.0,
) -> int:
    """How many whole numbers the program of a plan for `reward` from `state` holds, over `horizon_seconds` on `grid`,
    each item whole for what `fluid_after` gives, a host with an add-on told from one with none for
    `add_on_hosts_apart_for`, by `economy` and with `unlock_fraction`."""
    program = make_plan_program(
        reward,
        state,
        horizon=GameTime(seconds=horizon_seconds),
        economy=economy,
        grid=grid,
        fluid_after=fluid_after,
        add_on_hosts_apart_for=add_on_hosts_apart_for,
        unlock_fraction=unlock_fraction,
    )
    return program.linear_program.integral_count


# What a townhall at a full base brings.
FULL_BASE_PLANNED_EXPANSION = PlannedExpansion(mineral_fields=8, geysers=2)


def whole_over_any_horizon(_: UnitTypeId | UpgradeId) -> GameTime:
    """Every item whole over any horizon."""
    return GameTime.INFINITE


def start_seconds(plan: BuildPlan, item: UnitTypeId | UpgradeId) -> list[float]:
    """The seconds after the plan's start at which it starts each `item`, to a millionth."""
    return [round((planned.start - plan.time).seconds, 6) for planned in plan.items if planned.product is item]


def minerals_collected_by(plan: BuildPlan, seconds: float) -> float:
    """The minerals `plan` expects collected by `seconds` after its start."""
    moment = plan.moment_at(plan.time + GameTime(seconds=seconds))
    assert moment is not None
    return moment.collected_resources.minerals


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


GEYSER_OFFSETS = ((7.0, 3.0), (-4.0, -7.0))


def _base_resources(center: tuple[float, float], tags_from: int) -> list[raw_pb2.Unit]:
    """The mineral fields and geysers of a base around a townhall at `center`, tagged from `tags_from`."""
    field_offsets = (
        (-0.5, -6.0),
        (6.5, 0.0),
        (2.5, -6.0),
        (6.5, -2.0),
        (0.5, -7.0),
        (5.5, -5.0),
        (7.5, -1.0),
        (6.5, -4.0),
    )
    fields = [
        make_unit(
            tags_from + i,
            UnitTypeId.MINERAL_FIELD,
            at=(center[0] + dx, center[1] + dy),
            alliance=Alliance.NEUTRAL,
            mineral_contents=1800 if i % 2 else 900,
        )
        for i, (dx, dy) in enumerate(field_offsets)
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


def make_main_base_observation(step: int, *, morphing: bool = False) -> sc2api_pb2.ResponseObservation:
    """This player's main at `step`: its command center training an SCV a quarter done, or morphing into an orbital
    command if `morphing`; a barracks with a tech lab training a marauder half done and a marine queued; the tech lab
    researching Stimpack a quarter done; a refinery on the first geyser; an SCV walking to build a supply depot; and
    eleven more SCVs. 200 minerals, 25 vespene, 15 of 23 supply."""
    main_x, main_y = _MAIN_CENTER
    geyser_x, geyser_y = GEYSER_OFFSETS[0]
    if morphing:
        townhall_order = make_order(RawAbilityId.UpgradeToOrbital_OrbitalCommand)
    else:
        townhall_order = make_order(RawAbilityId.CommandCenterTrain_SCV, progress=0.25)
    units = [
        *_base_resources(_MAIN_CENTER, 100),
        *_base_resources(NATURAL_CENTER, 200),
        make_unit(1, UnitTypeId.COMMAND_CENTER, at=_MAIN_CENTER, build_progress=1.0, orders=[townhall_order]),
        make_unit(
            2,
            UnitTypeId.BARRACKS,
            at=(33.5, 33.5),
            build_progress=1.0,
            add_on_tag=3,
            orders=[
                make_order(RawAbilityId.BarracksTrain_Marauder, progress=0.5),
                make_order(RawAbilityId.BarracksTrain_Marine),
            ],
        ),
        make_unit(
            3,
            UnitTypeId.TECH_LAB_BARRACKS,
            at=(36.0, 33.0),
            build_progress=1.0,
            orders=[make_order(RawAbilityId.BarracksTechLabResearch_Stimpack, progress=0.25)],
        ),
        make_unit(
            4,
            UnitTypeId.REFINERY,
            at=(main_x + geyser_x, main_y + geyser_y),
            build_progress=1.0,
            vespene_contents=2250,
            assigned_harvesters=3,
        ),
        make_unit(
            10,
            UnitTypeId.SCV,
            at=(20.0, 30.0),
            build_progress=1.0,
            orders=[make_order(RawAbilityId.TerranBuild_SupplyDepot, at=(14.0, 34.0))],
        ),
        *(make_unit(20 + i, UnitTypeId.SCV, at=(22.0, 22.0), build_progress=1.0) for i in range(11)),
    ]
    common = sc2api_pb2.PlayerCommon(minerals=200, vespene=25, food_used=15, food_cap=23)
    return make_observation(step, units=units, common=common)


def make_main_base_game(*observations: sc2api_pb2.ResponseObservation) -> ScriptedGame:
    """A game of `observations` on an open map of 48 by 64, with the game's data NachOS ships: of the main at steps 0
    and 1 if none are given, which is one turn."""
    turns = observations or (make_main_base_observation(0), make_main_base_observation(1))
    return ScriptedGame(list(turns), game_info=make_game_info(*["#" * 48] * 64), data=shipped_game_data())
