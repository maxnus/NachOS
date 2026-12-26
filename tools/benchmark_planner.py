"""Benchmark the build planner on the cases of its toy, from the game's data rather than the toy's 14 hand-written
items: each solve's time, reward, gap and counts, and the first part of its plan.

The toy is the model the planner's design was measured on before the planner was built, and is not in the repository:
it was `tools/planner_toy/`, a `run*.py` for each experiment, in the first commit of pull request #239, f1da1b6.

| Case | What it solves |
|---|---|
| `reference` | the planner's defaults, with a discounted concave reward and walks, at each half-life |
| `replans` | the reference from two made-up states in the middle of a game, at 3:00 and at 6:00 |
| `items` | the reference with a wide reward, 38 items, from the game's start and the states of `replans` |
| `grids` | the toy's run7: its four grids, every start whole for 90 seconds and fluid after |
| `fluid-after` | its run8: whole for 90 seconds, its structures whole throughout, and the planner's default |
| `rewards` | its run9: the linear reward against the concave one |
| `enemy` | its run10: covering an enemy armored, turning to air at 4:00, or air |
| `walks` | its run11: no walks against Terran's |
| `discount` | its run2's discount: the linear reward at each half-life |

`reference`, `replans` and `items` plan on the planner's defaults: its grid, its `fluid_after` and its 5 minutes, with
a walk of 25 seconds to the expansion and of 6 to anything else, and they value the stock left at the horizon as the
planner does by default, which is in their reward. `replans` is what a bot asks for most of its plans, and its reward
on marines, marauders and medivacs never saturates, each count still worth something. `items` adds ten more army types
and eight upgrades to it, 38 items where the toy's reward brings 14.

The toy's cases keep its grid, 2-second intervals doubling from 45 seconds, and its 10 minutes. Each values marines,
marauders and medivacs as the toy did, with no walks unless it says so, and nothing for the stock left at the horizon.

`--horizon` sets another time for any case, in seconds, and `--half-lives` the half-lives of the cases that take
them. Every case but `replans` and `items` plans from the start of a game, twelve SCVs on a main's eight fields beside
its command center, 50 minerals and 12 of 15 supply, and every case with at most three new command centers.

    uv run python tools/benchmark_planner.py reference --time-limit 3
    uv run python tools/benchmark_planner.py reference --time-limit 3 --horizon 600
    uv run python tools/benchmark_planner.py grids --time-limit 10
    uv run python tools/benchmark_planner.py reference --time-limit 3 --solver gurobi
"""

from __future__ import annotations

import argparse
import math
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

from sc2nachos import GameTime, Resources
from sc2nachos.extensions.planner import (
    BuildPlan,
    EconomyModel,
    GridSegment,
    PlannerState,
    ProducerActivity,
    Reward,
    RewardTerm,
    Solver,
    TimeGrid,
    UnitCompletion,
    WeightCurve,
    WeightSegment,
    WorkerBuild,
)
from sc2nachos.extensions.planner._plan_inputs import PlanInputs, PlannedExpansion
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._planner import fluid_after_seconds_of
from sc2nachos.extensions.planner._terran_model import TerranModel
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.testing import load_game_data

