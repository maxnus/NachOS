"""A plan solved in stages, each on a grid that starts over where the stage before it ends."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from loguru import logger

from sc2nachos.extensions.planner._build_plan import SolveReport
from sc2nachos.extensions.planner._milp import Solver
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE
from sc2nachos.gametime import GameTime

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._build_plan import BuildPlan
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


@final
class StagedSolve:
    """The solve of one plan from `inputs` in at most `stage_count` stages of `stage_duration` each, on `grid`, with
    `inputs`' times that count from a stage's start taken for the first. Every stage solves the whole plan, from the
    state to the horizon, and holds what the stages before decided up to its start; with `keep_worker_split` the
    division of the workers too."""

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
        self._stages = _lay_out_stages(
            inputs.edge_seconds, grid=grid, stage_count=stage_count, duration_seconds=stage_duration.seconds
        )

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
        the stage before, said not to be the best. The stages share `time_limit`: each may take an equal part of what
        those before it left. `node_limit` and `relative_gap` hold for each."""
        plan: BuildPlan | None = None
        reports: list[SolveReport] = []
        kept = None
        for index in range(len(self._stages)):
            seconds_left = None if time_limit is None else time_limit - sum(report.seconds for report in reports)
            if seconds_left is not None and seconds_left <= 0:
                break

            program = PlanProgram(dataclasses.replace(self._inputs_of_stage(index), kept_decisions=kept))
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
            reports.append(plan.solve_report)
            if index + 1 < len(self._stages):
                kept = program.to_kept_decisions(
                    solution,
                    interval_count=self._stages[index + 1].kept_interval_count,
                    keep_worker_split=self._keep_worker_split,
                )
        if plan is None or len(self._stages) == 1:
            return plan

        if len(reports) < len(self._stages):
            logger.warning(
                "A plan was solved in {} of its {} stages, within its limits", len(reports), len(self._stages)
            )
        return dataclasses.replace(plan, solve_report=self._combine_reports(reports))

    def _inputs_of_stage(self, index: int) -> PlanInputs:
        """The inputs of the stage at `index`: on its grid, whole and with hosts apart for as long from its start as
        `inputs` say of the first, and at least until the next stage starts, so that a stage decides nothing in
        fractions and nothing about a host it does not tell apart."""
        inputs = self._inputs
        stage = self._stages[index]
        next_start_seconds = self._stages[index + 1].start_seconds if index + 1 < len(self._stages) else 0.0
        return dataclasses.replace(
            inputs,
            edge_seconds=stage.edge_seconds,
            fluid_after_seconds=[
                max(stage.start_seconds + seconds, next_start_seconds) for seconds in inputs.fluid_after_seconds
            ],
            add_on_hosts_apart_seconds=max(stage.start_seconds + inputs.add_on_hosts_apart_seconds, next_start_seconds),
        )

    def _combine_reports(self, reports: Sequence[SolveReport]) -> SolveReport:
        """One report of the stages solved, as `SolveReport` says of a plan solved in stages."""
        found_by_highs = any(report.solver is Solver.HIGHS for report in reports)
        presolved_sizes = [
            report.presolved_program_size for report in reports if report.presolved_program_size is not None
        ]
        return SolveReport(
            gap=max(report.gap for report in reports),
            is_optimal=len(reports) == len(self._stages) and all(report.is_optimal for report in reports),
            seconds=sum(report.seconds for report in reports),
            solver=Solver.HIGHS if found_by_highs else Solver.GUROBI,
            program_size=max((report.program_size for report in reports), key=lambda size: size.constraint_count),
            presolved_program_size=max(presolved_sizes, key=lambda size: size.constraint_count)
            if len(presolved_sizes) == len(reports)
            else None,
        )


def _lay_out_stages(
    edge_seconds: Sequence[float], *, grid: TimeGrid, stage_count: int, duration_seconds: float
) -> tuple[PlanStage, ...]:
    """At most `stage_count` stages of a plan whose first is on `edge_seconds`, `grid`'s edges to the horizon. Each
    after it starts at the first edge at least `duration_seconds` after the start of the one before, and has `grid`
    start over there. None starts at the horizon."""
    horizon_seconds = edge_seconds[-1]
    stages = [PlanStage(edge_seconds=tuple(edge_seconds), kept_interval_count=0)]
    while len(stages) < stage_count:
        edges = stages[-1].edge_seconds
        earliest_start = stages[-1].start_seconds + duration_seconds - SECONDS_TOLERANCE
        kept_interval_count = next(
            (index for index, edge in enumerate(edges) if edge >= earliest_start), len(edges) - 1
        )
        start = edges[kept_interval_count]
        if start >= horizon_seconds:
            break

        edges_from_start = grid.edge_seconds(GameTime(seconds=horizon_seconds - start))
        stages.append(
            PlanStage(
                edge_seconds=(
                    *edges[:kept_interval_count],
                    *(start + edge for edge in edges_from_start[:-1]),
                    horizon_seconds,
                ),
                kept_interval_count=kept_interval_count,
            )
        )
    return tuple(stages)
