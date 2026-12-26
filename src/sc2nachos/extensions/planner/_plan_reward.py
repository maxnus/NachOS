"""The reward of one plan's program: what its variables are worth, for the solver to make the most of."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._milp import FloatArray, RowExpression
from sc2nachos.extensions.planner._terran_model import SUPPLY_LIMIT

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_variables import PlanVariables
    from sc2nachos.extensions.planner._reward import RewardTerm
    from sc2nachos.ids import UnitTypeId


@final
class PlanReward:
    """The reward of one plan's program, that of `variables`: what they are worth, which the solver makes the most
    of."""

    __slots__ = ("_variables",)

    def __init__(self, variables: PlanVariables) -> None:
        self._variables = variables

    def build_expression(self) -> RowExpression:
        """The reward of the plan, one row for the solver to make the most of: each interval's worth, discounted, and
        the stock left at the horizon. A term of several groups, several pieces or requirements adds its own variables
        and constraints to the program."""
        variables = self._variables
        reward = variables.inputs.reward
        intervals = variables.interval_count
        worth = RowExpression(intervals)
        for term in reward.terms:
            worth.add_expression(self._worth_a_second_of_term(term))
        for upgrade, weight in reward.upgrade_weights.items():
            worth.add_expression(variables.upgrade_done(upgrade, at_end=True), weight)
        objective = worth.summed(self._discounted_seconds_of_each_interval())
        if reward.resource_weight:
            at_the_horizon = np.eye(1, intervals + 1, k=intervals) * reward.resource_weight
            objective.add_coefficients(variables.stocks.minerals, at_the_horizon)
            objective.add_coefficients(variables.stocks.vespene, at_the_horizon)
        return objective

    def _discounted_seconds_of_each_interval(self) -> FloatArray:
        """What each interval's seconds count for: discounted from the plan's start by the reward's half-life, the last
        interval's with what the state at the horizon counts for after it, and each times the reward's time factor at
        the interval's end."""
        variables = self._variables
        reward = variables.inputs.reward
        edges = variables.edges
        horizon = float(edges[-1])
        tail = reward.terminal_time.seconds
        if reward.half_life is None:
            discounts = variables.widths.copy()
            discounts[-1] += tail
        else:
            decay = math.log(2) / reward.half_life.seconds
            discounts = (np.exp(-decay * edges[:-1]) - np.exp(-decay * edges[1:])) / decay
            discounts[-1] += (math.exp(-decay * horizon) - math.exp(-decay * (horizon + tail))) / decay
        if reward.time_factor is None:
            return discounts

        return discounts * np.array([reward.time_factor_at(variables.time_after(edge)) for edge in edges[1:].tolist()])

    def _worth_a_second_of_term(self, term: RewardTerm) -> RowExpression:
        """What `term`'s units are worth a second at each interval's end, its curve times the term's time factor then,
        its pieces ending at their counts times its count factor then, nothing where the time factor is 0: their count
        times the weight where it has one group and one piece, which runs on, and else a variable an interval of a time
        factor above 0 under each piece's line of each group's count, which the reward raises to the lowest. That is the
        curve of the smallest count, since no piece of a term of several groups falls."""
        variables = self._variables
        intervals = variables.interval_count
        ends = [variables.time_after(edge) for edge in variables.edges[1:].tolist()]
        factors = np.array([term.time_factor_at(time) for time in ends])
        counted = factors > 0
        worth = RowExpression(intervals)
        if not counted.any():
            return worth

        count_factors = np.array(
            [term.count_factor_at(time) if is_counted else 1.0 for time, is_counted in zip(ends, counted, strict=True)]
        )
        counts = [self._count_alive_of_group(group) for group in term.groups]
        requirements_met = self._whether_each_requirement_of_term_is_met(term)
        if len(counts) == 1 and len(term.weights.segments) == 1 and not requirements_met:
            return worth.add_expression(counts[0], factors * term.weights.segments[0].weight)

        values = variables.program.add_variables(int(counted.sum()), lower=-math.inf)
        worth.add_coefficients(values, np.eye(intervals)[:, counted])
        worth_before = np.zeros(intervals)
        count_before = np.zeros(intervals)
        for segment in term.weights.segments:
            for count in counts:
                under_line = RowExpression(intervals).add_expression(worth)
                under_line.add_expression(count, -segment.weight * factors)
                at_most = (worth_before - segment.weight * count_before) * factors
                variables.program.add_constraints(under_line.selected_rows(counted), upper=at_most[counted])
            if math.isfinite(segment.end_count):
                ends_at = segment.end_count * count_factors
                worth_before = worth_before + segment.weight * (ends_at - count_before)
                count_before = ends_at
        if requirements_met:
            most_counted = self._highest_count_of_term(term)
            most_worth = np.array(
                [
                    term.weights.worth_a_second_of_count(most_counted, count_factor=factor)
                    for factor in count_factors.tolist()
                ]
            )
            for is_met in requirements_met:
                while_unmet = RowExpression(intervals).add_expression(worth)
                while_unmet.add_expression(is_met, -most_worth * factors)
                variables.program.add_constraints(while_unmet.selected_rows(counted), upper=0.0)
        return worth

    def _whether_each_requirement_of_term_is_met(self, term: RewardTerm) -> list[RowExpression]:
        """Whether each requirement of `term` is met at each interval's end, 0 or 1, an expression a requirement: each
        upgrade it requires done, and a unit of each type it requires alive, two types that count as one being one
        requirement."""
        variables = self._variables
        model = variables.inputs.model
        required_unit_types = {model.unit_type_counted_as(unit_type) for unit_type in term.required_unit_types}
        upgrades_done = [variables.upgrade_done(upgrade, at_end=True) for upgrade in sorted(term.required_upgrades)]
        return upgrades_done + [
            self._whether_a_unit_of_type_is_alive(unit_type) for unit_type in sorted(required_unit_types)
        ]

    def _whether_a_unit_of_type_is_alive(self, unit_type: UnitTypeId) -> RowExpression:
        """Whether a unit of `unit_type` is alive at each interval's end, 0 or 1: a whole variable an interval, held at
        no more than the units of the type alive then, which the reward raises to 1 where there is one."""
        variables = self._variables
        intervals = variables.interval_count
        is_alive = variables.program.add_variables(intervals, upper=1.0, integral=True)
        whether_alive = RowExpression(intervals).add_coefficients(is_alive, np.eye(intervals))
        more_than_alive = RowExpression(intervals).add_expression(whether_alive)
        more_than_alive.add_expression(variables.count_alive(unit_type, at_end=True), -1.0)
        variables.program.add_constraints(more_than_alive, upper=0.0)
        return whether_alive

    def _count_alive_of_group(self, group: Mapping[UnitTypeId, float]) -> RowExpression:
        """How many units `group` counts alive at each interval's end, each for what the group says."""
        variables = self._variables
        model = variables.inputs.model
        count = RowExpression(variables.interval_count)
        for unit_type, counts_for in group.items():
            count.add_expression(variables.count_alive(model.unit_type_counted_as(unit_type), at_end=True), counts_for)
        return count

    def _highest_count_of_term(self, term: RewardTerm) -> float:
        """The highest count `term` can come to, the smallest of its groups': of each type a group counts for more than
        nothing, as many as the supply limit, or as the state has if those are more."""
        variables = self._variables
        model = variables.inputs.model
        units = variables.inputs.state.units
        return min(
            sum(
                counts_for * max(SUPPLY_LIMIT, units.get(model.unit_type_counted_as(unit_type), 0))
                for unit_type, counts_for in group.items()
                if counts_for > 0
            )
            for group in term.groups
        )
