"""The variables of one plan's program, and what is counted from them."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._builder_walks import BuilderWalks
from sc2nachos.extensions.planner._economy_model import (
    MULE_MINERALS_PER_MINING_SECOND,
    mule_mining_windows,
    rate_tiers,
)
from sc2nachos.extensions.planner._milp import BoolArray, FloatArray, LinearProgram, RowExpression, VariableBlock
from sc2nachos.extensions.planner._terran_model import SUPPLY_LIMIT
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE, on_a_whole_step
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId, UpgradeId

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_inputs import PlanInputs
    from sc2nachos.extensions.planner._terran_model import ProductionItem, TerranModel


@final
@dataclass(frozen=True, slots=True, eq=False, kw_only=True)
class ItemStarts:
    """The starts of one item of a plan."""

    so_far: VariableBlock
    """The variables of its starts so far by each interval's end."""
    is_whole: BoolArray
    """Whether its starts in each interval are whole."""
    completion_edges: FloatArray
    """The index of the edge a start in each interval is done by: the first edge at or after the start's end, past the
    last edge's index if that is after the horizon."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ResourceStocks:
    """The variables of what is in stock at each edge, the first edge's what the state has."""

    minerals: VariableBlock
    """The minerals in stock at each edge."""
    vespene: VariableBlock
    """The vespene in stock at each edge."""


@final
@dataclass(frozen=True, slots=True)
class WorkerTier:
    """One tier of the workers at mineral fields or refineries: how many work in it in each interval, how many of them a
    field or refinery takes, and what each brings in a second."""

    variables: VariableBlock
    """How many workers work in the tier in each interval."""
    workers_per_site: int
    """How many of them a field or refinery takes."""
    income_per_worker_second: float
    """The minerals or the vespene each brings in a second."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerVariables:
    """The variables of the workers at mineral fields and at refineries."""

    mining: tuple[WorkerTier, ...]
    """The tiers of the workers at mineral fields, one for each run of one rate in the economy's."""
    collecting: tuple[WorkerTier, ...]
    """The tiers of the workers at refineries, alike."""
    started_mining: tuple[VariableBlock, ...]
    """The workers that start to mine in each interval, a block for each mining tier; none where the economy's
    `initial_harvest_delay` is 0."""
    started_collecting: tuple[VariableBlock, ...]
    """The workers that start to collect in each interval, a block for each collecting tier; none alike."""


