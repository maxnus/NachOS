"""Benchmark the build planner: each solve's time, reward, gap and counts, and the first part of its plan.

| Case | What it solves |
|---|---|
| `reference` | a concave reward on marines, marauders and medivacs from the game's start, at each half-life |
| `replans` | a reward that never saturates from two made-up states in the middle of a game, at 3:00 and at 6:00 |
| `items` | a wide reward, 38 items, from the game's start and the states of `replans` |
| `cancellations` | the states of `replans` with three structures going up, without and with cancelling |
| `opening` | the reward of `replans` with Stimpack from the game's start, every item whole on a fine grid |
| `stages` | the reward of `opening` from the game's start, in one stage and in four |

Every case but `opening` and `stages` plans on the planner's defaults: its grid, its `fluid_after`, its economy and its
5 minutes, and values the stock left at the horizon as the planner does by default, which is in its reward. `replans` is
what a bot asks for most of its plans: on its reward each count of marines, marauders and medivacs is still worth
something. `items` adds ten more army types and eight upgrades to it, 38 items where the reward of `reference` brings
14. `cancellations` solves each plan twice, first as the planner does by default and then with every structure going up
cancellable, and prints what the second cancels. `opening` is what a bot solves once for a build's first minutes, with
minutes to spend: every start whole, on intervals of 3 seconds to 2:01, of 6 to 4:03 and of 12 after. It solves each
plan twice, the second time with an earliest start for everything past the first barracks, the orbital command, the
add-ons, the marauder, Stimpack, the factory, the starport and the medivac, and prints what that plan starts at its
earliest start, which is what an earliest start set too late shows as. `stages` solves on intervals of 3 seconds to
1:01, of 6 to 2:01, of 12 to 3:02 and of 24 after, whole for each stage's first minute: in one stage, in four of a
minute, and in four that may divide the workers of the stages before anew. The rewards of one stage and of four are not
on the same grid, so they do not say which plan is better.

`--horizon` sets another time, in seconds, and `--half-lives` the half-lives. `reference` plans from the start of a
game, twelve SCVs on a main's eight fields beside its command center, 50 minerals and 12 of 15 supply, and every case
with at most three new command centers.

    uv run python tools/benchmark_planner.py reference --time-limit 3
    uv run python tools/benchmark_planner.py reference --time-limit 3 --horizon 600
    uv run python tools/benchmark_planner.py replans --time-limit 3 --solver gurobi
    uv run python tools/benchmark_planner.py opening --time-limit 600 --solver gurobi --half-lives none
"""

from __future__ import annotations

import argparse
import dataclasses
import time
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from types import MappingProxyType

from sc2nachos import GameTime, Resources
from sc2nachos.extensions.planner import (
    EconomyModel,
    GridSegment,
    PlannedExpansion,
    PlannerState,
    ProducerActivity,
    Reward,
    Solver,
    StatePlanner,
    TimeGrid,
    UnitCompletion,
    WeightCurve,
    WeightSegment,
    WorkerBuild,
)
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._staged_solve import StagedSolve
from sc2nachos.extensions.planner._terran_model import TerranModel
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.testing import load_game_data
from sc2nachos.units import UnitType

# The first 30 marines at full weight, the next 30 at a third, then nothing; the others alike.
_SATURATING_WEIGHT_CURVES = {
    UnitTypeId.MARINE: WeightCurve(
        (
            WeightSegment(weight=1.0, end_count=30),
            WeightSegment(weight=0.33, end_count=60),
            WeightSegment(weight=0.0),
        )
    ),
    UnitTypeId.MARAUDER: WeightCurve(
        (
            WeightSegment(weight=2.2, end_count=12),
            WeightSegment(weight=0.7, end_count=30),
            WeightSegment(weight=0.0),
        )
    ),
    UnitTypeId.MEDIVAC: WeightCurve(
        (
            WeightSegment(weight=2.5, end_count=4),
            WeightSegment(weight=0.8, end_count=8),
            WeightSegment(weight=0.0),
        )
    ),
}
# Like the saturating curves, but no count is worth nothing, so that the reward never saturates.
_UNSATURATED_WEIGHT_CURVES = {
    UnitTypeId.MARINE: WeightCurve(
        (
            WeightSegment(weight=1.0, end_count=30),
            WeightSegment(weight=0.5, end_count=80),
            WeightSegment(weight=0.25),
        )
    ),
    UnitTypeId.MARAUDER: WeightCurve(
        (
            WeightSegment(weight=2.2, end_count=12),
            WeightSegment(weight=1.1, end_count=40),
            WeightSegment(weight=0.5),
        )
    ),
    UnitTypeId.MEDIVAC: WeightCurve(
        (
            WeightSegment(weight=2.5, end_count=4),
            WeightSegment(weight=1.2, end_count=10),
            WeightSegment(weight=0.4),
        )
    ),
}