_TOY_WEIGHTS = {UnitTypeId.MARINE: 1.0, UnitTypeId.MARAUDER: 2.2, UnitTypeId.MEDIVAC: 2.5}
# The toy's run9: the first 30 marines at full weight, the next 30 at a third, then nothing; the others alike.
_TOY_WEIGHT_CURVES = {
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
# Like the toy's curves, but no count is worth nothing, so that the reward never saturates.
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
_NO_WALKS: Mapping[UnitTypeId, float] = MappingProxyType({})
_TOY_GRIDS = {
    "step": TimeGrid(
        segments=[
            GridSegment(interval_duration=GameTime(seconds=2), end=GameTime(seconds=90)),
            GridSegment(interval_duration=GameTime(seconds=30), end=GameTime(minutes=5)),
            GridSegment(interval_duration=GameTime(minutes=1), end=GameTime.INFINITE),
        ]
    ),
    "double60": TimeGrid.doubling(
        initial_interval_duration=GameTime(seconds=2), initial_interval_count=30, max_interval_doublings=4
    ),
    "double90": TimeGrid(
        segments=[
            GridSegment(interval_duration=GameTime(seconds=2), end=GameTime(seconds=90)),
            GridSegment(interval_duration=GameTime(seconds=4), end=GameTime(minutes=3)),
            GridSegment(interval_duration=GameTime(seconds=8), end=GameTime(minutes=6)),
            GridSegment(interval_duration=GameTime(seconds=16), end=GameTime.INFINITE),
        ]
    ),
    "double45": TimeGrid.doubling(
        initial_interval_duration=GameTime(seconds=2), initial_interval_count=22, max_interval_doublings=4
    ),
}
# The grid of the toy's later runs, which the planner's default was before it was cut to a worker's build time.
_TOY_DOUBLING_GRID = _TOY_GRIDS["double45"]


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
        "--horizon",
        type=float,
        help="the seconds each plan looks ahead: by default the planner's 300 for `reference`, `replans` and `items`, "
        "and the toy's 600 for the rest",
    )
    arguments = parser.parse_args()
    model = TerranModel(load_game_data())
    half_lives = [None if text == "none" else GameTime(seconds=float(text)) for text in arguments.half_lives.split(",")]
    # The cases on the planner's defaults plan over what `plan_now` does by default, the toy's over what the toy did.
    is_on_the_planners_defaults = arguments.case in ("reference", "replans", "items")
    default_horizon = GameTime(minutes=5) if is_on_the_planners_defaults else GameTime(minutes=10)
    horizon = default_horizon if arguments.horizon is None else GameTime(seconds=arguments.horizon)
    _CASE_RUNNERS[arguments.case](
        model, time_limit=arguments.time_limit, solver=Solver(arguments.solver), half_lives=half_lives, horizon=horizon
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
    unit_type: UnitTypeId, producer_type: UnitTypeId, seconds_left: float, *, needs_tech_lab: bool = False
) -> tuple[UnitCompletion, ProducerActivity]:
    """A unit of `unit_type` that a `producer_type` makes, done in `seconds_left`, and what keeps the producer busy
    until then, its tech lab too if the unit `needs_tech_lab`."""
    time_left = GameTime(seconds=seconds_left)
    producer_activity = ProducerActivity(
        producer_type=producer_type,
        time_until_start=GameTime.ZERO,
        time_left=time_left,
        needs_tech_lab=needs_tech_lab,
    )
    return UnitCompletion(unit_type=unit_type, time_left=time_left), producer_activity


def _mid_game_states() -> dict[str, PlannerState]:
    """Two made-up states in the middle of a game, after what the planner's best plan for the unsaturated reward at a
    half-life of 480 s expects there, its fractions made whole: two bases at 3:00, four barracks making marines and a
    marauder, a reactor and a supply depot going up; and at 6:00, five barracks and a starport."""
    at_3_minutes = [
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 10.0),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 10.0),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0),
        _make_unit_in_production(UnitTypeId.MARAUDER, UnitTypeId.BARRACKS, 5.0, needs_tech_lab=True),
        _make_unit_in_production(UnitTypeId.REACTOR_BARRACKS, UnitTypeId.BARRACKS, 20.0),
        _make_unit_in_production(UnitTypeId.SCV, UnitTypeId.ORBITAL_COMMAND, 4.0),
        _make_unit_in_production(UnitTypeId.SCV, UnitTypeId.ORBITAL_COMMAND, 4.0),
    ]
    at_6_minutes = [
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0),
        _make_unit_in_production(UnitTypeId.MARINE, UnitTypeId.BARRACKS, 2.0),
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


