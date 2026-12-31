"""The mineral fields and the geysers at the bot's bases in one plan."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._milp import FloatArray, RowExpression, VariableBlock
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE
from sc2nachos.ids import UnitTypeId

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_inputs import PlannedExpansion
    from sc2nachos.extensions.planner._plan_variables import PlanVariables


@final
class BaseResources:
    """The mineral fields and the geysers at the bot's bases in one plan, that of the program of `variables`: the
    state's, a field until it runs out, and those that the townhalls done since the plan's start bring.

    They are counted twice over: for the workers, who have in an interval what is there at its start, and for the
    reward, which counts at each interval's end, as it counts units. Where the planned expansions bring different
    counts, each of the two adds variables and constraints to the program, the reward's only if it counts either.
    """

    __slots__ = ("_counts_at_ends", "_variables")

    def __init__(self, variables: PlanVariables) -> None:
        self._variables = variables
        self._counts_at_ends: dict[UnitTypeId, RowExpression] = {}

    def fields_and_new_geysers_for_workers(self) -> tuple[RowExpression, RowExpression]:
        """The mineral fields workers have in each interval, one of the state's that runs out within it for the fraction
        of it before, and the geysers that new bases bring by its start."""
        fields, geysers = self._fields_and_geysers_of_new_bases(at_end=False)
        edge_seconds = self._variables.edge_seconds
        seconds_there = self._seconds_until_each_field_runs_out()[None, :] - edge_seconds[:-1][:, None]
        fractions_there = np.clip(seconds_there / self._variables.interval_seconds[:, None], 0.0, 1.0)
        fields.constant += fractions_there.sum(axis=1)
        return fields, geysers

    def count_at_ends(self, resource_type: UnitTypeId) -> RowExpression:
        """How many of `resource_type`, one of `BASE_RESOURCE_TYPES`, there are at each interval's end: the mineral
        fields that have not run out, or the geysers, with a refinery or without. A refinery the plan starts or cancels
        changes nothing in it."""
        if not self._counts_at_ends:
            fields, geysers = self._fields_and_geysers_of_new_bases(at_end=True)
            edge_seconds = self._variables.edge_seconds
            is_left = self._seconds_until_each_field_runs_out()[None, :] > edge_seconds[1:][:, None] + SECONDS_TOLERANCE
            fields.constant += is_left.sum(axis=1)
            geysers.constant += self._variables.inputs.state.geysers
            self._counts_at_ends = {UnitTypeId.MINERAL_FIELD: fields, UnitTypeId.VESPENE_GEYSER: geysers}
        return self._counts_at_ends[resource_type]

    def _seconds_until_each_field_runs_out(self) -> FloatArray:
        """The seconds from the plan's start until each of the state's mineral fields runs out: once what the state says
        it has left is mined at the economy's `minerals_per_full_field_second` from the plan's start, and never if the
        state does not say."""
        inputs = self._variables.inputs
        mined_per_second = inputs.economy.minerals_per_full_field_second
        if inputs.state.mineral_field_contents is None or mined_per_second <= 0:
            return np.full(inputs.state.mineral_fields, math.inf)

        return np.asarray(inputs.state.mineral_field_contents, dtype=float) / mined_per_second

    def _fields_and_geysers_of_new_bases(self, *, at_end: bool) -> tuple[RowExpression, RowExpression]:
        """The mineral fields and the geysers that the townhalls done since the plan's start bring by each interval's
        start, or its end. One in production that the plan keeps brings what the state says of it, from when it is
        done. Of those the plan starts, the first done brings the first planned expansion's, and so on. A townhall's
        fields count only from the economy's `new_base_walk_time` after it is done: of expansions that bring different
        fields, the fewest any brings.

        Expansions that all bring the same take no variable."""
        variables = self._variables
        intervals = variables.interval_count
        walk = variables.inputs.economy.new_base_walk_time.seconds
        fields = RowExpression(intervals)
        geysers = RowExpression(intervals)
        for unit_under_way in variables.units_under_way:
            build = unit_under_way.worker_build
            if build is None:
                continue

            done_after = unit_under_way.done_after_seconds
            fields_added = build.mineral_fields_added * variables.done_by(done_after + walk, at_end=at_end)
            unit_under_way.add_amount_to(fields, if_kept=fields_added)
            geysers_added = build.geysers_added * variables.done_by(done_after, at_end=at_end)
            unit_under_way.add_amount_to(geysers, if_kept=geysers_added)
        command_center = variables.item_index_by_unit_type.get(UnitTypeId.COMMAND_CENTER)
        if command_center is None:
            return fields, geysers

        done = variables.starts_done(command_center, at_end=at_end)
        expansions = variables.inputs.planned_expansions
        if expansions and walk > 0:
            walked_to = variables.starts_done(command_center, at_end=at_end, later_by=walk)
            still_walking = RowExpression(intervals)
            still_walking.add_expression(done)
            still_walking.add_expression(walked_to, -1.0)
            fields.add_expression(still_walking, -min(expansion.mineral_fields for expansion in expansions))
        if len(set(expansions)) <= 1:
            if expansions:
                fields.add_expression(done, expansions[0].mineral_fields)
                geysers.add_expression(done, expansions[0].geysers)
            return fields, geysers

        self._take_planned_expansions_in_order(fields, geysers, done)
        return fields, geysers

    def _take_planned_expansions_in_order(
        self, fields: RowExpression, geysers: RowExpression, done: RowExpression
    ) -> None:
        """Add to `fields` and `geysers` what planned expansions that bring different counts bring in each
        interval. Each has a variable an interval, how much of it is taken: all of them together as many as `done`, the
        plan's townhalls done, and each expansion no more than the one before it."""
        variables = self._variables
        intervals = variables.interval_count
        expansions = variables.inputs.planned_expansions
        each_interval = np.eye(intervals)
        taken_in_all = RowExpression(intervals)
        taken = [variables.program.add_variables(intervals, upper=1.0) for _ in expansions]
        for expansion, taken_of_it in zip(expansions, taken, strict=True):
            fields.add_coefficients(taken_of_it, each_interval * expansion.mineral_fields)
            geysers.add_coefficients(taken_of_it, each_interval * expansion.geysers)
            taken_in_all.add_coefficients(taken_of_it, each_interval)
        taken_in_all.add_expression(done, -1.0)
        variables.program.add_constraints(taken_in_all, lower=0.0, upper=0.0)
        for position in range(1, len(expansions)):
            self._constrain_expansion_order(
                expansions[position],
                taken[position],
                expansion_before=expansions[position - 1],
                taken_before=taken[position - 1],
            )

    def _constrain_expansion_order(
        self,
        expansion: PlannedExpansion,
        taken: VariableBlock,
        *,
        expansion_before: PlannedExpansion,
        taken_before: VariableBlock,
    ) -> None:
        """Hold `expansion`, of which `taken` is taken in each interval, no more taken than `expansion_before`, of which
        `taken_before` is. Where it brings more fields or geysers than the one before, the solver would rather take a
        share of each than the earlier whole: a whole variable an interval then holds that none of it is taken before
        all of the one before."""
        variables = self._variables
        intervals = variables.interval_count
        each_interval = np.eye(intervals)
        if (
            expansion.mineral_fields <= expansion_before.mineral_fields
            and expansion.geysers <= expansion_before.geysers
        ):
            more_of_it = RowExpression(intervals)
            more_of_it.add_coefficients(taken, each_interval)
            more_of_it.add_coefficients(taken_before, -each_interval)
            variables.program.add_constraints(more_of_it, upper=0.0)
            return

        is_before_whole = variables.program.add_variables(intervals, upper=1.0, integral=True)
        any_of_it = RowExpression(intervals)
        any_of_it.add_coefficients(taken, each_interval)
        any_of_it.add_coefficients(is_before_whole, -each_interval)
        variables.program.add_constraints(any_of_it, upper=0.0)
        not_whole = RowExpression(intervals)
        not_whole.add_coefficients(is_before_whole, each_interval)
        not_whole.add_coefficients(taken_before, -each_interval)
        variables.program.add_constraints(not_whole, upper=0.0)