def main() -> None:
    """Run the case the command line names."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case", choices=sorted(_CASE_RUNNERS))
    parser.add_argument("--time-limit", type=float, default=10.0, help="seconds of wall-clock time for each solve")
    parser.add_argument(
        "--solver",
        choices=[solver.value for solver in Solver],
        default=Solver.HIGHS.value,
        help="the solver of each plan",
    )
    parser.add_argument("--half-lives", default="none,120,240,480", help="the half-lives in seconds, or none")
    parser.add_argument(
        "--horizon", type=float, default=300.0, help="the seconds each plan looks ahead: by default the planner's 300"
    )
    arguments = parser.parse_args()
    model = TerranModel(load_game_data())
    half_lives = [None if text == "none" else GameTime(seconds=float(text)) for text in arguments.half_lives.split(",")]
    _CASE_RUNNERS[arguments.case](
        model,
        time_limit=arguments.time_limit,
        solver=Solver(arguments.solver),
        half_lives=half_lives,
        horizon=GameTime(seconds=arguments.horizon),
    )


def _make_game_start_state() -> PlannerState:
    """The state a game starts in."""
    return PlannerState(
        time=GameTime.ZERO,
        resources=Resources(50.0, 0.0),
        supply_used=12.0,
        supply_cap=15.0,
        units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1},
        mineral_fields=8,
        free_geysers=2,
    )


def _make_unit_in_production(
    unit_type: UnitTypeId,
    producer_type: UnitTypeId,
    seconds_left: float,
    *,
    needs_tech_lab: bool = False,
    at_reactor: bool = False,
) -> tuple[UnitCompletion, ProducerActivity]:
    """A unit of `unit_type` that a `producer_type` makes, done in `seconds_left`, and what keeps the producer busy
    until then: one with a tech lab if the unit `needs_tech_lab`, one with a reactor if it is made `at_reactor`, and
    one with no add-on otherwise."""
    time_left = GameTime(seconds=seconds_left)
    producer_activity = ProducerActivity(
        producer_type=producer_type,
        time_until_start=GameTime.ZERO,
        time_left=time_left,
        needs_tech_lab=needs_tech_lab,
        producer_has_add_on=needs_tech_lab or at_reactor,
    )
    return UnitCompletion(unit_type=unit_type, time_left=time_left), producer_activity


def _mid_game_states() -> dict[str, PlannerState]:
    """Two made-up states in the middle of a game, after what the planner's best plan for the unsaturated reward at a
    half-life of 480 s expects there, its fractions made whole: two bases at 3:00, four barracks making marines and a
    marauder, a reactor and a supply depot going up; and at 6:00, five barracks and a starport. Two of the marines at
    3:00, and all three at 6:00, are in training at a reactor."""
    at_3_minutes = [
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 10.0, at_reactor=True),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 10.0, at_reactor=True),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0),
        _make_unit_in_production(UnitTypeId.MARAUDER, UnitTypeId.BARRACKS, 5.0, needs_tech_lab=True),
        _make_unit_in_production(UnitTypeId.REACTOR_BARRACKS, UnitTypeId.BARRACKS, 20.0),
        _make_unit_in_production(UnitTypeId.SCV, UnitTypeId.ORBITAL_COMMAND, 4.0),
        _make_unit_in_production(UnitTypeId.SCV, UnitTypeId.ORBITAL_COMMAND, 4.0),
    ]
    at_6_minutes = [
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0, at_reactor=True),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0, at_reactor=True),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0, at_reactor=True),
        _make_unit_in_production(UnitTypeId.MARAUDER, UnitTypeId.BARRACKS, 5.0, needs_tech_lab=True),
        _make_unit_in_production(UnitTypeId.MARAUDER, UnitTypeId.BARRACKS, 5.0, needs_tech_lab=True),
        _make_unit_in_production(UnitTypeId.MEDIVAC, UnitTypeId.STARPORT, 14.0),
    ]
    return {
        "3:00": PlannerState(
            time=GameTime(minutes=3),
            resources=Resources(110.0, 10.0),
            supply_used=38.0,
            supply_cap=46.0,
            units={
                UnitTypeId.SCV: 24,
                UnitTypeId.ORBITAL_COMMAND: 2,
                UnitTypeId.SUPPLY_DEPOT: 2,
                UnitTypeId.REFINERY: 1,
                UnitTypeId.BARRACKS: 4,
                UnitTypeId.REACTOR_BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 1,
                UnitTypeId.MARINE: 5,
                UnitTypeId.MARAUDER: 1,
            },
            unit_completions=tuple(completion for completion, _ in at_3_minutes),
            producer_activities=tuple(producer_activity for _, producer_activity in at_3_minutes),
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=13), builder_walks_there=False
                ),
            ),
            mineral_fields=16,
            gas_buildings_with_vespene=1,
            vespene_collectors=3,
            free_geysers=3,
        ),
        "6:00": PlannerState(
            time=GameTime(minutes=6),
            resources=Resources(440.0, 60.0),
            supply_used=114.0,
            supply_cap=126.0,
            units={
                UnitTypeId.SCV: 34,
                UnitTypeId.ORBITAL_COMMAND: 2,
                UnitTypeId.SUPPLY_DEPOT: 12,
                UnitTypeId.REFINERY: 2,
                UnitTypeId.BARRACKS: 5,
                UnitTypeId.REACTOR_BARRACKS: 2,
                UnitTypeId.TECH_LAB_BARRACKS: 3,
                UnitTypeId.STARPORT: 1,
                UnitTypeId.MARINE: 39,
                UnitTypeId.MARAUDER: 15,
                UnitTypeId.MEDIVAC: 1,
            },
            unit_completions=tuple(completion for completion, _ in at_6_minutes),
            producer_activities=tuple(producer_activity for _, producer_activity in at_6_minutes),
            mineral_fields=16,
            gas_buildings_with_vespene=2,
            vespene_collectors=6,
            free_geysers=2,
        ),
    }


def _mid_game_states_with_structures_going_up() -> dict[str, PlannerState]:
    """The states of `_mid_game_states`, each with three structures going up that have an SCV and a unit id: at 3:00 a
    supply depot, a barracks and an engineering bay, and at 6:00 an armory, a factory and a command center at a full
    base. The reward of `replans` values none of them, and needs the factory for its medivacs."""
    seconds_left_by_structure = {
        "3:00": {UnitTypeId.SUPPLY_DEPOT: 13.0, UnitTypeId.BARRACKS: 30.0, UnitTypeId.ENGINEERING_BAY: 20.0},
        "6:00": {UnitTypeId.ARMORY: 40.0, UnitTypeId.FACTORY: 25.0, UnitTypeId.COMMAND_CENTER: 60.0},
    }
    states: dict[str, PlannerState] = {}
    for name, state in _mid_game_states().items():
        worker_builds = tuple(
            WorkerBuild(
                unit_type=unit_type,
                time_left=GameTime(seconds=seconds_left),
                builder_walks_there=False,
                mineral_fields_added=8 if unit_type is UnitTypeId.COMMAND_CENTER else 0,
                geysers_added=2 if unit_type is UnitTypeId.COMMAND_CENTER else 0,
                unit_id=unit_id,
            )
            for unit_id, (unit_type, seconds_left) in enumerate(seconds_left_by_structure[name].items(), start=1)
        )
        states[name] = dataclasses.replace(state, worker_builds=worker_builds)
    return states


def _solve_and_print(
    label: str,
    model: TerranModel,
    reward: Reward,
    *,
    time_limit: float,
    solver: Solver,
    horizon: GameTime,
    state: PlannerState | None = None,
    grid: TimeGrid | None = None,
    fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None = None,
    earliest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] = MappingProxyType({}),
    cancellable_types: Collection[UnitTypeId] = (),
    cancel_restart_delay: GameTime = GameTime.ZERO,
    stage_count: int = 1,
    keep_worker_split: bool = True,
    first_seconds_shown: float = 90.0,
) -> None:
    """Plan for `reward` from `state`, the game's start if `None`, over `horizon` within `time_limit` seconds, on the
    planner's defaults but with `grid`, `fluid_after`, `earliest_starts`, `cancellable_types`, `cancel_restart_delay`
    and `stage_count` stages of a minute with `keep_worker_split`, and print what came of it, with what the plan
    cancels, what it starts at its earliest start, and what it starts in its `first_seconds_shown`."""
    items = model.items_for(unit_types=reward.unit_types, upgrades=reward.upgrades)
    if state is None:
        state = _make_game_start_state()
    planner = StatePlanner(model.game_data, solver=solver)
    grid = TimeGrid.doubling() if grid is None else grid
    started = time.perf_counter()
    inputs = planner._make_plan_inputs(
        reward,
        state,
        horizon=horizon,
        economy=EconomyModel(),
        expected_losses={},
        start_limits={},
        earliest_starts=earliest_starts,
        latest_starts={},
        cancellable_types=cancellable_types,
        cancel_penalties=0.0,
        cancel_restart_delay=cancel_restart_delay,
        # The expansions a plan may take: three full bases.
        planned_expansions=(PlannedExpansion(mineral_fields=8, geysers=2),) * 3,
        grid=grid,
        fluid_after=fluid_after,
        add_on_hosts_apart_for=GameTime.INFINITE,
        max_ignored_overrun_fraction=0.25,
        unlock_fraction=1.0,
        spendable_income_fraction=0.5,
    )
    program = PlanProgram(inputs)
    built = time.perf_counter() - started
    staged_solve = StagedSolve(
        inputs,
        grid=grid,
        stage_count=stage_count,
        stage_duration=GameTime(minutes=1),
        keep_worker_split=keep_worker_split,
    )
    plan = staged_solve.solve(
        time_limit=time_limit,
        solver=solver,
        node_limit=None,
        relative_gap=1e-4,
        display=False,
        gurobi_threads=1,
        gurobi_presolve_with_highs=True,
    )
    size = (
        f"{len(items)} items, {len(inputs.edge_seconds) - 1} intervals, {program.linear_program.integral_count} "
        f"integers, built in {built * 1000:.0f} ms"
    )
    if plan is None:
        print(f"{label}: {size}, no plan within {time_limit} s")
        return

    counts = Counter(planned.product.name for planned in plan.items)
    report = plan.solve_report
    print(
        f"{label}: {size}, {report.seconds:.2f} s by {report.solver.value}, reward {plan.reward:.1f}, "
        f"gap {report.gap:.1e}"
        f"{', optimal' if report.is_optimal else ''}"
    )
    if stage_count > 1:
        print(f"    in stages: {len(plan.intervals)} intervals, at most {report.program_size.to_string()}")
    print(f"    counts: {dict(counts)}")
    if cancellable_types:
        print(
            f"    cancels: {', '.join(cancellation.product.name for cancellation in plan.cancellations) or 'nothing'}"
        )
    if earliest_starts:
        at_earliest_start = sorted(
            {planned.product.name for planned in plan.items if earliest_starts.get(planned.product) == planned.start}
        )
        print(f"    at its earliest start: {', '.join(at_earliest_start) or 'nothing'}")
    first = [planned for planned in plan.items if (planned.start - plan.time).seconds < first_seconds_shown]
    starts = (f"{(planned.start - plan.time).seconds:.0f}s {planned.product.name}" for planned in first)
    print(f"    first {first_seconds_shown:.0f} s: " + ", ".join(starts))


def _run_reference(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The reference configuration at each half-life."""
    for half_life in half_lives:
        reward = Reward.from_unit_weights(_SATURATING_WEIGHT_CURVES, half_life=half_life)
        _solve_and_print(
            f"reference, {_half_life_label(half_life)}",
            model,
            reward,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
        )