def _create_economy_model_from_walks(
    walks: Mapping[UnitTypeId, float], *, initial_harvest_delay: GameTime = GameTime.ZERO
) -> EconomyModel:
    """The default economy, but with a worker's walk to each structure in `walks`, and none to the others, and with
    `initial_harvest_delay`, by default none as in the toy, which moves a worker to or from a refinery for nothing."""
    return EconomyModel(
        initial_harvest_delay=initial_harvest_delay,
        builder_walk_time=lambda unit_type: GameTime(seconds=walks.get(unit_type, 0.0)),
    )


def _solve_and_print(
    label: str,
    model: TerranModel,
    reward: Reward,
    *,
    grid: TimeGrid,
    time_limit: float,
    solver: Solver,
    horizon: GameTime,
    fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None = None,
    economy: EconomyModel | None = None,
    state: PlannerState | None = None,
    first_seconds_shown: float = 90.0,
) -> BuildPlan | None:
    """Plan for `reward` from `state`, the game's start if `None`, over `horizon` on `grid` within `time_limit` seconds,
    each item whole for what `fluid_after` gives, as `Planner` takes it, by `economy`, with no walks if `None`, and
    print what came of it, with what the plan starts in its `first_seconds_shown`."""
    items = model.items_for(unit_types=reward.unit_types, upgrades=reward.upgrades)
    if state is None:
        state = _make_game_start_state()
    if economy is None:
        economy = _create_economy_model_from_walks(_NO_WALKS)
    started = time.perf_counter()
    inputs = PlanInputs(
        items=items,
        model=model,
        edge_seconds=grid.edge_seconds(horizon),
        state=state,
        reward=reward,
        economy=economy,
        start_limits={},
        # The expansions a plan may take: three full bases.
        planned_expansions=(PlannedExpansion(mineral_fields=8, geysers=2),) * 3,
        fluid_after_seconds=fluid_after_seconds_of(items, fluid_after=fluid_after, state=state, economy=economy),
        # The planner's defaults.
        max_ignored_overrun=0.25,
        unlock_fraction=1.0,
        spendable_income_fraction=0.5,
    )
    program = PlanProgram(inputs)
    built = time.perf_counter() - started
    plan = program.solve(time_limit=time_limit, solver=solver, node_limit=None, relative_gap=1e-4)
    intervals = len(inputs.edge_seconds) - 1
    size = (
        f"{len(items)} items, {intervals} intervals, {program.linear_program.integral_count} integers, "
        f"built in {built * 1000:.0f} ms"
    )
    if plan is None:
        print(f"{label}: {size}, no plan within {time_limit} s")
        return None

    counts = Counter(planned.product.name for planned in plan.items)
    report = plan.solve_report
    print(
        f"{label}: {size}, {report.seconds:.2f} s by {report.solver.value}, reward {plan.reward:.1f}, "
        f"gap {report.gap:.1e}"
        f"{', optimal' if report.is_optimal else ''}"
    )
    print(f"    counts: {dict(counts)}")
    first = [planned for planned in plan.items if (planned.start - plan.time).seconds < first_seconds_shown]
    starts = (f"{(planned.start - plan.time).seconds:.0f}s {planned.product.name}" for planned in first)
    print(f"    first {first_seconds_shown:.0f} s: " + ", ".join(starts))
    return plan


