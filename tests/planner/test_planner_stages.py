"""A plan solved in stages: the grid starts over with each, and each keeps what those before it decided."""

import dataclasses
from typing import Any

import pytest
from loguru import logger

from planner_support import (
    GAME_DATA,
    NODE_LIMIT,
    make_game_start_state,
    make_main_base_game,
    whole_over_any_horizon,
)
from sc2nachos import Api, GameTime, Resources
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import (
    BuildPlan,
    GridSegment,
    PlanItem,
    PlannedExpansion,
    Planner,
    PlannerState,
    ProductionKind,
    Reward,
    Solver,
    SolveReport,
    StatePlanner,
    TimeGrid,
    WorkerBuild,
)
from sc2nachos.extensions.planner._milp import SolverSettings
from sc2nachos.extensions.planner._plan_program import PlanProgram, PlanSolution
from sc2nachos.ids import UnitTypeId, UpgradeId

# Intervals of 4 seconds for 16, then of 8.
_GRID = TimeGrid(
    segments=[
        GridSegment(interval_duration=GameTime(seconds=4), end=GameTime(seconds=16)),
        GridSegment(interval_duration=GameTime(seconds=8), end=GameTime.INFINITE),
    ]
)


_REWARD = Reward.from_unit_weights({UnitTypeId.SCV: 1.0, UnitTypeId.MARINE: 2.0}, half_life=None)


def _make_state_with_a_barracks() -> PlannerState:
    """A game's start with a barracks, a refinery with no collector and room for a few units more."""
    return make_game_start_state(
        minerals=150.0,
        supply_cap=23.0,
        units={
            UnitTypeId.SCV: 12,
            UnitTypeId.COMMAND_CENTER: 1,
            UnitTypeId.SUPPLY_DEPOT: 1,
            UnitTypeId.BARRACKS: 1,
            UnitTypeId.REFINERY: 1,
        },
        gas_buildings_with_vespene=1,
        free_geysers=1,
    )


def _plan_in_stages(
    stage_count: int, *, stage_seconds: float = 16.0, state: PlannerState | None = None, **arguments: Any
) -> BuildPlan:
    """The best plan from `state`, by default one with a barracks, over 64 seconds on `_GRID`, in `stage_count` stages
    of `stage_seconds`, whole throughout, but for `arguments`."""
    settings: dict[str, Any] = {
        "horizon": GameTime(seconds=64),
        "grid": _GRID,
        "fluid_after": whole_over_any_horizon,
        "time_limit": None,
        "node_limit": NODE_LIMIT,
        **arguments,
    }
    plan = StatePlanner(GAME_DATA).plan(
        settings.pop("reward", _REWARD),
        _make_state_with_a_barracks() if state is None else state,
        stage_count=stage_count,
        stage_duration=GameTime(seconds=stage_seconds),
        **settings,
    )
    assert plan is not None
    return plan


def _edge_seconds(plan: BuildPlan) -> list[float]:
    """The seconds after the plan's start of each edge of its intervals, to a tenth."""
    return [0.0, *(round((interval.end.time - plan.time).seconds, 1) for interval in plan.intervals)]


def _items_before(plan: BuildPlan, seconds: float) -> list[PlanItem]:
    """What `plan` starts before `seconds` after its start."""
    return [item for item in plan.items if (item.start - plan.time).seconds < seconds - 0.1]


class TestStageGrids:
    def test_the_grid_starts_over_with_each_stage_and_the_horizon_stays(self) -> None:
        in_one, in_two, in_three = (_edge_seconds(_plan_in_stages(count)) for count in (1, 2, 3))

        assert in_one == pytest.approx([0, 4, 8, 12, 16, 24, 32, 40, 48, 56, 64], abs=0.1)
        assert in_two == pytest.approx([0, 4, 8, 12, 16, 20, 24, 28, 32, 40, 48, 56, 64], abs=0.1)
        assert in_three == pytest.approx([0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 56, 64], abs=0.1)

    def test_a_stage_ends_at_the_first_edge_at_or_after_its_duration(self) -> None:
        """13 seconds are 16 on intervals of 4, and 1 second is the first interval."""
        assert _edge_seconds(_plan_in_stages(2, stage_seconds=13)) == _edge_seconds(_plan_in_stages(2))
        assert _edge_seconds(_plan_in_stages(2, stage_seconds=1)) == pytest.approx(
            [0, 4, 8, 12, 16, 20, 28, 36, 44, 52, 60, 64], abs=0.1
        )

    @pytest.mark.parametrize("stage_seconds", [64.0, 500.0])
    def test_no_stage_starts_at_the_horizon(self, stage_seconds: float) -> None:
        in_stages = _plan_in_stages(9, stage_seconds=stage_seconds)

        assert _edge_seconds(in_stages) == _edge_seconds(_plan_in_stages(1))
        assert in_stages.solve_report.is_optimal

    def test_more_stages_than_the_horizon_holds_are_as_many_as_it_does(self) -> None:
        assert _edge_seconds(_plan_in_stages(9)) == _edge_seconds(_plan_in_stages(4))

    @pytest.mark.parametrize(
        "arguments", [{"stage_count": 0}, {"stage_duration": GameTime.ZERO}, {"stage_duration": GameTime(seconds=-1)}]
    )
    def test_no_stage_or_one_of_no_length_is_refused(self, arguments: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="stage"):
            StatePlanner(GAME_DATA).plan(_REWARD, make_game_start_state(), **arguments)