def _run_replans(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The unsaturated reward from each mid-game state, at each half-life."""
    for name, state in _mid_game_states().items():
        for half_life in half_lives:
            _solve_and_print(
                f"replan at {name}, {_half_life_label(half_life)}",
                model,
                Reward.from_unit_weights(_UNSATURATED_WEIGHT_CURVES, half_life=half_life),
                time_limit=time_limit,
                solver=solver,
                horizon=horizon,
                state=state,
            )


def _run_items(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The wide reward from the game's start and from each mid-game state, at each half-life."""
    # What each of the first six units of ten more army types is worth a second, each one after them a third of it.
    first_six_weights = {
        UnitTypeId.SIEGE_TANK: 4.0,
        UnitTypeId.VIKING: 3.0,
        UnitTypeId.HELLION: 1.2,
        UnitTypeId.CYCLONE: 3.0,
        UnitTypeId.LIBERATOR: 3.5,
        UnitTypeId.WIDOW_MINE: 1.5,
        UnitTypeId.THOR: 7.0,
        UnitTypeId.GHOST: 4.0,
        UnitTypeId.RAVEN: 3.5,
        UnitTypeId.BANSHEE: 3.5,
    }
    # What each of eight upgrades is worth a second once done.
    upgrade_weights = {
        UpgradeId.STIMPACK: 20.0,
        UpgradeId.COMBAT_SHIELD: 10.0,
        UpgradeId.CONCUSSIVE_SHELLS: 6.0,
        UpgradeId.TERRAN_INFANTRY_WEAPONS_1: 12.0,
        UpgradeId.TERRAN_INFANTRY_ARMOR_1: 10.0,
        UpgradeId.TERRAN_INFANTRY_WEAPONS_2: 14.0,
        UpgradeId.TERRAN_INFANTRY_ARMOR_2: 12.0,
        UpgradeId.TERRAN_VEHICLE_WEAPONS_1: 8.0,
    }
    curves: dict[UnitTypeId, WeightCurve] = dict(_UNSATURATED_WEIGHT_CURVES)
    for unit_type, weight in first_six_weights.items():
        curves[unit_type] = WeightCurve((WeightSegment(weight=weight, end_count=6), WeightSegment(weight=weight / 3)))
    for name, state in ({"0:00": _make_game_start_state()} | _mid_game_states()).items():
        for half_life in half_lives:
            _solve_and_print(
                f"wide reward at {name}, {_half_life_label(half_life)}",
                model,
                Reward.from_unit_weights(curves, upgrade_weights=upgrade_weights, half_life=half_life),
                time_limit=time_limit,
                solver=solver,
                horizon=horizon,
                state=state,
            )


def _run_cancellations(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The unsaturated reward from each mid-game state with structures going up, at each half-life: with nothing
    cancellable, with every structure, and with every structure but none of a cancelled one's type started for 30
    seconds."""
    for name, state in _mid_game_states_with_structures_going_up().items():
        for half_life in half_lives:
            for label, cancellable_types, cancel_restart_delay in (
                ("no cancelling", (), GameTime.ZERO),
                ("cancelling", UnitType.Structure.type_ids, GameTime.ZERO),
                ("cancelling, no restart for 30 s", UnitType.Structure.type_ids, GameTime(seconds=30)),
            ):
                _solve_and_print(
                    f"replan at {name}, {_half_life_label(half_life)}, {label}",
                    model,
                    Reward.from_unit_weights(_UNSATURATED_WEIGHT_CURVES, half_life=half_life),
                    time_limit=time_limit,
                    solver=solver,
                    horizon=horizon,
                    state=state,
                    cancellable_types=cancellable_types,
                    cancel_restart_delay=cancel_restart_delay,
                )


def _run_opening(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The unsaturated reward with Stimpack from the game's start at each half-life, every start whole on intervals
    of 3 seconds to 2:01, of 6 to 4:03 and of 12 after: with no earliest start, and with one for everything past the
    first barracks, each on an edge of the grid."""
    fine_for_four_minutes = TimeGrid(
        segments=[
            GridSegment(interval_duration=GameTime(steps=68), end=GameTime(steps=2720)),
            GridSegment(interval_duration=GameTime(steps=136), end=GameTime(steps=5440)),
            GridSegment(interval_duration=GameTime(steps=272), end=GameTime.INFINITE),
        ]
    )
    earliest_starts: dict[UnitTypeId | UpgradeId, GameTime] = {
        UnitTypeId.ORBITAL_COMMAND: GameTime(steps=68 * 26),
        UnitTypeId.TECH_LAB_BARRACKS: GameTime(steps=68 * 26),
        UnitTypeId.REACTOR_BARRACKS: GameTime(steps=68 * 30),
        UnitTypeId.MARAUDER: GameTime(steps=68 * 30),
        UpgradeId.STIMPACK: GameTime(steps=68 * 30),
        UnitTypeId.FACTORY: GameTime(steps=136 * 24),
        UnitTypeId.STARPORT: GameTime(steps=136 * 30),
        UnitTypeId.REACTOR_STARPORT: GameTime(steps=136 * 36),
        UnitTypeId.MEDIVAC: GameTime(steps=136 * 36),
    }
    for half_life in half_lives:
        for label, earliest_starts_of_the_solve in (("no earliest start", {}), ("earliest starts", earliest_starts)):
            _solve_and_print(
                f"opening, {_half_life_label(half_life)}, {label}",
                model,
                Reward.from_unit_weights(
                    _UNSATURATED_WEIGHT_CURVES, upgrade_weights={UpgradeId.STIMPACK: 10.0}, half_life=half_life
                ),
                time_limit=time_limit,
                solver=solver,
                horizon=horizon,
                grid=fine_for_four_minutes,
                fluid_after=lambda _: GameTime.INFINITE,
                earliest_starts=earliest_starts_of_the_solve,
                first_seconds_shown=150.0,
            )


def _run_stages(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The reward of `opening` from the game's start at each half-life, on a grid that is fine for a minute: in one
    stage, in four, and in four that may divide the workers of the stages before anew."""
    fine_for_a_minute = TimeGrid(
        segments=[
            GridSegment(interval_duration=GameTime(steps=68), end=GameTime(steps=1360)),
            GridSegment(interval_duration=GameTime(steps=136), end=GameTime(steps=2720)),
            GridSegment(interval_duration=GameTime(steps=272), end=GameTime(steps=4080)),
            GridSegment(interval_duration=GameTime(steps=544), end=GameTime.INFINITE),
        ]
    )
    for half_life in half_lives:
        for label, stage_count, keep_worker_split in (
            ("one stage", 1, True),
            ("four stages", 4, True),
            ("four stages, workers divided anew", 4, False),
        ):
            _solve_and_print(
                f"stages, {_half_life_label(half_life)}, {label}",
                model,
                Reward.from_unit_weights(
                    _UNSATURATED_WEIGHT_CURVES, upgrade_weights={UpgradeId.STIMPACK: 10.0}, half_life=half_life
                ),
                time_limit=time_limit,
                solver=solver,
                horizon=horizon,
                grid=fine_for_a_minute,
                fluid_after=lambda _: GameTime(minutes=1),
                stage_count=stage_count,
                keep_worker_split=keep_worker_split,
                first_seconds_shown=150.0,
            )


def _half_life_label(half_life: GameTime | None) -> str:
    """How a solve's label names `half_life`."""
    return f"half-life {'none' if half_life is None else f'{half_life.seconds:.0f} s'}"


_CASE_RUNNERS: Mapping[str, Callable[..., None]] = {
    "reference": _run_reference,
    "replans": _run_replans,
    "items": _run_items,
    "cancellations": _run_cancellations,
    "opening": _run_opening,
    "stages": _run_stages,
}


if __name__ == "__main__":
    main()
