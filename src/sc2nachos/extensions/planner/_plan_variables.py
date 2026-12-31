"""The variables of one plan's program, and what is counted from them."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._builder_walks import BuilderWalks
from sc2nachos.extensions.planner._economy_model import rate_tiers
from sc2nachos.extensions.planner._kept_decisions import KeptDecisions
from sc2nachos.extensions.planner._milp import BoolArray, FloatArray, LinearProgram, RowExpression, VariableBlock
from sc2nachos.extensions.planner._production_kind import ProductionKind
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.state import Supply

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_inputs import PlanInputs
    from sc2nachos.extensions.planner._planner_state import WorkerBuild
    from sc2nachos.extensions.planner._terran_model import ProductionItem


@final
@dataclass(frozen=True, slots=True, eq=False, kw_only=True)
class ItemStarts:
    """The starts of one item of a plan."""

    so_far: VariableBlock
    """The variables of its starts so far by each interval's end, but those the plan's `starts_without_add_on` holds:
    of a unit a host makes with an add-on or without, the starts at a host with none are variables of their own in
    the intervals the plan tells the two apart in."""
    most_so_far: FloatArray
    """The most of it that can have started by each interval's end, which the variables are held below."""
    is_whole: BoolArray
    """Whether its starts in each interval are whole."""
    completion_edges: FloatArray
    """The index of the edge a start in each interval is done by: the first edge at or after the start's end, past the
    last edge's index if that is after the horizon."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class UnitUnderWay:
    """One unit the state has in production, as the plan's program takes it."""

    unit_type: UnitTypeId
    """The type it counts as."""
    item: ProductionItem
    """The model's item that makes a unit of its type."""
    done_after_seconds: float
    """The seconds from the plan's start until it is done: for a structure a worker builds, after any walk there."""
    worker_build: WorkerBuild | None
    """What the state says of it if a worker builds it, and `None` for a train, a morph or an add-on."""
    cancelled_variable: VariableBlock | None
    """The variable that is 1 if the plan cancels it at the plan's start and 0 if the plan keeps it. `None` for one the
    plan cannot cancel."""

    @property
    def is_cancellable(self) -> bool:
        """Whether the plan may cancel it."""
        return self.cancelled_variable is not None

    def add_amount_to(
        self,
        expression: RowExpression,
        *,
        if_kept: FloatArray | float,
        if_cancelled: FloatArray | float = 0.0,
    ) -> None:
        """Add to `expression` what this unit brings: `if_kept` if the plan keeps the unit, and `if_cancelled` if it
        cancels it. Each is one number for every row, or an array with a number for each row. A unit the plan cannot
        cancel always brings `if_kept`.

        The constant takes the amount if kept, so it is what it would be if the plan could cancel nothing, and the
        variable of whether the unit is cancelled takes the difference."""
        amount_if_kept = np.broadcast_to(np.asarray(if_kept, dtype=float), (expression.row_count,))
        expression.constant += amount_if_kept
        if self.cancelled_variable is not None:
            amount_if_cancelled = np.broadcast_to(np.asarray(if_cancelled, dtype=float), (expression.row_count,))
            expression.add_coefficients(self.cancelled_variable, (amount_if_cancelled - amount_if_kept)[:, None])


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ResourceStocks:
    """The variables of what is in stock at each edge, the first edge's what the state has."""

    minerals: VariableBlock
    """The minerals in stock at each edge."""
    vespene: VariableBlock
    """The vespene in stock at each edge."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerTier:
    """One tier of the workers at mineral fields or refineries: how many work in it in each interval, how many of them a
    field or refinery takes, and what each brings in a second."""

    variables: VariableBlock
    """How many workers work in the tier in each interval."""
    workers_per_resource: int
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
    item's starts so far by each interval's end, each resource's stock at each edge, the workers in each tier of the
    economy's rates in each interval, whether each structure going up that the plan may cancel is cancelled, and, of
    each unit a host makes with an add-on or without, the starts at a host with none. What is
    counted from them are expressions for the constraints and the reward to use: the starts in an interval, those done
    by one, the units alive, the upgrades done, the income, and how long a start keeps its producer busy.

    Raises `ValueError` for a negative walk from the economy's `builder_walk_time`, and for a unit in production in the
    state of a type that is no item of the model's.
    """

    __slots__ = (
        "add_on_hosts_apart",
        "builder_walks",
        "edge_seconds",
        "inputs",
        "interval_seconds",
        "item_index_by_unit_type",
        "item_index_by_upgrade",
        "item_starts",
        "program",
        "starts_without_add_on",
        "stocks",
        "units_under_way",
        "workers",
        "_start_limits",
    )

    inputs: PlanInputs
    """What the plan is planned from."""
    program: LinearProgram
    """The program the variables are added to."""
    edge_seconds: FloatArray
    """The edges of the plan's intervals, in seconds from the plan's start."""
    interval_seconds: FloatArray
    """How long each interval is, in seconds."""
    builder_walks: BuilderWalks
    """How long a worker walks to build each structure."""
    units_under_way: tuple[UnitUnderWay, ...]
    """Each unit the state has in production: those a structure makes, then the structures a worker builds."""
    item_index_by_unit_type: Mapping[UnitTypeId, int]
    """The index among the items of the one that makes each unit type."""
    item_index_by_upgrade: Mapping[UpgradeId, int]
    """The index among the items of the one that researches each upgrade."""
    item_starts: list[ItemStarts]
    """The starts of each item, in the items' order."""
    add_on_hosts_apart: BoolArray
    """Whether the plan tells a host with an add-on from one with none in each interval: in those that start before the
    inputs' `add_on_hosts_apart_seconds`, which run from the first."""
    starts_without_add_on: Mapping[int, VariableBlock]
    """For each item a host makes with an add-on or without, by its index among the items: the variables of its starts
    at a host with no add-on in each interval of `add_on_hosts_apart`. Its `item_starts` hold its other starts: in
    those intervals the starts at a host with an add-on, and in the others all of them."""
    stocks: ResourceStocks
    """The stock of minerals and of vespene at each edge."""
    workers: WorkerVariables
    """The workers at mineral fields and at refineries in each interval."""

    def __init__(self, inputs: PlanInputs) -> None:
        self.inputs = inputs
        self.program = LinearProgram()
        self.edge_seconds = np.asarray(inputs.edge_seconds, dtype=float)
        self.interval_seconds = np.diff(self.edge_seconds)
        self.builder_walks = BuilderWalks(inputs.model, inputs.economy)
        self.units_under_way = self._add_units_under_way()
        self.item_index_by_unit_type = {
            item.product: index for index, item in enumerate(inputs.items) if isinstance(item.product, UnitTypeId)
        }
        self.item_index_by_upgrade = {
            item.product: index for index, item in enumerate(inputs.items) if isinstance(item.product, UpgradeId)
        }
        self._start_limits = inputs.model.start_limits_by_counted_type(inputs.start_limits)
        self.item_starts = []
        # None yet, as `_add_starts_of` holds each item's other starts in bounds by `add_starts_to`.
        self.starts_without_add_on = {}
        for item, is_whole in zip(inputs.items, self._whole_intervals(), strict=True):
            self._add_starts_of(item, is_whole)
        self.add_on_hosts_apart = self.edge_seconds[:-1] < inputs.add_on_hosts_apart_seconds - SECONDS_TOLERANCE
        self.starts_without_add_on = self._add_starts_without_add_on()
        resources = inputs.state.resources
        self.stocks = ResourceStocks(
            minerals=self._add_stock(resources.minerals), vespene=self._add_stock(resources.vespene)
        )
        self.workers = self._add_workers()
        if inputs.kept_decisions is not None:
            self._hold_decisions(inputs.kept_decisions)

    @property
    def interval_count(self) -> int:
        """How many intervals the grid has."""
        return len(self.interval_seconds)

    @property
    def interval_end_times(self) -> list[GameTime]:
        """The game time each interval ends at."""
        return [self.time_after(seconds) for seconds in self.edge_seconds[1:].tolist()]

    def time_after(self, seconds: float) -> GameTime:
        """The game time `seconds` after the plan's start, on a whole game step where it is meant for one."""
        return (self.inputs.state.time + GameTime(seconds=seconds)).to_whole()

    def to_kept_decisions(self, values: FloatArray, *, interval_count: int, keep_worker_split: bool) -> KeptDecisions:
        """What a later stage keeps of a solution with the program's variables at `values`: the starts in the first
        `interval_count` intervals, all of them whole, what it cancels, and with `keep_worker_split` how its workers
        are divided in those intervals."""
        workers: list[FloatArray] | None = None
        if keep_worker_split:
            # A solver may leave a count a rounding error below none.
            workers = [
                np.maximum(values[tier.variables.to_slice()][:interval_count], 0.0) for tier in self._worker_tiers
            ]
        return KeptDecisions(
            starts_so_far=[np.rint(values[starts.so_far.to_slice()][:interval_count]) for starts in self.item_starts],
            starts_without_add_on={
                index: np.rint(values[block.to_slice()][:interval_count])
                for index, block in self.starts_without_add_on.items()
            },
            cancellations=[np.rint(values[block.to_slice()]) for block in self._cancelled_variables],
            workers=workers,
        )

    def _hold_decisions(self, kept: KeptDecisions) -> None:
        """Hold the variables of what an earlier stage decided at what `kept` says."""
        for starts, starts_so_far in zip(self.item_starts, kept.starts_so_far, strict=True):
            self.program.hold_first_variables(starts.so_far, starts_so_far)
        for index, starts_in_intervals in kept.starts_without_add_on.items():
            self.program.hold_first_variables(self.starts_without_add_on[index], starts_in_intervals)
        for block, cancelled in zip(self._cancelled_variables, kept.cancellations, strict=True):
            self.program.hold_first_variables(block, cancelled)
        if kept.workers is not None:
            for tier, workers in zip(self._worker_tiers, kept.workers, strict=True):
                self.program.hold_first_variables(tier.variables, workers)

    @property
    def _cancelled_variables(self) -> list[VariableBlock]:
        """The variable of each unit under way that the plan may cancel, in the units' order."""
        return [unit.cancelled_variable for unit in self.units_under_way if unit.cancelled_variable is not None]

    @property
    def _worker_tiers(self) -> tuple[WorkerTier, ...]:
        """Every tier of the workers, those at mineral fields first."""
        return (*self.workers.mining, *self.workers.collecting)

    def _add_units_under_way(self) -> tuple[UnitUnderWay, ...]:
        """What `units_under_way` holds, with a variable of whether it is cancelled for each one the plan may cancel: a
        structure going up, which has a `unit_id`, of one of the inputs' `cancellable_types`.

        Raises `ValueError` for a unit in production of a type that is no item of the model's."""
        inputs = self.inputs
        state = inputs.state
        unit_items = inputs.model.unit_items
        for completion_or_build in (*state.unit_completions, *state.worker_builds):
            if completion_or_build.unit_type not in unit_items:
                raise ValueError(
                    f"the state holds a {completion_or_build.unit_type.name} in production, which the planner cannot "
                    "make for Terran"
                )
        units_under_way = [
            UnitUnderWay(
                unit_type=completion.unit_type,
                item=unit_items[completion.unit_type],
                done_after_seconds=completion.time_left.seconds,
                worker_build=None,
                cancelled_variable=None,
            )
            for completion in state.unit_completions
        ]
        for build in state.worker_builds:
            is_cancellable = build.unit_id is not None and build.unit_type in inputs.cancellable_types
            units_under_way.append(
                UnitUnderWay(
                    unit_type=build.unit_type,
                    item=unit_items[build.unit_type],
                    done_after_seconds=self.builder_walks.seconds_until_built(build),
                    worker_build=build,
                    cancelled_variable=(
                        self.program.add_variables(1, upper=1.0, integral=True) if is_cancellable else None
                    ),
                )
            )
        return tuple(units_under_way)

    def _whole_intervals(self) -> list[BoolArray]:
        """For each item, the intervals its starts are whole in: those that start before its time in the inputs'
        `fluid_after_seconds`. An upgrade a term of the reward requires is whole in every interval: half of it would
        unlock half of all the term could ever be worth."""
        inputs = self.inputs
        required = frozenset[UpgradeId]().union(*(term.required_upgrades for term in inputs.reward.terms))
        return [
            np.ones(self.interval_count, dtype=bool)
            if item.upgrade in required
            else self.edge_seconds[:-1] < fluid_after - SECONDS_TOLERANCE
            for item, fluid_after in zip(inputs.items, inputs.fluid_after_seconds, strict=True)
        ]

    def _add_starts_of(self, item: ProductionItem, is_whole: BoolArray) -> None:
        """Add the variables of the next item, `item`: its starts so far by each interval's end, whole in the intervals
        `is_whole` marks, which run from the first, so that each of those intervals' starts is whole too. An interval's
        starts are held between none and the most the interval takes: none before a worker could walk there, none
        before the inputs' earliest start of the item or after their latest, and none of an upgrade done or being
        researched."""
        state = self.inputs.state
        interval_starts = self.edge_seconds[:-1]
        most_in_interval = np.full(len(interval_starts), self.most_starts_in_an_interval(item))
        walk = self.builder_walks.seconds_there(item.unit_type)
        earliest_start = max(walk, self.inputs.earliest_start_seconds.get(item.product, 0.0))
        most_in_interval[interval_starts < earliest_start - SECONDS_TOLERANCE] = 0.0
        latest_start = self.inputs.latest_start_seconds.get(item.product, math.inf)
        most_in_interval[interval_starts > latest_start + SECONDS_TOLERANCE] = 0.0
        if item.upgrade is not None and (item.upgrade in state.upgrades or item.upgrade in state.upgrade_completions):
            most_in_interval[:] = 0.0
        most_so_far = np.cumsum(most_in_interval)
        so_far = self.program.add_variables(len(interval_starts), upper=most_so_far, integral=is_whole)
        completion_edges = self.edge_index(interval_starts + item.build_seconds)
        self.item_starts.append(
            ItemStarts(so_far=so_far, most_so_far=most_so_far, is_whole=is_whole, completion_edges=completion_edges)
        )
        self.program.add_constraints(
            self.starts_in_interval(len(self.item_starts) - 1), lower=0.0, upper=most_in_interval
        )

    def _add_starts_without_add_on(self) -> dict[int, VariableBlock]:
        """Add what `starts_without_add_on` holds: for each unit that a host of an add-on among the items trains and
        that needs no tech lab, a variable for each interval of `add_on_hosts_apart`, whole where the item's starts
        are, between none and the most the interval takes."""
        items = self.inputs.items
        apart_count = int(np.count_nonzero(self.add_on_hosts_apart))
        hosts = frozenset[UnitTypeId]().union(*(item.producers for item in items if item.kind is ProductionKind.ADD_ON))
        starts_without_add_on: dict[int, VariableBlock] = {}
        if not apart_count:
            return starts_without_add_on

        for index, item in enumerate(items):
            if item.kind is ProductionKind.TRAIN and not item.needs_tech_lab and item.producers & hosts:
                starts = self.item_starts[index]
                most_in_interval = np.diff(starts.most_so_far, prepend=0.0)[:apart_count]
                starts_without_add_on[index] = self.program.add_variables(
                    apart_count, upper=most_in_interval, integral=starts.is_whole[:apart_count]
                )
        return starts_without_add_on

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
            WorkerTier(
                variables=self.program.add_variables(self.interval_count),
                workers_per_resource=workers_per_resource,
                income_per_worker_second=rate,
            )
            for workers_per_resource, rate in rate_tiers(rates)
        )

    def mineral_fields_of_the_state(self) -> FloatArray:
        """The state's mineral fields there are in each interval: one that runs out within an interval counts for the
        fraction of it before. A field runs out once what the state says it has left is mined at the economy's
        `minerals_per_full_field_second` from the plan's start, and never if the state does not say."""
        state = self.inputs.state
        mined_per_second = self.inputs.economy.minerals_per_full_field_second
        if state.mineral_field_contents is None or mined_per_second <= 0:
            return np.full(self.interval_count, float(state.mineral_fields))

        runs_out_after = np.asarray(state.mineral_field_contents, dtype=float) / mined_per_second
        seconds_there = runs_out_after[None, :] - self.edge_seconds[:-1][:, None]
        return np.clip(seconds_there / self.interval_seconds[:, None], 0.0, 1.0).sum(axis=1)

    def working_in(self, tiers: Sequence[WorkerTier]) -> RowExpression:
        """The workers working in `tiers` in each interval."""
        working = RowExpression(self.interval_count)
        for tier in tiers:
            working.add_coefficients(tier.variables, np.eye(self.interval_count))
        return working

    def mineral_income_per_second(self, mule_income_per_second: RowExpression) -> RowExpression:
        """The minerals that come in a second in each interval: what the miners bring in, and
        `mule_income_per_second`, what the orbital commands' MULEs mine."""
        mineral_income = self._income_of(self.workers.mining, self.workers.started_mining)
        mineral_income.add_expression(mule_income_per_second)
        return mineral_income

    def vespene_income_per_second(self) -> RowExpression:
        """The vespene that comes in a second in each interval: what the collectors bring in."""
        return self._income_of(self.workers.collecting, self.workers.started_collecting)

    def _income_of(self, tiers: Sequence[WorkerTier], started: Sequence[VariableBlock]) -> RowExpression:
        """What the workers in `tiers` bring in a second in each interval, less what those `started` in a tier do not
        yet: nothing for the economy's `initial_harvest_delay` from the start of the interval they start in."""
        income = RowExpression(self.interval_count)
        for tier in tiers:
            income.add_coefficients(tier.variables, np.eye(self.interval_count) * tier.income_per_worker_second)
        for tier, started_in_tier in zip(tiers, started, strict=False):
            income.add_coefficients(
                started_in_tier, -tier.income_per_worker_second * self._initial_harvest_delay_fractions()
            )
        return income

    def _initial_harvest_delay_fractions(self) -> FloatArray:
        """The fraction of each interval, by row, within the economy's `initial_harvest_delay` of each interval's start,
        by column: what a worker that starts work at that start loses of it."""
        started_at = self.edge_seconds[:-1][None, :]
        overlap_start = np.maximum(started_at, self.edge_seconds[:-1][:, None])
        delay = self.inputs.economy.initial_harvest_delay.seconds
        overlap_end = np.minimum(started_at + delay, self.edge_seconds[1:][:, None])
        return np.maximum(overlap_end - overlap_start, 0.0) / self.interval_seconds[:, None]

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
            geysers_of_cancellable_refineries = sum(
                unit_under_way.unit_type is UnitTypeId.REFINERY and unit_under_way.is_cancellable
                for unit_under_way in self.units_under_way
            )
            most = float(state.free_geysers + geysers_coming + geysers_of_cancellable_refineries)
        elif item.morphed_from is not None:
            command_centers_under_way = sum(
                build.unit_type is UnitTypeId.COMMAND_CENTER for build in state.worker_builds
            )
            townhalls_coming = len(planned_expansions) + command_centers_under_way
            most = float(state.units.get(item.morphed_from, 0) + townhalls_coming)
        elif item.cost.supply > 0:
            most = float(math.floor(Supply.LIMIT / item.cost.supply))
        else:
            # No tighter bound: more than any plan starts of one item in one interval.
            most = 100.0
        return min(most, self.start_limit_of(item))

    def start_limit_of(self, item: ProductionItem) -> float:
        """The most of `item` that start over the plan by the inputs' `start_limits`, infinite with none."""
        return self._start_limits.get(item.product, math.inf)

    def edge_index(self, seconds: FloatArray) -> FloatArray:
        """The index of the first edge at or after each of `seconds`, past the last edge's index if after it."""
        return np.searchsorted(self.edge_seconds, seconds - SECONDS_TOLERANCE, side="left").astype(float)

    def _row_edges(self, *, at_end: bool) -> FloatArray:
        """The index of the edge each interval's row counts at: its start, or its end."""
        return np.arange(self.interval_count, dtype=float) + (1.0 if at_end else 0.0)

    def add_starts_to(self, expression: RowExpression, index: int, per_start_in_interval: FloatArray | float) -> None:
        """Add to `expression` the starts of item `index` in each interval, each times `per_start_in_interval`: a matrix
        of a row to each of the expression's rows and a column to each interval, or one number for every one of them.
        They are those its `item_starts` hold and those `starts_without_add_on` holds of it."""
        per_start = np.broadcast_to(
            np.asarray(per_start_in_interval, dtype=float), (expression.row_count, self.interval_count)
        )
        self.add_starts_but_those_without_add_on_to(expression, index, per_start)
        if index in self.starts_without_add_on:
            self.add_starts_without_add_on_to(expression, index, per_start)

    def add_starts_but_those_without_add_on_to(
        self, expression: RowExpression, index: int, per_start_in_interval: FloatArray
    ) -> None:
        """Add to `expression` the starts of item `index` that its `item_starts` hold, each times
        `per_start_in_interval`, a matrix of a row to each of the expression's rows and a column to each interval: all
        its starts, but those `starts_without_add_on` holds of it. An interval's starts being those so far less those
        of the interval before, the starts so far by an interval's end take the interval's column less the next
        one's."""
        per_start_so_far = per_start_in_interval.copy()
        per_start_so_far[:, :-1] -= per_start_in_interval[:, 1:]
        expression.add_coefficients(self.item_starts[index].so_far, per_start_so_far)

    def add_starts_without_add_on_to(
        self, expression: RowExpression, index: int, per_start_in_interval: FloatArray
    ) -> None:
        """Add to `expression` the starts of item `index` that `starts_without_add_on` holds, those at a host with no
        add-on in the intervals of `add_on_hosts_apart`, each times `per_start_in_interval`, a matrix of a row to each
        of the expression's rows and a column to each interval."""
        without_add_on = self.starts_without_add_on[index]
        expression.add_coefficients(without_add_on, per_start_in_interval[:, : without_add_on.size])

    def refunds_in_interval(self, *, is_minerals: bool) -> RowExpression:
        """The minerals, or the vespene, that come back in each interval for the units under way that the plan cancels:
        all in the first, as the plan starts."""
        refunds = RowExpression(self.interval_count)
        for unit_under_way in self.units_under_way:
            refund = unit_under_way.item.cancel_refund
            in_first_interval = np.zeros(self.interval_count)
            in_first_interval[0] = refund.minerals if is_minerals else refund.vespene
            unit_under_way.add_amount_to(refunds, if_kept=0.0, if_cancelled=in_first_interval)
        return refunds

    def started_so_far(self, index: int) -> RowExpression:
        """The starts of item `index` in each interval and the intervals before."""
        started = RowExpression(self.interval_count)
        self.add_starts_to(started, index, np.tri(self.interval_count))
        return started

    def starts_in_interval(self, index: int) -> RowExpression:
        """The starts of item `index` in each interval."""
        starts = RowExpression(self.interval_count)
        self.add_starts_to(starts, index, np.eye(self.interval_count))
        return starts

    def starts_over_the_plan(self, index: int) -> RowExpression:
        """One row: the starts of item `index` over the whole plan."""
        starts = RowExpression(1)
        self.add_starts_to(starts, index, 1.0)
        return starts

    def starts_done(self, index: int, *, at_end: bool, later_by: float = 0.0) -> RowExpression:
        """The starts of item `index` done by each interval's start, or its end; with `later_by`, those done that many
        seconds before."""
        rows = self._row_edges(at_end=at_end)
        completion_edges = (
            self.item_starts[index].completion_edges
            if not later_by
            else self.edge_index(self.edge_seconds[:-1] + self.inputs.items[index].build_seconds + later_by)
        )
        is_done = (completion_edges[None, :] <= rows[:, None]).astype(float)
        done = RowExpression(len(rows))
        self.add_starts_to(done, index, is_done)
        return done

    def done_by(self, seconds: float, *, at_end: bool) -> FloatArray:
        """For each interval's start, or its end, whether something done after `seconds` is done."""
        return (self.edge_index(np.array([seconds]))[0] <= self._row_edges(at_end=at_end)).astype(float)

    def count_alive(self, unit_type: UnitTypeId, *, at_end: bool) -> RowExpression:
        """The units of `unit_type` alive at each interval's start, or its end: those alive now, those in production
        that the plan keeps and those the plan starts, less those morphed into another type."""
        inputs = self.inputs
        rows = self._row_edges(at_end=at_end)
        count = RowExpression(len(rows))
        count.constant = np.full(len(rows), float(inputs.state.units.get(unit_type, 0)))
        for unit_under_way in self.units_under_way:
            is_done = self.done_by(unit_under_way.done_after_seconds, at_end=at_end)
            if unit_under_way.unit_type is unit_type:
                unit_under_way.add_amount_to(count, if_kept=is_done)
            elif unit_under_way.item.morphed_from is unit_type:
                unit_under_way.add_amount_to(count, if_kept=-is_done)
        for index, item in enumerate(inputs.items):
            if item.unit_type is unit_type:
                count.add_expression(self.starts_done(index, at_end=at_end))
            elif item.morphed_from is unit_type:
                count.add_expression(self.starts_done(index, at_end=at_end), -1.0)
        return count

    def made_since_start(self, unit_type: UnitTypeId) -> RowExpression:
        """The units of `unit_type` done since the plan's start by each interval's start, from production that the plan
        keeps or from the plan."""
        made = RowExpression(self.interval_count)
        for unit_under_way in self.units_under_way:
            if unit_under_way.unit_type is unit_type:
                is_done = self.done_by(unit_under_way.done_after_seconds, at_end=False)
                unit_under_way.add_amount_to(made, if_kept=is_done)
        if (index := self.item_index_by_unit_type.get(unit_type)) is not None:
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
        elif (index := self.item_index_by_upgrade.get(upgrade)) is not None:
            done.add_expression(self.starts_done(index, at_end=at_end))
        return done

    def busy_seconds(self, index: int, *, before: float = 0.0, after: float = 0.0) -> FloatArray:
        """The seconds of each interval, by row, that one start of item `index` in each interval, by column, keeps busy:
        from `before` seconds ahead of the start to `after` seconds past its end, less the overrun ignored of a whole
        start."""
        busy_from = self.edge_seconds[:-1][None, :] - before
        busy_until = self.edge_seconds[:-1][None, :] + self.inputs.items[index].build_seconds + after
        overlap_start = np.maximum(busy_from, self.edge_seconds[:-1][:, None])
        overlap_end = np.minimum(busy_until, self.edge_seconds[1:][:, None])
        busy = np.maximum(overlap_end - overlap_start, 0.0)
        began_before = self.edge_seconds[:-1][:, None] > busy_from + SECONDS_TOLERANCE
        is_whole = self.item_starts[index].is_whole[None, :]
        return np.where(
            self._is_overrun_ignored(busy, self.interval_seconds[:, None], began_before) & is_whole, 0.0, busy
        )

    def busy_seconds_until(self, end_seconds: float, *, start_seconds: float = 0.0) -> FloatArray:
        """The seconds of each interval within `start_seconds` to `end_seconds` from the plan's start, less the overrun
        ignored. What is busy from the plan's start began before it."""
        overlap_start = np.maximum(self.edge_seconds[:-1], start_seconds)
        busy = np.maximum(np.minimum(self.edge_seconds[1:], end_seconds) - overlap_start, 0.0)
        began_before = (self.edge_seconds[:-1] > start_seconds + SECONDS_TOLERANCE) | (
            start_seconds <= SECONDS_TOLERANCE
        )
        return np.where(self._is_overrun_ignored(busy, self.interval_seconds, began_before), 0.0, busy)

    def _is_overrun_ignored(self, busy: FloatArray, interval_seconds: FloatArray, began_before: BoolArray) -> BoolArray:
        """Whether the `busy` seconds of each interval, `interval_seconds` long, are an overrun to ignore: of what
        `began_before` the interval and ends in it, less than the inputs' `max_ignored_overrun_fraction` of the
        interval."""
        most_ignored = self.inputs.max_ignored_overrun_fraction * interval_seconds - SECONDS_TOLERANCE
        return began_before & (busy > SECONDS_TOLERANCE) & (busy < most_ignored)

    def shorter_than_every_build_and_whole(self, indices: Sequence[int]) -> BoolArray:
        """Whether each interval is no longer than every build of the items `indices`, and their starts in it are whole:
        where a build under way keeps its producer from a start in the interval, as a start sits on the interval's
        start."""
        shortest = min(self.inputs.items[index].build_seconds for index in indices)
        is_whole = np.logical_and.reduce([self.item_starts[index].is_whole for index in indices])
        return (self.interval_seconds <= shortest + SECONDS_TOLERANCE) & is_whole
