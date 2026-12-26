"""The mixed-integer linear program of one plan: from the game's state, the economy and the reward, to the plan."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._build_plan import BuildPlan, PlanInterval, PlanItem, PlanMoment, SolveReport
from sc2nachos.extensions.planner._plan_constraints import add_plan_constraints
from sc2nachos.extensions.planner._plan_reward import build_reward_expression
from sc2nachos.extensions.planner._plan_variables import PlanVariables
from sc2nachos.extensions.planner._time_grid import on_a_whole_step
from sc2nachos.gamedata import Resources
from sc2nachos.gametime import GameTime

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._milp import FloatArray, LinearProgram, Solver
    from sc2nachos.extensions.planner._plan_inputs import PlanInputs


@final
class PlanProgram:
    """The mixed-integer linear program of one plan from `inputs`, over the intervals between their `edges`. It is put
    together of three parts: the variables, which `PlanVariables` adds, the constraints on them, which
    `add_plan_constraints` adds, and the reward, which `build_reward_expression` builds for `solve` to make the most of.

    Each item's starts so far by each interval's end are a variable, and an interval's starts those so far less those of
    the interval before; both are whole where the interval starts before the item's time in `fluid_after_seconds`, and
    throughout for an upgrade a term of the reward requires. A start pays from the stock at its interval's start plus
    `spendable_income_fraction` of the interval's income, which rounds it to the nearer edge of the grid at a half,
    keeps its producer busy for its build time over the intervals it spans, its SCV from the walk there through the
    build to the walk back, takes its supply at once, and counts as done from the first edge at or after its end. A
    whole start, or a build under way, that runs into an interval by less than `max_ignored_overrun` of it leaves the
    interval free. From a state with more supply taken than its cap, nothing that takes supply starts until the cap is
    at least what is taken with it. Nothing starts before `unlock_fraction` of a structure granting each tech it needs,
    and of each upgrade, is done. Workers mine, collect or build, pooled over every field and refinery, in the tiers of
    the economy's rates, and each orbital command calls a MULE when it has the energy, but for the scans the economy
    keeps. A worker more mining or collecting in a tier than the interval before, or than the state has, brings in
    nothing for the economy's `initial_harvest_delay` from the interval's start, a builder back from its structure too,
    its walk back that much shorter. A command center in production brings what the state says of it, as one the plan
    starts brings its planned expansion's.

    Raises `ValueError` for a negative walk from the economy's `builder_walk_time`, and for a unit in production in the
    state of a type that is no item of the model's.
    """

    __slots__ = ("_objective", "_variables")

    def __init__(self, inputs: PlanInputs) -> None:
        self._variables = PlanVariables(inputs)
        add_plan_constraints(self._variables)
        self._objective = build_reward_expression(self._variables)

    @property
    def linear_program(self) -> LinearProgram:
        """The program, to count its variables and rows."""
        return self._variables.program

    def solve(
        self, *, solver: Solver, time_limit: float | None, node_limit: int | None, relative_gap: float
    ) -> BuildPlan | None:
        """The best plan `solver` finds within `time_limit` seconds and `node_limit` nodes, proven within
        `relative_gap` of the best where it gets that far, or `None` if it finds none."""
        solution = self._variables.program.maximize(
            self._objective, solver=solver, time_limit=time_limit, node_limit=node_limit, relative_gap=relative_gap
        )
        if solution.values is None:
            return None

        return BuildPlan(
            time=self._variables.inputs.state.time,
            items=self._planned_items(solution.values),
            intervals=self._planned_intervals(solution.values),
            reward=solution.objective,
            solve_report=SolveReport(
                gap=solution.gap, is_optimal=solution.is_optimal, seconds=solution.seconds, solver=solution.solver
            ),
        )

    def _planned_items(self, values: FloatArray) -> tuple[PlanItem, ...]:
        """Each item started, in order of start, those of one interval in the order of the items: of fractional starts,
        one each time their sum reaches a whole number, rounded, and fluid where its interval's starts are."""
        variables = self._variables
        planned: list[tuple[int, int, PlanItem]] = []
        for index, item in enumerate(variables.inputs.items):
            made = item.product
            if made is None:
                continue
            starts = variables.item_starts[index]
            duration = on_a_whole_step(GameTime(seconds=item.build_seconds))
            whole = np.floor(values[starts.so_far.to_slice()] + 0.5)
            for interval, count in enumerate(np.diff(whole, prepend=0.0)):
                start = variables.time_after(float(variables.edges[interval]))
                is_fluid = not starts.is_whole[interval]
                entry = PlanItem(product=made, start=start, duration=duration, is_fluid=is_fluid)
                planned += [(interval, index, entry)] * int(count)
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
        minerals_collected, vespene_collected = (
            np.concatenate([[0.0], np.cumsum(income.values_at(values) * variables.widths)])
            for income in variables.incomes_a_second()
        )
        in_production = {completion_type for completion_type, _ in variables.unit_completions}
        unit_types = sorted(variables.index_of_unit_type.keys() | state.units.keys() | in_production)
        upgrades = sorted(state.upgrades | state.upgrade_completions.keys() | variables.index_of_upgrade.keys())
        # A row to each edge: the first interval's start, then every interval's end.
        at_edges = {
            unit_type: np.concatenate(
                [
                    variables.count_alive(unit_type, at_end=False).values_at(values)[:1],
                    variables.count_alive(unit_type, at_end=True).values_at(values),
                ]
            )
            for unit_type in unit_types
        }
        done_at_edges = {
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
                units={unit_type: float(counts[edge]) for unit_type, counts in at_edges.items()},
                upgrades={upgrade: float(done[edge]) for upgrade, done in done_at_edges.items()},
            )
            for edge, seconds in enumerate(variables.edges.tolist())
        ]
