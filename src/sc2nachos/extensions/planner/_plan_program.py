"""The mixed-integer linear program of one plan: from the game's state, the economy and the reward, to the plan."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._base_resources import BaseResources
from sc2nachos.extensions.planner._build_plan import (
    BuildPlan,
    PlanCancellation,
    PlanInterval,
    PlanItem,
    PlanMoment,
    SolveReport,
    StageReport,
)
from sc2nachos.extensions.planner._mule_income import MuleIncome
from sc2nachos.extensions.planner._plan_constraints import PlanConstraints
from sc2nachos.extensions.planner._plan_reward import PlanReward
from sc2nachos.extensions.planner._plan_variables import PlanVariables
from sc2nachos.gamedata import Resources

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._kept_decisions import KeptDecisions
    from sc2nachos.extensions.planner._milp import FloatArray, LinearProgram, Solver
    from sc2nachos.extensions.planner._plan_inputs import PlanInputs


@final
@dataclass(frozen=True, slots=True, eq=False, kw_only=True)
class PlanSolution:
    """The plan a solver found for a program, and the values it is read from."""

    plan: BuildPlan
    """The plan read from `values`."""
    values: FloatArray
    """The value of each of the program's variables."""


@final
class PlanProgram:
    """The mixed-integer linear program of one plan from `inputs`, over the intervals between their `edge_seconds`. It
    is put together of five parts: the variables, which `PlanVariables` adds, what the MULEs mine, which `MuleIncome`
    counts from them, the mineral fields and geysers at the bases, which `BaseResources` counts from them, the
    constraints on them, which `PlanConstraints` adds, and the reward, which `PlanReward` builds for `solve` to make the
    most of.

    What the program takes of the game is in `Planner`'s docstring. What that leaves out is beside its code: what
    workers bring in and when in `EconomyModel`, the MULEs and the scans kept in `MuleIncome`, and what a state that is
    over its supply cap may start in `PlanConstraints`.

    Raises `ValueError` for a negative walk from the economy's `builder_walk_time`, and for a unit in production in the
    state of a type that is no item of the model's.
    """

    __slots__ = ("_mule_income", "_objective", "_variables")

    def __init__(self, inputs: PlanInputs) -> None:
        self._variables = PlanVariables(inputs)
        self._mule_income = MuleIncome(self._variables)
        base_resources = BaseResources(self._variables)
        PlanConstraints(self._variables, self._mule_income, base_resources).add_to_program()
        self._objective = PlanReward(self._variables, base_resources).build_expression()
        for unit_under_way in self._variables.units_under_way:
            if penalty := inputs.cancel_penalties.get(unit_under_way.unit_type, 0.0):
                unit_under_way.add_amount_to(self._objective, if_kept=0.0, if_cancelled=-penalty)

    @property
    def linear_program(self) -> LinearProgram:
        """The program, to count its variables and rows."""
        return self._variables.program

    def solve(
        self,
        *,
        solver: Solver,
        time_limit: float | None,
        node_limit: int | None,
        relative_gap: float,
        display: bool = False,
        gurobi_threads: int = 1,
        gurobi_presolve_with_highs: bool = True,
    ) -> PlanSolution | None:
        """The best plan `solver` finds within `time_limit` seconds and `node_limit` nodes, proven within
        `relative_gap` of the best where it gets that far, or `None` if it finds none. With `display` the solver prints
        its log; Gurobi solves on `gurobi_threads` threads, and with `gurobi_presolve_with_highs` what HiGHS's presolve
        leaves of the program."""
        solver_result = self._variables.program.maximize(
            self._objective,
            solver=solver,
            time_limit=time_limit,
            node_limit=node_limit,
            relative_gap=relative_gap,
            display=display,
            gurobi_threads=gurobi_threads,
            gurobi_presolve_with_highs=gurobi_presolve_with_highs,
        )
        if solver_result.values is None:
            return None

        cancellations = self._planned_cancellations(solver_result.values)
        cancel_penalties = self._variables.inputs.cancel_penalties
        penalties_paid = sum(cancel_penalties.get(cancellation.product, 0.0) for cancellation in cancellations)
        stage_report = StageReport(
            gap=solver_result.gap,
            is_optimal=solver_result.is_optimal,
            seconds=solver_result.seconds,
            solver=solver_result.solver,
            program_size=self._variables.program.size,
            presolved_program_size=solver_result.presolved_size,
        )
        plan = BuildPlan(
            time=self._variables.inputs.state.time,
            items=self._planned_items(solver_result.values),
            intervals=self._planned_intervals(solver_result.values),
            reward=solver_result.objective + penalties_paid,
            solve_report=SolveReport(stages=(stage_report,), stage_count=1),
            cancellations=cancellations,
        )
        return PlanSolution(plan=plan, values=solver_result.values)

    def to_kept_decisions(
        self, solution: PlanSolution, *, interval_count: int, keep_worker_split: bool
    ) -> KeptDecisions:
        """What the next stage of a plan keeps of `solution`, which this program's `solve` found, in its first
        `interval_count` intervals, with `keep_worker_split` the division of its workers too: the best one for those
        starts in whole numbers, so that the next stage can hold both."""
        values = solution.values
        if keep_worker_split:
            rounded = self._variables.program.maximize_with_rounded_integers(self._objective, values)
            if rounded.values is not None:
                values = rounded.values
        return self._variables.to_kept_decisions(
            values, interval_count=interval_count, keep_worker_split=keep_worker_split
        )

    def _planned_cancellations(self, values: FloatArray) -> tuple[PlanCancellation, ...]:
        """Each structure going up that the plan cancels, in the state's order."""
        variables = self._variables
        cancellations: list[PlanCancellation] = []
        for unit_under_way in variables.units_under_way:
            build = unit_under_way.worker_build
            cancelled_variable = unit_under_way.cancelled_variable
            if cancelled_variable is None or build is None or build.unit_id is None:
                continue

            if values[cancelled_variable.start] > 0.5:
                cancellations.append(
                    PlanCancellation(
                        product=unit_under_way.unit_type,
                        kind=unit_under_way.item.kind,
                        time_left=build.time_left,
                        refund=unit_under_way.item.cancel_refund,
                        unit_id=build.unit_id,
                    )
                )
        return tuple(cancellations)

    def _planned_items(self, values: FloatArray) -> tuple[PlanItem, ...]:
        """Each item started, in order of start, those of one interval in the order of the items: of fractional starts,
        one each time their sum reaches a whole number, rounded, and fluid where its interval's starts are. Of the whole
        starts of an interval the plan tells a host with an add-on from one with none in, those at a host with none
        come first, and each says which it is at."""
        variables = self._variables
        planned: list[tuple[int, int, PlanItem]] = []
        for index, item in enumerate(variables.inputs.items):
            starts = variables.item_starts[index]
            started_so_far = values[starts.so_far.to_slice()].copy()
            without_add_on = variables.starts_without_add_on.get(index)
            if without_add_on is not None:
                started_without_add_on = np.zeros(variables.interval_count)
                started_without_add_on[: without_add_on.size] = values[without_add_on.to_slice()]
                started_so_far += np.cumsum(started_without_add_on)
            whole = np.floor(started_so_far + 0.5)
            for interval, count in enumerate(np.diff(whole, prepend=0.0)):
                start = variables.time_after(float(variables.edge_seconds[interval]))
                is_fluid = not starts.is_whole[interval]
                count_without_add_on = None
                if without_add_on is not None and interval < without_add_on.size and not is_fluid:
                    count_without_add_on = min(int(count), round(values[without_add_on.start + interval]))
                for position in range(int(count)):
                    entry = PlanItem(
                        product=item.product,
                        kind=item.kind,
                        start=start,
                        duration=item.cost.time,
                        is_fluid=is_fluid,
                        producer_has_add_on=None if count_without_add_on is None else position >= count_without_add_on,
                    )
                    planned.append((interval, index, entry))
        return tuple(entry for _, _, entry in sorted(planned, key=lambda entry: (entry[0], entry[1])))

    def _planned_intervals(self, values: FloatArray) -> tuple[PlanInterval, ...]:
        """Each interval of the grid with the workers the plan has in it, from the moment at one edge to the moment at
        the next, which two intervals share."""
        variables = self._variables
        moments = self._planned_moments(values)
        miners = variables.working_in(variables.workers.mining).values_at(values)
        collectors = variables.working_in(variables.workers.collecting).values_at(values)
        return tuple(
            PlanInterval(
                start=moments[interval],
                end=moments[interval + 1],
                miners=float(miners[interval]),
                collectors=float(collectors[interval]),
            )
            for interval in range(variables.interval_count)
        )

    def _planned_moments(self, values: FloatArray) -> list[PlanMoment]:
        """What the plan expects at each edge of the grid: the state's at the first, and at each other what the
        interval before it comes to at its end."""
        variables = self._variables
        state = variables.inputs.state
        minerals = values[variables.stocks.minerals.to_slice()]
        vespene = values[variables.stocks.vespene.to_slice()]
        # What is collected by each edge: nothing more at the first, then each interval's income over its length.
        incomes = (
            variables.mineral_income_per_second(self._mule_income.per_second),
            variables.vespene_income_per_second(),
        )
        minerals_collected, vespene_collected = (
            np.concatenate([[0.0], np.cumsum(income.values_at(values) * variables.interval_seconds)])
            for income in incomes
        )
        types_in_production = {unit_under_way.unit_type for unit_under_way in variables.units_under_way}
        unit_types = sorted(variables.item_index_by_unit_type.keys() | state.units.keys() | types_in_production)
        upgrades = sorted(state.upgrades | state.upgrade_completions.keys() | variables.item_index_by_upgrade.keys())
        # A row to each edge: the first interval's start, then every interval's end.
        unit_counts_at_edges = {
            unit_type: np.concatenate(
                [
                    variables.count_alive(unit_type, at_end=False).values_at(values)[:1],
                    variables.count_alive(unit_type, at_end=True).values_at(values),
                ]
            )
            for unit_type in unit_types
        }
        upgrades_done_at_edges = {
            upgrade: np.concatenate(
                [
                    variables.upgrade_done(upgrade, at_end=False).values_at(values)[:1],
                    variables.upgrade_done(upgrade, at_end=True).values_at(values),
                ]
            )
            for upgrade in upgrades
        }
        return [
            PlanMoment(
                time=variables.time_after(seconds),
                resources=Resources(float(minerals[edge]), float(vespene[edge])),
                collected_resources=state.collected_resources
                + Resources(float(minerals_collected[edge]), float(vespene_collected[edge])),
                units={unit_type: float(counts[edge]) for unit_type, counts in unit_counts_at_edges.items()},
                upgrades={upgrade: float(done[edge]) for upgrade, done in upgrades_done_at_edges.items()},
            )
            for edge, seconds in enumerate(variables.edge_seconds.tolist())
        ]
