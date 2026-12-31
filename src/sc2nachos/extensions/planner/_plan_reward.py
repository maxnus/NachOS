"""The reward of one plan's program: what its variables are worth, for the solver to make the most of."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._milp import FloatArray, RowExpression
from sc2nachos.ids import UnitTypeId
from sc2nachos.state import Supply

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_variables import PlanVariables
    from sc2nachos.extensions.planner._reward import RewardTerm


@final
class PlanReward:
    """The reward of one plan's program, that of `variables`: what they are worth, which the solver makes the most
    of. `base_resources` are how many of each of `BASE_RESOURCE_TYPES` the bot's bases have in each interval, for the
    terms that count them."""

    __slots__ = ("_base_resources", "_variables")

    def __init__(self, variables: PlanVariables, *, base_resources: Mapping[UnitTypeId, RowExpression]) -> None:
        self._variables = variables
        self._base_resources = base_resources

    def build_expression(self) -> RowExpression:
        """The reward of the plan, one row for the solver to make the most of: each interval's worth, discounted, and
        the stock left at the horizon. A term of several groups, several segments or requirements adds its own variables
        and constraints to the program."""
        variables = self._variables
        reward = variables.inputs.reward
        intervals = variables.interval_count
        worth = RowExpression(intervals)
        for term in reward.terms:
            worth.add_expression(self._worth_per_second_of_term(term))
        for upgrade, weight in reward.upgrade_weights.items():
            worth.add_expression(variables.upgrade_done(upgrade, at_end=True), weight)
        objective = worth.weighted_sum(self._build_interval_weights())
        if reward.resource_weight:
            at_the_horizon = np.eye(1, intervals + 1, k=intervals) * reward.resource_weight
            objective.add_coefficients(variables.stocks.minerals, at_the_horizon)
            objective.add_coefficients(variables.stocks.vespene, at_the_horizon)
        return objective

    def _build_interval_weights(self) -> FloatArray:
        """What each interval's worth a second is multiplied by in the reward: the interval's seconds, discounted from
        the plan's start by the reward's half-life, the last interval's with what the state at the horizon counts for
        after it, and each times the reward's time factor at the interval's end."""
        variables = self._variables
        reward = variables.inputs.reward
        edge_seconds = variables.edge_seconds
        horizon = float(edge_seconds[-1])
        tail = reward.terminal_time.seconds
        if reward.half_life is None:
            discounts = variables.interval_seconds.copy()
            discounts[-1] += tail
        else:
            decay = math.log(2) / reward.half_life.seconds
            discounts = (np.exp(-decay * edge_seconds[:-1]) - np.exp(-decay * edge_seconds[1:])) / decay
            discounts[-1] += (math.exp(-decay * horizon) - math.exp(-decay * (horizon + tail))) / decay
        if reward.time_factor is None:
            return discounts

        return discounts * np.array([reward.time_factor_at(time) for time in variables.interval_end_times])

    def _worth_per_second_of_term(self, term: RewardTerm) -> RowExpression:
        """What `term` is worth a second at each interval's end: its curve of its count, times its time factor then,
        each segment ending at its count times the term's count factor then.

        A term of one group and one segment that ends at no count, with no requirements, is its count times the weight.
        Any other gets a variable for each interval its time factor is above 0 in, held under each segment's line for
        each group's count. The reward raises the variable to the lowest of those lines, which is the curve of the
        smallest count, since no segment of a term of several groups falls."""
        variables = self._variables
        intervals = variables.interval_count
        interval_end_times = variables.interval_end_times
        time_factors = np.array([term.time_factor_at(time) for time in interval_end_times])
        is_counted = time_factors > 0
        worth = RowExpression(intervals)
        if not is_counted.any():
            return worth

        count_factors = np.array(
            [
                term.count_factor_at(time) if is_counted_at_time else 1.0
                for time, is_counted_at_time in zip(interval_end_times, is_counted, strict=True)
            ]
        )
        counts = [self._count_alive_of_group(group) for group in term.groups]
        requirements_met = self._build_requirement_met_expressions(term)
        segments = term.weights.segments_over_every_count()
        if len(counts) == 1 and len(segments) == 1 and not requirements_met:
            worth.add_expression(counts[0], time_factors * segments[0].weight)
            return worth

        worth_variables = variables.program.add_variables(int(is_counted.sum()), lower=-math.inf)
        worth.add_coefficients(worth_variables, np.eye(intervals)[:, is_counted])
        worth_before = np.zeros(intervals)
        count_before = np.zeros(intervals)
        for segment in segments:
            for count in counts:
                under_line = RowExpression(intervals)
                under_line.add_expression(worth)
                under_line.add_expression(count, -segment.weight * time_factors)
                at_most = (worth_before - segment.weight * count_before) * time_factors
                variables.program.add_constraints(under_line.selected_rows(is_counted), upper=at_most[is_counted])
            if math.isfinite(segment.end_count):
                ends_at = segment.end_count * count_factors
                worth_before = worth_before + segment.weight * (ends_at - count_before)
                count_before = ends_at
        if requirements_met:
            self._hold_worth_at_none_while_unmet(
                worth, term, requirements_met, time_factors=time_factors, count_factors=count_factors
            )
        return worth

    def _hold_worth_at_none_while_unmet(
        self,
        worth: RowExpression,
        term: RewardTerm,
        requirements_met: Sequence[RowExpression],
        *,
        time_factors: FloatArray,
        count_factors: FloatArray,
    ) -> None:
        """Hold `worth`, what `term` is worth a second at each interval's end, at nothing while one of
        `requirements_met` is 0 there: at no more than the most the term can be worth then, times each requirement, in
        the intervals its time factor is above 0 in. `time_factors` and `count_factors` are the term's at each
        interval's end."""
        most_counted = self._highest_count_of_term(term)
        most_worth = time_factors * np.array(
            [
                term.weights.worth_per_second_of_count(most_counted, count_factor=count_factor)
                for count_factor in count_factors.tolist()
            ]
        )
        for is_met in requirements_met:
            while_unmet = RowExpression(worth.row_count)
            while_unmet.add_expression(worth)
            while_unmet.add_expression(is_met, -most_worth)
            self._variables.program.add_constraints(while_unmet.selected_rows(time_factors > 0), upper=0.0)

    def _build_requirement_met_expressions(self, term: RewardTerm) -> list[RowExpression]:
        """Whether each requirement of `term` is met at each interval's end, 0 or 1, an expression a requirement: each
        upgrade it requires done, and a unit of each type it requires alive, two types that count as one being one
        requirement."""
        variables = self._variables
        model = variables.inputs.model
        required_unit_types = {model.unit_type_counted_as(unit_type) for unit_type in term.required_unit_types}
        upgrades_done = [variables.upgrade_done(upgrade, at_end=True) for upgrade in sorted(term.required_upgrades)]
        return upgrades_done + [self._add_unit_alive_variables(unit_type) for unit_type in sorted(required_unit_types)]

    def _add_unit_alive_variables(self, unit_type: UnitTypeId) -> RowExpression:
        """Whether a unit of `unit_type` is alive at each interval's end, 0 or 1: a whole variable an interval, held at
        no more than the units of the type alive then, which the reward raises to 1 where there is one."""
        variables = self._variables
        intervals = variables.interval_count
        is_alive = variables.program.add_variables(intervals, upper=1.0, integral=True)
        whether_alive = RowExpression(intervals)
        whether_alive.add_coefficients(is_alive, np.eye(intervals))
        more_than_alive = RowExpression(intervals)
        more_than_alive.add_expression(whether_alive)
        more_than_alive.add_expression(variables.count_alive(unit_type, at_end=True), -1.0)
        variables.program.add_constraints(more_than_alive, upper=0.0)
        return whether_alive

    def _count_alive_of_group(self, group: Mapping[UnitTypeId, float]) -> RowExpression:
        """How many units `group` counts alive at each interval's end, each for what the group says, and mineral fields
        and geysers as the bases have them in each interval."""
        variables = self._variables
        model = variables.inputs.model
        count = RowExpression(variables.interval_count)
        for unit_type, counts_for in group.items():
            if (base_resource_count := self._base_resources.get(unit_type)) is not None:
                count.add_expression(base_resource_count, counts_for)
                continue

            count.add_expression(variables.count_alive(model.unit_type_counted_as(unit_type), at_end=True), counts_for)
        return count

    def _highest_count_of_term(self, term: RewardTerm) -> float:
        """The highest count `term` can come to, the smallest of its groups': of each type a group counts for more than
        nothing, as many as the supply limit, or as the state has if those are more, and every mineral field and
        geyser."""
        return min(
            sum(
                counts_for * self._highest_count_of_unit_type(unit_type)
                for unit_type, counts_for in group.items()
                if counts_for > 0
            )
            for group in term.groups
        )

    def _highest_count_of_unit_type(self, unit_type: UnitTypeId) -> float:
        """The most units of `unit_type` the plan can have: the supply limit, or what the state has if that is more. Of
        mineral fields and of geysers, the state's and all that the bases under way and the planned expansions bring."""
        inputs = self._variables.inputs
        state = inputs.state
        if unit_type is UnitTypeId.MINERAL_FIELD:
            return (
                state.mineral_fields
                + sum(build.mineral_fields_added for build in state.worker_builds)
                + sum(expansion.mineral_fields for expansion in inputs.planned_expansions)
            )

        if unit_type is UnitTypeId.VESPENE_GEYSER:
            return (
                self._variables.geysers_of_the_state()
                + sum(build.geysers_added for build in state.worker_builds)
                + sum(expansion.geysers for expansion in inputs.planned_expansions)
            )

        return max(Supply.LIMIT, state.units.get(inputs.model.unit_type_counted_as(unit_type), 0))