class TestKeptDecisions:
    def test_a_stage_keeps_what_the_stages_before_started(self) -> None:
        """Each stage more leaves what was started before it as it was."""
        plans = [_plan_in_stages(count) for count in (1, 2, 3)]

        assert _items_before(plans[0], 16) == _items_before(plans[1], 16) == _items_before(plans[2], 16) != []
        assert _items_before(plans[1], 32) == _items_before(plans[2], 32)
        assert len(_items_before(plans[1], 32)) > len(_items_before(plans[1], 16))

    def test_it_keeps_no_start_in_fractions_whatever_fluid_after_says(self) -> None:
        """With everything fluid from a stage's start, the last stage alone starts anything in fractions."""
        plan = _plan_in_stages(3, fluid_after=lambda _: GameTime.ZERO)

        assert not any(item.is_fluid for item in _items_before(plan, 32))
        assert all(item.is_fluid for item in plan.items if item not in _items_before(plan, 32))

    def test_it_tells_hosts_with_an_add_on_apart_in_what_it_keeps(self) -> None:
        plan = _plan_in_stages(
            2,
            add_on_hosts_apart_for=GameTime.ZERO,
            reward=Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
        )

        marines = [item for item in plan.items if item.product is UnitTypeId.MARINE]
        kept = [marine for marine in marines if marine in _items_before(plan, 16)]
        assert kept
        assert [marine.producer_has_add_on for marine in kept] == [False] * len(kept)
        assert all(marine.producer_has_add_on is None for marine in marines if marine not in kept)

    def test_it_keeps_what_the_plan_cancels(self) -> None:
        """A command center half built is worth nothing to a plan for marines, whose first stage cancels it for its
        refund, and the next stages leave it cancelled."""
        state = dataclasses.replace(
            _make_state_with_a_barracks(),
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.COMMAND_CENTER,
                    time_left=GameTime(seconds=50),
                    builder_walks_there=False,
                    unit_id=7,
                ),
            ),
        )
        marines = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)

        plans = [
            _plan_in_stages(count, state=state, reward=marines, cancellable_types=UnitTypeId.COMMAND_CENTER)
            for count in (1, 3)
        ]

        assert [[cancelled.unit_id for cancelled in plan.cancellations] for plan in plans] == [[7], [7]]
        assert plans[1].cancellations[0].kind is ProductionKind.BUILD
        assert _items_before(plans[0], 16) == _items_before(plans[1], 16)

    def test_it_keeps_the_division_of_the_workers_unless_told_not_to(self) -> None:
        """A plan for a reactor, which needs vespene: a second stage keeps the workers of the first, and one that may
        divide them anew starts the same things in it and is worth at least as much."""
        reward = Reward.from_unit_weights({UnitTypeId.REACTOR_BARRACKS: 50.0, UnitTypeId.MARINE: 1.0}, half_life=None)
        in_one = _plan_in_stages(1, reward=reward)
        kept = _plan_in_stages(2, reward=reward)
        divided_anew = _plan_in_stages(2, reward=reward, keep_worker_split=False)

        def workers_in_the_first_stage(plan: BuildPlan) -> list[float]:
            return [count for interval in plan.intervals[:4] for count in (interval.miners, interval.collectors)]

        assert workers_in_the_first_stage(kept) == pytest.approx(workers_in_the_first_stage(in_one), abs=1e-6)
        assert any(interval.collectors > 0 for interval in kept.intervals[:4])
        assert workers_in_the_first_stage(divided_anew) != pytest.approx(workers_in_the_first_stage(in_one), abs=0.1)
        assert _items_before(divided_anew, 16) == _items_before(in_one, 16)
        assert divided_anew.reward >= kept.reward * (1 - 1e-4)

    def test_a_plan_in_stages_never_spends_what_it_does_not_have(self) -> None:
        """Whether the workers are divided anew or not, what the stages before started stays paid for."""
        for keep_worker_split in (True, False):
            plan = _plan_in_stages(3, keep_worker_split=keep_worker_split)

            stocks = [interval.end.resources for interval in plan.intervals]
            assert min(stock.minerals for stock in stocks) >= -1e-6
            assert min(stock.vespene for stock in stocks) >= -1e-6