def _run_reference(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The reference configuration at each half-life."""
    for half_life in half_lives:
        reward = Reward.from_unit_weights(_TOY_WEIGHT_CURVES, half_life=half_life)
        _solve_and_print(
            f"reference, {_half_life_label(half_life)}",
            model,
            reward,
            grid=TimeGrid.doubling(),
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
            economy=_reference_economy(model),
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
                grid=TimeGrid.doubling(),
                time_limit=time_limit,
                solver=solver,
                horizon=horizon,
                economy=_reference_economy(model),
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
                grid=TimeGrid.doubling(),
                time_limit=time_limit,
                solver=solver,
                horizon=horizon,
                economy=_reference_economy(model),
                state=state,
            )


def _reference_economy(model: TerranModel) -> EconomyModel:
    """The reference configuration's economy: the default, its initial harvest delay too, but with a walk of 25 seconds
    to a command center, and of 6 to any other structure."""
    walks = dict.fromkeys(model.unit_items, 6.0) | {UnitTypeId.COMMAND_CENTER: 25.0}
    return _create_economy_model_from_walks(walks, initial_harvest_delay=EconomyModel().initial_harvest_delay)


def _half_life_label(half_life: GameTime | None) -> str:
    """How a solve's label names `half_life`."""
    return f"half-life {'none' if half_life is None else f'{half_life.seconds:.0f} s'}"


def _run_grids(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The toy's grids, every start whole for 90 seconds."""
    reward = Reward.from_unit_weights(_TOY_WEIGHTS, half_life=None, resource_weight=0.0)
    for name, grid in _TOY_GRIDS.items():
        _solve_and_print(
            f"grid {name}",
            model,
            reward,
            grid=grid,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
            fluid_after=_fluid_after_90_seconds,
        )


def _run_fluid_after(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """Every start whole for 90 seconds, against the toy's structures whole over the horizon, and the default."""
    reward = Reward.from_unit_weights(_TOY_WEIGHTS, half_life=None, resource_weight=0.0)
    for label, fluid_after in (
        ("everything whole for 90 s only", _fluid_after_90_seconds),
        ("structures whole over the horizon, the rest for 90 s", _fluid_after_as_in_the_toy),
        ("the planner's default", None),
    ):
        _solve_and_print(
            label,
            model,
            reward,
            grid=_TOY_DOUBLING_GRID,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
            fluid_after=fluid_after,
        )


def _run_rewards(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The linear reward against the concave one."""
    for label, reward in (
        ("linear", Reward.from_unit_weights(_TOY_WEIGHTS, half_life=None, resource_weight=0.0)),
        ("concave", Reward.from_unit_weights(_TOY_WEIGHT_CURVES, half_life=None, resource_weight=0.0)),
    ):
        _solve_and_print(
            f"{label} reward",
            model,
            reward,
            grid=_TOY_DOUBLING_GRID,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
        )


def _run_enemy(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """Covering each of the toy's enemies: a small standing value a unit, and the rest from covering the enemy."""
    standing_weights = {UnitTypeId.MARINE: 0.1, UnitTypeId.MARAUDER: 0.2, UnitTypeId.MEDIVAC: 0.1}
    effectiveness_against = {
        "air": {UnitTypeId.MARINE: 1.0, UnitTypeId.MARAUDER: 0.0},
        "armored": {UnitTypeId.MARINE: 0.3, UnitTypeId.MARAUDER: 1.0},
        "light": {UnitTypeId.MARINE: 0.8, UnitTypeId.MARAUDER: 0.3},
    }
    enemy_scenarios: Mapping[str, Mapping[str, Sequence[tuple[GameTime, float]]]] = {
        "armored": {"armored": [(GameTime.ZERO, 30.0)], "light": [(GameTime.ZERO, 10.0)], "air": []},
        "air-at-4:00": {
            "armored": [(GameTime.ZERO, 30.0)],
            "light": [(GameTime.ZERO, 10.0)],
            "air": [(GameTime(minutes=4), 25.0)],
        },
        "air": {"armored": [], "light": [(GameTime.ZERO, 10.0)], "air": [(GameTime.ZERO, 25.0)]},
    }
    for name, scenario in enemy_scenarios.items():
        coverages = [
            RewardTerm.from_units(effectiveness_against[kind], WeightCurve.constant(1.0, end_count=count), start=start)
            for kind, counts in scenario.items()
            for start, count in counts
        ]
        reward = Reward.from_unit_weights(standing_weights, terms=coverages, half_life=None, resource_weight=0.0)
        plan = _solve_and_print(
            f"enemy {name}",
            model,
            reward,
            grid=_TOY_DOUBLING_GRID,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
        )
        if plan is not None:
            _print_starts_by_minute(plan, (UnitTypeId.MARINE, UnitTypeId.MARAUDER))


def _run_walks(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """No walks against the toy's Terran walks: the seconds there, and back, to each structure."""
    toy_walks = {
        UnitTypeId.COMMAND_CENTER: 25.0,
        UnitTypeId.SUPPLY_DEPOT: 6.0,
        UnitTypeId.REFINERY: 5.0,
        UnitTypeId.BARRACKS: 8.0,
        UnitTypeId.FACTORY: 8.0,
        UnitTypeId.STARPORT: 8.0,
    }
    reward = Reward.from_unit_weights(_TOY_WEIGHTS, half_life=None, resource_weight=0.0)
    for label, walks in (("no walks", _NO_WALKS), ("Terran walks", toy_walks)):
        _solve_and_print(
            label,
            model,
            reward,
            grid=_TOY_DOUBLING_GRID,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
            economy=_create_economy_model_from_walks(walks),
        )


def _run_discount(
    model: TerranModel, *, time_limit: float, solver: Solver, half_lives: Sequence[GameTime | None], horizon: GameTime
) -> None:
    """The linear reward at each half-life."""
    for half_life in half_lives:
        reward = Reward.from_unit_weights(_TOY_WEIGHTS, half_life=half_life, resource_weight=0.0)
        _solve_and_print(
            _half_life_label(half_life),
            model,
            reward,
            grid=_TOY_DOUBLING_GRID,
            time_limit=time_limit,
            solver=solver,
            horizon=horizon,
        )


def _fluid_after_90_seconds(item: UnitTypeId | UpgradeId) -> GameTime | None:
    """Every unit type whole for 90 seconds, as in the toy's runs before run8, and an upgrade by its default."""
    return GameTime(seconds=90) if isinstance(item, UnitTypeId) else None


def _fluid_after_as_in_the_toy(item: UnitTypeId | UpgradeId) -> GameTime | None:
    """The toy's run8: townhalls, their morphs and the structures that make or research something whole over the
    horizon, the other unit types for 90 seconds, and an upgrade by its default."""
    if not isinstance(item, UnitTypeId):
        return None

    whole_over_the_horizon = (
        UnitTypeId.COMMAND_CENTER,
        UnitTypeId.ORBITAL_COMMAND,
        UnitTypeId.PLANETARY_FORTRESS,
        UnitTypeId.BARRACKS,
        UnitTypeId.FACTORY,
        UnitTypeId.STARPORT,
        UnitTypeId.ENGINEERING_BAY,
        UnitTypeId.ARMORY,
        UnitTypeId.GHOST_ACADEMY,
        UnitTypeId.FUSION_CORE,
    )
    return GameTime.INFINITE if item in whole_over_the_horizon else GameTime(seconds=90)


def _print_starts_by_minute(plan: BuildPlan, unit_types: Sequence[UnitTypeId]) -> None:
    """How many of each of `unit_types` the plan starts in each of its minutes."""
    minutes = math.ceil((plan.intervals[-1].end.time - plan.time).seconds / 60)
    for unit_type in unit_types:
        by_minute = Counter(
            int((planned.start - plan.time).seconds // 60) for planned in plan.items if planned.product is unit_type
        )
        print(
            f"    {unit_type.name:>9} started a minute: "
            + " ".join(f"{by_minute[minute]:3d}" for minute in range(minutes))
        )


_CASE_RUNNERS: Mapping[str, Callable[..., None]] = {
    "reference": _run_reference,
    "grids": _run_grids,
    "fluid-after": _run_fluid_after,
    "rewards": _run_rewards,
    "enemy": _run_enemy,
    "walks": _run_walks,
    "discount": _run_discount,
    "replans": _run_replans,
    "items": _run_items,
}


if __name__ == "__main__":
    main()
