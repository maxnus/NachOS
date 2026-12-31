"""A plan solved in stages, each on a grid that starts over where the stage before it ends."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from loguru import logger

from sc2nachos.extensions.planner._build_plan import SolveReport, StageReport
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE
from sc2nachos.gametime import GameTime

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._build_plan import BuildPlan
    from sc2nachos.extensions.planner._kept_decisions import KeptDecisions
    from sc2nachos.extensions.planner._milp import Solver
    from sc2nachos.extensions.planner._plan_inputs import PlanInputs
    from sc2nachos.extensions.planner._time_grid import TimeGrid


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanStage:
    """One stage of a plan: the grid it is solved on, and how much of it the stages before have decided."""

    edge_seconds: tuple[float, ...]
    """The edges of its intervals, in seconds from the plan's start: up to the stage's start those of the stage
    before, and from there the grid's from its own start."""
    kept_interval_count: int
    """How many of its first intervals the stages before have decided: the stage starts where they end."""

    @property
    def start_seconds(self) -> float:
        """When it starts, in seconds from the plan's start."""
        return self.edge_seconds[self.kept_interval_count]

    def next_stage(self, grid: TimeGrid, *, duration_seconds: float) -> PlanStage | None:
        """The stage after this one, which starts at the first edge at least `duration_seconds` after this one's start
        and has `grid` start over there, or `None` where that is the horizon."""
        edges = self.edge_seconds
        horizon_seconds = edges[-1]
        earliest_start = self.start_seconds + duration_seconds - SECONDS_TOLERANCE
        kept_interval_count = next(
            (index for index, edge in enumerate(edges) if edge >= earliest_start), len(edges) - 1
        )
        start = edges[kept_interval_count]
        if start >= horizon_seconds:
            return None

        edges_from_start = grid.edge_seconds(GameTime(seconds=horizon_seconds - start))
        return PlanStage(
            edge_seconds=(
                *edges[:kept_interval_count],
                *(start + edge for edge in edges_from_start[:-1]),
                horizon_seconds,
            ),
            kept_interval_count=kept_interval_count,
        )


@final
class StagedPlanSolver:
    """Solves one plan from `inputs` in at most `stage_count` stages of `stage_duration` each, on `grid`. Every stage
    solves the whole plan, from the state to the horizon, and holds what the stages before decided up to its start;
    with `keep_worker_split` the division of the workers too.

    `fluid_after_seconds` and `add_on_hosts_apart_seconds` of `inputs` are those of the first stage; later stages count
    them from their own start.
    """

    __slots__ = ("_inputs", "_keep_worker_split", "_stages")

    def __init__(
        self,
        inputs: PlanInputs,
        *,
        grid: TimeGrid,
        stage_count: int,
        stage_duration: GameTime,
        keep_worker_split: bool,
    ) -> None:
        self._inputs = inputs
        self._keep_worker_split = keep_worker_split
        stages: list[PlanStage] = []
        stage: PlanStage | None = PlanStage(edge_seconds=tuple(inputs.edge_seconds), kept_interval_count=0)
        while stage is not None and len(stages) < stage_count:
            stages.append(stage)
            stage = stage.next_stage(grid, duration_seconds=stage_duration.seconds)
        self._stages = tuple(stages)

    def solve(
        self,
        *,
        solver: Solver,
        time_limit: float | None,
        node_limit: int | None,
        relative_gap: float,
        display: bool,
        gurobi_threads: int,
        gurobi_presolve_with_highs: bool,
    ) -> BuildPlan | None:
        """The last stage's plan, or `None` if the first finds none. Where a later stage finds none, it is the plan of
        the stage before. The stages share `time_limit`: each may take an equal part of what those before it left.
        `node_limit` and `relative_gap` hold for each."""
        plan: BuildPlan | None = None
        reports: list[StageReport] = []
        kept_decisions: KeptDecisions | None = None
        for index in range(len(self._stages)):
            seconds_left = None if time_limit is None else time_limit - sum(report.seconds for report in reports)
            if seconds_left is not None and seconds_left <= 0:
                break

            program = PlanProgram(dataclasses.replace(self._make_stage_inputs(index), kept_decisions=kept_decisions))
            solution = program.solve(
                solver=solver,
                time_limit=None if seconds_left is None else seconds_left / (len(self._stages) - index),
                node_limit=node_limit,
                relative_gap=relative_gap,
                display=display,
                gurobi_threads=gurobi_threads,
                gurobi_presolve_with_highs=gurobi_presolve_with_highs,
            )
            if solution is None:
                break

            plan = solution.plan
            reports.extend(plan.solve_report.stages)
            if index + 1 < len(self._stages):
                kept_decisions = program.to_kept_decisions(
                    solution,
                    interval_count=self._stages[index + 1].kept_interval_count,
                    keep_worker_split=self._keep_worker_split,
                )
        if plan is None:
            return None

        if len(reports) < len(self._stages):
            logger.warning("Only {} of a plan's {} stages were solved", len(reports), len(self._stages))
        return dataclasses.replace(plan, solve_report=SolveReport(stages=tuple(reports), stage_count=len(self._stages)))

    def _make_stage_inputs(self, stage_index: int) -> PlanInputs:
        """The inputs of the stage at `stage_index`: on its grid, whole and with hosts apart for as long from its start
        as `inputs` say of the first, and at least until the next stage starts, so that a stage decides nothing in
        fractions and nothing about a host it does not tell apart."""
        inputs = self._inputs
        stage = self._stages[stage_index]
        is_last = stage_index + 1 == len(self._stages)
        next_start_seconds = 0.0 if is_last else self._stages[stage_index + 1].start_seconds
        return dataclasses.replace(
            inputs,
            edge_seconds=stage.edge_seconds,
            fluid_after_seconds=[
                max(stage.start_seconds + seconds, next_start_seconds) for seconds in inputs.fluid_after_seconds
            ],
            add_on_hosts_apart_seconds=max(stage.start_seconds + inputs.add_on_hosts_apart_seconds, next_start_seconds),
        )