class TestLimits:
    """The limits a plan in stages is solved within, on solves that say they took a second each."""

    @pytest.fixture
    def time_limits(self, monkeypatch: pytest.MonkeyPatch) -> list[float | None]:
        """The time limit each stage was handed, every stage's solve saying it took 1 second."""
        limits: list[float | None] = []
        solve = PlanProgram.solve

        def solve_in_a_second(program: PlanProgram, solver_settings: SolverSettings) -> PlanSolution | None:
            limits.append(solver_settings.time_limit)
            solution = solve(program, dataclasses.replace(solver_settings, time_limit=None))
            assert solution is not None
            (stage_report,) = solution.plan.solve_report.stages
            report = SolveReport(stages=(dataclasses.replace(stage_report, seconds=1.0),), stage_count=1)
            return dataclasses.replace(solution, plan=dataclasses.replace(solution.plan, solve_report=report))

        monkeypatch.setattr(PlanProgram, "solve", solve_in_a_second)
        return limits

    def test_each_stage_takes_an_equal_share_of_what_is_left_of_the_time(self, time_limits: list[float | None]) -> None:
        report = _plan_in_stages(3, time_limit=9.0).solve_report

        assert time_limits == [3.0, 4.0, 7.0]
        assert report.seconds == 3.0
        assert report.is_optimal

    def test_without_a_time_limit_no_stage_has_one(self, time_limits: list[float | None]) -> None:
        _plan_in_stages(2, time_limit=None)

        assert time_limits == [None, None]

    def test_with_no_time_left_the_plan_is_that_of_the_last_stage_solved(self, time_limits: list[float | None]) -> None:
        plan = _plan_in_stages(3, time_limit=1.5)

        assert len(time_limits) == 2
        assert _edge_seconds(plan) == _edge_seconds(_plan_in_stages(2))
        assert (len(plan.solve_report.stages), plan.solve_report.stage_count) == (2, 3)
        assert not plan.solve_report.is_optimal

    def test_a_stage_that_finds_no_plan_leaves_that_of_the_stage_before(self, monkeypatch: pytest.MonkeyPatch) -> None:
        in_one = _plan_in_stages(1)
        solve = PlanProgram.solve
        solved: list[PlanProgram] = []

        def solve_the_first_alone(program: PlanProgram, solver_settings: SolverSettings) -> PlanSolution | None:
            solved.append(program)
            return solve(program, solver_settings) if len(solved) == 1 else None

        monkeypatch.setattr(PlanProgram, "solve", solve_the_first_alone)
        warnings: list[str] = []
        sink = logger.add(lambda message: warnings.append(message.record["message"]), level="WARNING")
        try:
            plan = _plan_in_stages(3)
        finally:
            logger.remove(sink)

        assert len(solved) == 2
        assert plan.items == in_one.items
        assert plan.intervals == in_one.intervals
        assert not plan.solve_report.is_optimal
        assert warnings == ["Only 1 of a plan's 3 stages were solved"]

    def test_the_report_holds_each_stage_whose_programs_grow(self) -> None:
        """A stage has more intervals than the one before. Stages the horizon has no room for are not counted."""
        report = _plan_in_stages(9).solve_report

        row_counts = [stage.program_size.constraint_count for stage in report.stages]
        assert report.stage_count == len(row_counts) == 4
        assert row_counts == sorted(set(row_counts))


def test_the_planner_of_a_game_plans_in_stages() -> None:
    api = Api(extensions=Planner)
    plans: list[BuildPlan] = []

    @api.on(TurnEvent)
    def plan_in_two_stages(_: TurnEvent) -> None:
        plan = api.extensions.plan_now(
            _REWARD,
            horizon=GameTime(seconds=64),
            grid=_GRID,
            stage_count=2,
            stage_duration=GameTime(seconds=16),
            keep_worker_split=False,
            time_limit=None,
            node_limit=NODE_LIMIT,
        )
        assert plan is not None
        plans.append(plan)

    api.play(make_main_base_game().joined())

    assert _edge_seconds(plans[0]) == pytest.approx([0, 4, 8, 12, 16, 20, 24, 28, 32, 40, 48, 56, 64], abs=0.1)


def test_a_start_a_rounding_error_off_whole_does_not_stop_the_next_stage() -> None:
    """Gurobi leaves starts of the first stage's plan 2e-7 off whole here, and the workers fit those: held as they are
    beside the starts in whole numbers, they would leave the second stage no plan."""
    state = PlannerState(
        time=GameTime(steps=3562),
        resources=Resources(277, 176),
        supply_used=37,
        supply_cap=38,
        units={UnitTypeId.SCV: 37, UnitTypeId.COMMAND_CENTER: 2, UnitTypeId.SUPPLY_DEPOT: 1, UnitTypeId.BARRACKS: 2},
        idle_workers=3,
        mineral_fields=16,
        free_geysers=4,
    )
    reward = Reward.from_unit_weights(
        {UnitTypeId.MARINE: 1.0, UnitTypeId.MARAUDER: 1.5, UnitTypeId.SCV: 0.1},
        upgrade_weights={UpgradeId.STIMPACK: 30.0},
        half_life=None,
    )

    plan = StatePlanner(GAME_DATA, solver=Solver.GUROBI).plan(
        reward,
        state,
        horizon=GameTime(minutes=4),
        planned_expansions=[PlannedExpansion(mineral_fields=8, geysers=2)],
        stage_count=2,
        stage_duration=GameTime(seconds=30),
        time_limit=None,
        node_limit=NODE_LIMIT,
        relative_gap=1e-3,
    )

    assert plan is not None
    assert plan.solve_report.is_optimal
