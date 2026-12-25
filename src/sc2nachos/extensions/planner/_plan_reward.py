"""The reward of one plan's program: what its variables are worth, for the solver to make the most of."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import numpy as np

from sc2nachos.extensions.planner._milp import FloatArray, RowExpression
from sc2nachos.extensions.planner._terran_model import SUPPLY_LIMIT

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_variables import PlanVariables
    from sc2nachos.extensions.planner._reward import Reward, RewardTerm, WeightSegment
    from sc2nachos.ids import UnitTypeId


def build_reward_expression(variables: PlanVariables) -> RowExpression:
    """The reward of the plan of `variables`, one row for the solver to make the most of: each interval's worth,
    discounted, and the stock left at the horizon. A term of several groups, several pieces or requirements adds its
    own variables and constraints to the program."""
    reward = variables.inputs.reward
    intervals = variables.interval_count
    worth = RowExpression(intervals)
    for term in reward.terms:
        worth.add_expression(_worth_of(variables, term))
    for upgrade, weight in reward.upgrade_weights.items():
        worth.add_expression(variables.upgrade_done(upgrade, at_end=True), weight)
    objective = worth.summed(_discount_factors(variables, reward))
    if reward.resource_weight:
        at_the_horizon = np.eye(1, intervals + 1, k=intervals) * reward.resource_weight
        objective.add_coefficients(variables.stocks.minerals, at_the_horizon)
        objective.add_coefficients(variables.stocks.vespene, at_the_horizon)
    return objective


def _discount_factors(variables: PlanVariables, reward: Reward) -> FloatArray:
    """What each interval's seconds count for, discounted from the plan's start, the last interval's with what the state
    at the horizon counts for after it."""
    edges = variables.edges
    horizon = float(edges[-1])
    tail = reward.terminal_time.seconds
    if reward.half_life is None:
        discounts = variables.widths.copy()
        discounts[-1] += tail
        return discounts

    decay = math.log(2) / reward.half_life.seconds
    discounts = (np.exp(-decay * edges[:-1]) - np.exp(-decay * edges[1:])) / decay
    discounts[-1] += (math.exp(-decay * horizon) - math.exp(-decay * (horizon + tail))) / decay
    return discounts


def _worth_of(variables: PlanVariables, term: RewardTerm) -> RowExpression:
    """What `term`'s units are worth a second at each interval's end, its curve times the term's time factor then, its
    pieces ending at their counts times its count factor then, nothing where the time factor is 0: their count times the
    weight where it has one group and one piece, which runs on, and else a variable an interval of a time factor above
    0 under each piece's line of each group's count, which the reward raises to the lowest. That is the curve of the
    smallest count, since no piece of a term of several groups falls."""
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
    counts = [_count_of(variables, group) for group in term.groups]
    requirements_met = _requirements_met(variables, term)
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
        most_counted = _most_counted_by(variables, term)
        most_worth = np.array(
            [_worth_at(term.weights.segments, most_counted, count_factor=factor) for factor in count_factors.tolist()]
        )
        for is_met in requirements_met:
            while_unmet = RowExpression(intervals).add_expression(worth)
            while_unmet.add_expression(is_met, -most_worth * factors)
            variables.program.add_constraints(while_unmet.selected_rows(counted), upper=0.0)
    return worth


def _requirements_met(variables: PlanVariables, term: RewardTerm) -> list[RowExpression]:
    """Whether each requirement of `term` is met at each interval's end, 0 or 1, an expression a requirement: each
    upgrade it requires done, and a unit of each type it requires alive, two types that count as one being one
    requirement."""
    model = variables.inputs.model
    required_unit_types = {model.unit_type_counted_as(unit_type) for unit_type in term.required_unit_types}
    upgrades_done = [variables.upgrade_done(upgrade, at_end=True) for upgrade in sorted(term.required_upgrades)]
    return upgrades_done + [_whether_alive(variables, unit_type) for unit_type in sorted(required_unit_types)]


def _whether_alive(variables: PlanVariables, unit_type: UnitTypeId) -> RowExpression:
    """Whether a unit of `unit_type` is alive at each interval's end, 0 or 1: a whole variable an interval, held at no
    more than the units of the type alive then, which the reward raises to 1 where there is one."""
    intervals = variables.interval_count
    is_alive = variables.program.add_variables(intervals, upper=1.0, integral=True)
    whether_alive = RowExpression(intervals).add_coefficients(is_alive, np.eye(intervals))
    more_than_alive = RowExpression(intervals).add_expression(whether_alive)
    more_than_alive.add_expression(variables.count_alive(unit_type, at_end=True), -1.0)
    variables.program.add_constraints(more_than_alive, upper=0.0)
    return whether_alive


def _count_of(variables: PlanVariables, group: Mapping[UnitTypeId, float]) -> RowExpression:
    """How many units `group` counts alive at each interval's end, each for what the group says."""
    model = variables.inputs.model
    count = RowExpression(variables.interval_count)
    for unit_type, counts_for in group.items():
        count.add_expression(variables.count_alive(model.unit_type_counted_as(unit_type), at_end=True), counts_for)
    return count


def _most_counted_by(variables: PlanVariables, term: RewardTerm) -> float:
    """The highest count `term` can come to, the smallest of its groups': of each type a group counts for more than
    nothing, as many as the supply limit, or as the state has if those are more."""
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


def _worth_at(segments: Sequence[WeightSegment], count: float, *, count_factor: float) -> float:
    """What `segments` give `count` a second, each piece ending at its count times `count_factor`."""
    worth = 0.0
    count_before = 0.0
    for position, segment in enumerate(segments):
        is_last = position == len(segments) - 1
        ends_at = segment.end_count * count_factor if math.isfinite(segment.end_count) else math.inf
        count_within = count if is_last else min(count, ends_at)
        worth += segment.weight * max(count_within - count_before, 0.0)
        count_before = max(count_before, count_within)
    return worth