@final
class PlanVariables:
    """The variables of the program of one plan from `inputs`, and what is counted from them. The variables are each
    item's starts so far by each interval's end, each resource's stock at each edge, and the workers in each tier of
    the economy's rates in each interval. What is counted from them are expressions for the constraints and the reward
    to use: the starts in an interval, those done by one, the units alive, the upgrades done, the income, and how long
    a start keeps its producer busy.

    Raises `ValueError` for a negative walk from the economy's `builder_walk_time`, and for a unit in production in the
    state of a type that is no item of the model's.
    """

    __slots__ = (
        "builder_walks",
        "builders_free_after",
        "edges",
        "index_of_unit_type",
        "index_of_upgrade",
        "inputs",
        "item_starts",
        "program",
        "stocks",
        "unit_completions",
        "widths",
        "workers",
        "_start_limits",
    )

    inputs: PlanInputs
    """What the plan is planned from."""
    program: LinearProgram
    """The program the variables are added to."""
    edges: FloatArray
    """The edges of the plan's intervals, in seconds from the plan's start."""
    widths: FloatArray
    """How long each interval is, in seconds."""
    builder_walks: BuilderWalks
    """How long an SCV walks to build each structure."""
    unit_completions: tuple[tuple[UnitTypeId, float], ...]
    """Each unit the state has in production, with the seconds until it is done: a structure an SCV builds after any
    walk there."""
    builders_free_after: tuple[float, ...]
    """The seconds until each SCV that builds, or walks to build, is free again: after its walk back, less the
    economy's `initial_harvest_delay`, which it pays as it starts work."""
    index_of_unit_type: Mapping[UnitTypeId, int]
    """The index among the items of the one that makes each unit type."""
    index_of_upgrade: Mapping[UpgradeId, int]
    """The index among the items of the one that researches each upgrade."""
    item_starts: list[ItemStarts]
    """The starts of each item, in the items' order."""
    stocks: ResourceStocks
    """The stock of minerals and of vespene at each edge."""
    workers: WorkerVariables
    """The workers at mineral fields and at refineries in each interval."""

    def __init__(self, inputs: PlanInputs) -> None:
        self.inputs = inputs
        self.program = LinearProgram()
        self.edges = np.asarray(inputs.edges, dtype=float)
        self.widths = np.diff(self.edges)
        self.builder_walks = BuilderWalks(inputs.model, inputs.economy)
        self.unit_completions, self.builders_free_after = self._completions_and_builders()
        self.index_of_unit_type = {
            item.unit_type: index for index, item in enumerate(inputs.items) if item.unit_type is not None
        }
        self.index_of_upgrade = {
            item.upgrade: index for index, item in enumerate(inputs.items) if item.upgrade is not None
        }
        self._start_limits = _limits_by_counted_type(inputs.start_limits, inputs.model)
        self.item_starts = []
        for item, is_whole in zip(inputs.items, self._whole_intervals(), strict=True):
            self._add_starts_of(item, is_whole)
        resources = inputs.state.resources
        self.stocks = ResourceStocks(
            minerals=self._add_stock(resources.minerals), vespene=self._add_stock(resources.vespene)
        )
        self.workers = self._add_workers()

    @property
    def interval_count(self) -> int:
        """How many intervals the grid has."""
        return len(self.widths)

    def time_after(self, seconds: float) -> GameTime:
        """The game time `seconds` after the plan's start, on a whole game step where it is meant for one."""
        return on_a_whole_step(self.inputs.state.time + GameTime(seconds=seconds))

    def _completions_and_builders(self) -> tuple[tuple[tuple[UnitTypeId, float], ...], tuple[float, ...]]:
        """What `unit_completions` and `builders_free_after` hold.

        Raises `ValueError` for a unit in production of a type that is no item of the model's."""
        state = self.inputs.state
        for in_production in (*state.unit_completions, *state.worker_builds):
            if in_production.unit_type not in self.inputs.model.unit_items:
                raise ValueError(
                    f"the state holds a {in_production.unit_type.name} in production, which the planner cannot make "
                    "for Terran"
                )
        completions = [(completion.unit_type, completion.time_left.seconds) for completion in state.unit_completions]
        builders_free_after: list[float] = []
        for build in state.worker_builds:
            done_after = self.builder_walks.seconds_until_built(build)
            completions.append((build.unit_type, done_after))
            builders_free_after.append(done_after + self.builder_walks.seconds_away_after(build.unit_type))
        return tuple(completions), tuple(builders_free_after)

    def _whole_intervals(self) -> list[BoolArray]:
        """For each item, the intervals its starts are whole in: those that start before its time in the inputs'
        `fluid_after_seconds`, and every one for an upgrade a term of the reward requires, a share of which would
        unlock that share of all the term could ever be worth, far more than of what its units are."""
        inputs = self.inputs
        required = frozenset[UpgradeId]().union(*(term.required_upgrades for term in inputs.reward.terms))
        return [
            np.ones(self.interval_count, dtype=bool)
            if item.upgrade in required
            else self.edges[:-1] < fluid_after - SECONDS_TOLERANCE
            for item, fluid_after in zip(inputs.items, inputs.fluid_after_seconds, strict=True)
        ]

    def _add_starts_of(self, item: ProductionItem, is_whole: BoolArray) -> None:
        """Add the variables of the next item, `item`: its starts so far by each interval's end, whole in the intervals
        `is_whole` marks, which run from the first, so that each of those intervals' starts is whole too. An interval's
        starts are held between none and the most the interval takes: none before an SCV could walk there, and none of
        an upgrade done or being researched."""
        state = self.inputs.state
        interval_starts = self.edges[:-1]
        most_in_interval = np.full(len(interval_starts), self.most_starts_in_an_interval(item))
        walk = self.builder_walks.seconds_there(item.unit_type)
        most_in_interval[interval_starts < walk - SECONDS_TOLERANCE] = 0.0
        if item.upgrade is not None and (item.upgrade in state.upgrades or item.upgrade in state.upgrade_completions):
            most_in_interval[:] = 0.0
        so_far = self.program.add_variables(len(interval_starts), upper=np.cumsum(most_in_interval), integral=is_whole)
        completion_edges = self._edge_index(interval_starts + item.build_seconds)
        self.item_starts.append(ItemStarts(so_far=so_far, is_whole=is_whole, completion_edges=completion_edges))
        self.program.add_constraints(
            self.starts_in_interval(len(self.item_starts) - 1), lower=0.0, upper=most_in_interval
        )

    def _add_stock(self, initial: float) -> VariableBlock:
        """The variables of a resource's stock at each edge, the first `initial`."""
        lower = np.zeros(self.interval_count + 1)
        upper = np.full(self.interval_count + 1, math.inf)
        lower[0] = upper[0] = initial
        return self.program.add_variables(self.interval_count + 1, lower=lower, upper=upper)

    def _add_workers(self) -> WorkerVariables:
        """The variables of the workers: those in each tier of the economy's rates in each interval, and those that
        start to mine or to collect in each, unless the economy's `initial_harvest_delay` is 0."""
        economy = self.inputs.economy
        mining = self._add_worker_tiers(economy.minerals_per_miner_second)
        collecting = self._add_worker_tiers(economy.vespene_per_collector_second)
        started_mining: tuple[VariableBlock, ...] = ()
        started_collecting: tuple[VariableBlock, ...] = ()
        if economy.initial_harvest_delay.seconds:
            started_mining = tuple(self.program.add_variables(self.interval_count) for _ in mining)
            started_collecting = tuple(self.program.add_variables(self.interval_count) for _ in collecting)
        return WorkerVariables(
            mining=mining, collecting=collecting, started_mining=started_mining, started_collecting=started_collecting
        )

    def _add_worker_tiers(self, rates: Sequence[float]) -> tuple[WorkerTier, ...]:
        """The variables of how many workers work in each tier of `rates`, each worker's at a field or refinery, in each
        interval."""
        return tuple(
            WorkerTier(self.program.add_variables(self.interval_count), workers, rate)
            for workers, rate in rate_tiers(rates)
        )

    def working_in(self, tiers: Sequence[WorkerTier]) -> RowExpression:
        """The workers working in `tiers` in each interval."""
        working = RowExpression(self.interval_count)
        for tier in tiers:
            working.add_coefficients(tier.variables, np.eye(self.interval_count))
        return working

    def incomes_a_second(self) -> tuple[RowExpression, RowExpression]:
        """The minerals and the vespene that come in a second in each interval: what the workers bring in, and for
        minerals what the orbital commands' MULEs mine."""
        workers = self.workers
        mineral_income = self._income_of(workers.mining, workers.started_mining)
        mineral_income.add_expression(self._mule_income_a_second())
        return mineral_income, self._income_of(workers.collecting, workers.started_collecting)

    def _mule_income_a_second(self) -> RowExpression:
        """The minerals the orbital commands' MULEs mine a second in each interval.

        An orbital command done after the plan's start, from production or by the plan, calls its MULEs at the times
        the economy gives (`mule_mining_windows`), counted from the edge it is done by. One that stands at the plan's
        start mines at the economy's average rate in every interval, since the state does not hold its energy.
        """
        economy = self.inputs.economy
        income = RowExpression(self.interval_count)
        if not economy.mule_energy_fraction:
            return income

        standing_orbital_commands = self.inputs.state.units.get(UnitTypeId.ORBITAL_COMMAND, 0)
        income.constant += economy.mule_minerals_per_orbital_second * standing_orbital_commands
        for completion_type, seconds in self.unit_completions:
            if completion_type == UnitTypeId.ORBITAL_COMMAND:
                mining_shares = self._mule_mining_shares(self._edge_index(np.array([seconds])))
                income.constant += MULE_MINERALS_PER_MINING_SECOND * mining_shares[:, 0]
        if (index := self.index_of_unit_type.get(UnitTypeId.ORBITAL_COMMAND)) is not None:
            mining_shares = self._mule_mining_shares(self.item_starts[index].completion_edges)
            self.add_starts_to(income, index, MULE_MINERALS_PER_MINING_SECOND * mining_shares)
        return income

    def _mule_mining_shares(self, done_by_edges: FloatArray) -> FloatArray:
        """The share of each interval, by row, in which a MULE mines of an orbital command done by each of the edges
        `done_by_edges`, by column: the edges' indices, past the last edge's for one not done within the plan."""
        last_edge = self.interval_count
        is_done_within_the_plan = done_by_edges <= last_edge
        done_seconds = np.where(
            is_done_within_the_plan, self.edges[np.minimum(done_by_edges, last_edge).astype(int)], math.inf
        )
        mining_seconds = np.zeros((self.interval_count, len(done_by_edges)))
        for window_start, window_end in mule_mining_windows(self.inputs.economy, until_seconds=self.edges[-1]):
            overlap_start = np.maximum(done_seconds[None, :] + window_start, self.edges[:-1][:, None])
            overlap_end = np.minimum(done_seconds[None, :] + window_end, self.edges[1:][:, None])
            mining_seconds += np.maximum(overlap_end - overlap_start, 0.0)
        return mining_seconds / self.widths[:, None]

    def _income_of(self, tiers: Sequence[WorkerTier], started: Sequence[VariableBlock]) -> RowExpression:
        """What the workers in `tiers` bring in a second in each interval, less what those `started` in a tier do not
        yet: nothing for the economy's `initial_harvest_delay` from the start of the interval they start in."""
        income = RowExpression(self.interval_count)
        for tier in tiers:
            income.add_coefficients(tier.variables, np.eye(self.interval_count) * tier.income_per_worker_second)
        for tier, started_in_tier in zip(tiers, started, strict=False):
            income.add_coefficients(
                started_in_tier, -tier.income_per_worker_second * self._initial_harvest_delay_shares()
            )
        return income

    def _initial_harvest_delay_shares(self) -> FloatArray:
        """The share of each interval, by row, within the economy's `initial_harvest_delay` of each interval's start, by
        column: what a worker that starts work at that start loses of it."""
        started_at = self.edges[:-1][None, :]
        overlap_start = np.maximum(started_at, self.edges[:-1][:, None])
        delay = self.inputs.economy.initial_harvest_delay.seconds
        overlap_end = np.minimum(started_at + delay, self.edges[1:][:, None])
        return np.maximum(overlap_end - overlap_start, 0.0) / self.widths[:, None]

    def most_starts_in_an_interval(self, item: ProductionItem) -> float:
        """The most of `item` that can start in one interval."""
        state = self.inputs.state
        planned_expansions = self.inputs.planned_expansions
        if item.upgrade is not None:
            most = 1.0
        elif item.unit_type is UnitTypeId.COMMAND_CENTER:
            most = float(len(planned_expansions))
        elif item.unit_type is UnitTypeId.REFINERY:
            geysers_of_planned_expansions = sum(base.geysers for base in planned_expansions)
            geysers_coming = geysers_of_planned_expansions + sum(build.geysers_added for build in state.worker_builds)
            most = float(state.free_geysers + geysers_coming)
        elif item.morphed_from is not None:
            in_production = sum(build.unit_type is UnitTypeId.COMMAND_CENTER for build in state.worker_builds)
            townhalls_coming = len(planned_expansions) + in_production
            most = float(state.units.get(item.morphed_from, 0) + townhalls_coming)
        elif item.cost.supply > 0:
            most = float(math.floor(SUPPLY_LIMIT / item.cost.supply))
        else:
            # No tighter bound: more than any plan starts of one item in one interval.
            most = 100.0
        return min(most, self.start_limit_of(item))

    def start_limit_of(self, item: ProductionItem) -> float:
        """The most of `item` that start over the plan by the inputs' `start_limits`, infinite with none."""
        return math.inf if item.product is None else self._start_limits.get(item.product, math.inf)

    def _edge_index(self, seconds: FloatArray) -> FloatArray:
        """The index of the first edge at or after each of `seconds`, past the last edge's index if after it."""
        return np.searchsorted(self.edges, seconds - SECONDS_TOLERANCE, side="left").astype(float)

    def _row_edges(self, *, at_end: bool) -> FloatArray:
        """The index of the edge each interval's row counts at: its start, or its end."""
        return np.arange(self.interval_count, dtype=float) + (1.0 if at_end else 0.0)

    def add_starts_to(
        self, expression: RowExpression, index: int, per_start_in_interval: FloatArray | float
    ) -> RowExpression:
        """Add to `expression` the starts of item `index` in each interval, each times `per_start_in_interval`: a matrix
        of a row to each of the expression's rows and a column to each interval, or one number for every one of them;
        returns `expression`. An interval's starts being those so far less those of the interval before, the starts so
        far by an interval's end take the interval's column less the next one's."""
        per_start = np.broadcast_to(
            np.asarray(per_start_in_interval, dtype=float), (expression.rows, self.interval_count)
        )
        per_start_so_far = per_start.copy()
        per_start_so_far[:, :-1] -= per_start[:, 1:]
        return expression.add_coefficients(self.item_starts[index].so_far, per_start_so_far)

    def started_so_far(self, index: int) -> RowExpression:
        """The starts of item `index` in each interval and the intervals before."""
        return RowExpression(self.interval_count).add_coefficients(
            self.item_starts[index].so_far, np.eye(self.interval_count)
        )

    def starts_in_interval(self, index: int) -> RowExpression:
        """The starts of item `index` in each interval."""
        return self.add_starts_to(RowExpression(self.interval_count), index, np.eye(self.interval_count))

    def starts_over_the_plan(self, index: int) -> RowExpression:
        """One row: the starts of item `index` over the whole plan."""
        return self.add_starts_to(RowExpression(1), index, 1.0)

    def starts_done(self, index: int, *, at_end: bool, later_by: float = 0.0) -> RowExpression:
        """The starts of item `index` done by each interval's start, or its end; with `later_by`, those done that many
        seconds before."""
        rows = self._row_edges(at_end=at_end)
        completion_edges = (
            self.item_starts[index].completion_edges
            if not later_by
            else self._edge_index(self.edges[:-1] + self.inputs.items[index].build_seconds + later_by)
        )
        done = (completion_edges[None, :] <= rows[:, None]).astype(float)
        return self.add_starts_to(RowExpression(len(rows)), index, done)

    def done_by(self, seconds: float, *, at_end: bool) -> FloatArray:
        """For each interval's start, or its end, whether something done after `seconds` is done."""
        return (self._edge_index(np.array([seconds]))[0] <= self._row_edges(at_end=at_end)).astype(float)

    def count_alive(self, unit_type: UnitTypeId, *, at_end: bool) -> RowExpression:
        """The units of `unit_type` alive at each interval's start, or its end: those alive now, those in production and
        those the plan starts, less those morphed into another type."""
        inputs = self.inputs
        rows = self._row_edges(at_end=at_end)
        count = RowExpression(len(rows))
        count.constant = np.full(len(rows), float(inputs.state.units.get(unit_type, 0)))
        for completion_type, seconds in self.unit_completions:
            if completion_type == unit_type:
                count.constant += self.done_by(seconds, at_end=at_end)
            elif inputs.model.unit_items[completion_type].morphed_from == unit_type:
                count.constant -= self.done_by(seconds, at_end=at_end)
        for index, item in enumerate(inputs.items):
            if item.unit_type == unit_type:
                count.add_expression(self.starts_done(index, at_end=at_end))
            elif item.morphed_from == unit_type:
                count.add_expression(self.starts_done(index, at_end=at_end), -1.0)
        return count

    def made_since_start(self, unit_type: UnitTypeId) -> RowExpression:
        """The units of `unit_type` done since the plan's start by each interval's start, from production or the
        plan."""
        made = RowExpression(self.interval_count)
        for completion_type, seconds in self.unit_completions:
            if completion_type == unit_type:
                made.constant += self.done_by(seconds, at_end=False)
        if (index := self.index_of_unit_type.get(unit_type)) is not None:
            made.add_expression(self.starts_done(index, at_end=False))
        return made

    def upgrade_done(self, upgrade: UpgradeId, *, at_end: bool) -> RowExpression:
        """Whether `upgrade` is done by each interval's start, or its end."""
        state = self.inputs.state
        done = RowExpression(self.interval_count)
        if upgrade in state.upgrades:
            done.constant += 1.0
        elif upgrade in state.upgrade_completions:
            done.constant += self.done_by(state.upgrade_completions[upgrade].seconds, at_end=at_end)
        elif (index := self.index_of_upgrade.get(upgrade)) is not None:
            done.add_expression(self.starts_done(index, at_end=at_end))
        return done

    def busy_seconds(self, index: int, *, before: float = 0.0, after: float = 0.0) -> FloatArray:
        """The seconds of each interval, by row, that one start of item `index` in each interval, by column, keeps busy:
        from `before` seconds ahead of the start to `after` seconds past its end, less the overrun ignored of a whole
        start."""
        busy_from = self.edges[:-1][None, :] - before
        busy_until = self.edges[:-1][None, :] + self.inputs.items[index].build_seconds + after
        overlap_start = np.maximum(busy_from, self.edges[:-1][:, None])
        overlap_end = np.minimum(busy_until, self.edges[1:][:, None])
        busy = np.maximum(overlap_end - overlap_start, 0.0)
        began_before = self.edges[:-1][:, None] > busy_from + SECONDS_TOLERANCE
        is_whole = self.item_starts[index].is_whole[None, :]
        return np.where(self._is_overrun_ignored(busy, self.widths[:, None], began_before) & is_whole, 0.0, busy)

    def busy_seconds_until(self, end_seconds: float, *, start_seconds: float = 0.0) -> FloatArray:
        """The seconds of each interval within `start_seconds` to `end_seconds` from the plan's start, less the overrun
        ignored. What is busy from the plan's start began before it."""
        overlap_start = np.maximum(self.edges[:-1], start_seconds)
        busy = np.maximum(np.minimum(self.edges[1:], end_seconds) - overlap_start, 0.0)
        began_before = (self.edges[:-1] > start_seconds + SECONDS_TOLERANCE) | (start_seconds <= SECONDS_TOLERANCE)
        return np.where(self._is_overrun_ignored(busy, self.widths, began_before), 0.0, busy)

    def _is_overrun_ignored(self, busy: FloatArray, widths: FloatArray, began_before: BoolArray) -> BoolArray:
        """Whether the `busy` seconds of each interval, `widths` long, are an overrun to ignore: of what `began_before`
        the interval and ends in it, less than the inputs' `max_ignored_overrun` of the interval."""
        most_ignored = self.inputs.max_ignored_overrun * widths - SECONDS_TOLERANCE
        return began_before & (busy > SECONDS_TOLERANCE) & (busy < most_ignored)

    def shorter_than_every_build_and_whole(self, indices: Sequence[int]) -> BoolArray:
        """Whether each interval is no longer than every build of the items `indices`, and their starts in it are whole:
        where a build under way keeps its producer from a start in the interval, as a start sits on its first second."""
        shortest = min(self.inputs.items[index].build_seconds for index in indices)
        is_whole = np.logical_and.reduce([self.item_starts[index].is_whole for index in indices])
        return (self.widths <= shortest + SECONDS_TOLERANCE) & is_whole


def _limits_by_counted_type(
    start_limits: Mapping[UnitTypeId | UpgradeId, int], model: TerranModel
) -> dict[UnitTypeId | UpgradeId, float]:
    """`start_limits`, each unit type's under the type it counts as by `model`, the lowest of those of one type."""
    limits: dict[UnitTypeId | UpgradeId, float] = {}
    for made, limit in start_limits.items():
        counted = model.unit_type_counted_as(made) if isinstance(made, UnitTypeId) else made
        limits[counted] = min(float(limit), limits.get(counted, math.inf))
    return limits
