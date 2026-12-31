"""The constraints of one plan's program: what the game's rules hold its variables to."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._milp import BoolArray, FloatArray, RowExpression, VariableBlock
from sc2nachos.extensions.planner._production_kind import ProductionKind
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.state import Supply
from sc2nachos.units import UnitType

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._mule_income import MuleIncome
    from sc2nachos.extensions.planner._plan_inputs import PlannedExpansion
    from sc2nachos.extensions.planner._plan_variables import PlanVariables, UnitUnderWay, WorkerTier


@final
class PlanConstraints:
    """The constraints of one plan's program, that of `variables`: what the game's rules hold them to, and the
    variables of `mule_income`, the scans kept."""

    __slots__ = ("_mule_income", "_variables", "base_resources")

    base_resources: Mapping[UnitTypeId, RowExpression]
    """How many of each of `BASE_RESOURCE_TYPES` the bot's bases have in each interval, once `add_to_program` has run.
    The mineral fields are the state's until each runs out, and those of a townhall done since the plan's start once
    workers have walked there. The geysers are those with a refinery, done or not, and those free for one."""

    def __init__(self, variables: PlanVariables, mule_income: MuleIncome) -> None:
        self._variables = variables
        self._mule_income = mule_income

    def add_to_program(self) -> None:
        """Add to the variables' program every constraint the game's rules hold them to: what starts is paid for,
        workers mine, collect or build, supply is there for what takes it, a producer makes one thing at a time, an
        add-on has its host and a morph its townhall, nothing starts before what it needs, and each scan the economy
        keeps is kept as soon as an orbital command has the energy. And one the bot asks for, which the game does not:
        a plan that cancels a structure starts none of its type for the inputs' `cancel_restart_delay_seconds`."""
        self._constrain_resources()
        self._constrain_workers()
        self._constrain_supply()
        self._constrain_producers()
        self._constrain_counts()
        self._constrain_prerequisites()
        self._constrain_scans_kept()
        self._constrain_restarts_after_cancels()

    def _constrain_restarts_after_cancels(self) -> None:
        """Hold a plan that cancels a structure from starting one of the structure's type in the intervals that start
        within the inputs' `cancel_restart_delay_seconds`. One row to each structure the plan may cancel: the starts
        of its type by the last of those intervals are at most what they could be anyway if the structure is kept, and
        none if it is cancelled. No row with no delay, or for a type that the plan does not make or that cannot start
        that soon."""
        variables = self._variables
        delay = variables.inputs.cancel_restart_delay_seconds
        intervals_within_the_delay = int(np.count_nonzero(variables.edge_seconds[:-1] < delay - SECONDS_TOLERANCE))
        if not intervals_within_the_delay:
            return

        last_interval = intervals_within_the_delay - 1
        for unit_under_way in variables.units_under_way:
            if not unit_under_way.is_cancellable:
                continue

            item_index = variables.item_index_by_unit_type.get(unit_under_way.unit_type)
            if item_index is None:
                continue

            starts = variables.item_starts[item_index]
            most_started = float(starts.most_so_far[last_interval])
            if not most_started:
                continue

            started = RowExpression(1)
            started.add_coefficients(starts.so_far, np.eye(1, variables.interval_count, k=last_interval))
            unit_under_way.add_amount_to(started, if_kept=0.0, if_cancelled=most_started)
            variables.program.add_constraints(started, upper=most_started)

    def _constrain_at_most(
        self, used: RowExpression, available: RowExpression, *, most_used: float | None = None
    ) -> None:
        """Hold `used` at or below `available` in each row. Where the state already uses more than is available, the
        row only stops the plan from using more than it adds. With `most_used`, the most `used` can come to, such a row
        is stricter: nothing more is used in it until `used` is at or below `available` there, at the cost of a whole
        variable for the row."""
        variables = self._variables
        excess = RowExpression(used.row_count)
        excess.add_expression(used)
        excess.add_expression(available, -1.0)
        shortfall = np.maximum(excess.constant, 0.0)
        limit = np.maximum(-excess.constant, 0.0)
        excess.constant = np.zeros(used.row_count)
        is_short = shortfall > 0.0
        if most_used is not None and is_short.any():
            shortfall_made_up = variables.program.add_variables(int(is_short.sum()), upper=1.0, integral=True)
            excess.add_coefficients(shortfall_made_up, np.diag(shortfall)[:, is_short])
            more_used = used.selected_rows(is_short)
            most_more_used = np.maximum(most_used - more_used.constant, 0.0)
            more_used.constant = np.zeros(more_used.row_count)
            more_used.add_coefficients(shortfall_made_up, -np.diag(most_more_used))
            variables.program.add_constraints(more_used, upper=0.0)
        variables.program.add_constraints(excess, upper=limit)

    def _constrain_resources(self) -> None:
        """Each interval's stock of minerals and vespene: the stock before, plus what was mined and what came back for
        what the plan cancels, less what started; and what starts paid from the stock at the interval's start, what
        came back and the spendable fraction of the interval's income."""
        variables = self._variables
        spendable_seconds = variables.inputs.spendable_income_fraction * variables.interval_seconds
        intervals = variables.interval_count
        mineral_income = variables.mineral_income_per_second(self._mule_income.per_second)
        for stock, income, is_minerals in (
            (variables.stocks.minerals, mineral_income, True),
            (variables.stocks.vespene, variables.vespene_income_per_second(), False),
        ):
            spent = RowExpression(intervals)
            for index, item in enumerate(variables.inputs.items):
                if cost := item.cost.minerals if is_minerals else item.cost.vespene:
                    spent.add_expression(variables.starts_in_interval(index), cost)
            flow = RowExpression(intervals)
            flow.add_coefficients(stock, np.eye(intervals, intervals + 1, k=1) - np.eye(intervals, intervals + 1))
            flow.add_expression(income, -variables.interval_seconds)
            flow.add_expression(spent)
            refunds = variables.refunds_in_interval(is_minerals=is_minerals)
            flow.add_expression(refunds, -1.0)
            variables.program.add_constraints(flow, lower=0.0, upper=0.0)
            paid = RowExpression(intervals)
            paid.add_coefficients(stock, np.eye(intervals, intervals + 1))
            paid.add_expression(income, spendable_seconds)
            paid.add_expression(refunds)
            paid.add_expression(spent, -1.0)
            variables.program.add_constraints(paid, lower=0.0)

    def _constrain_scans_kept(self) -> None:
        """Hold the scans kept by each moment at the fewer of the economy's `scans_kept` and the times an orbital
        command has had the energy of one by then: no more than those times, and no fewer unless all are kept, which
        they are only with as many kept as the economy says."""
        variables = self._variables
        scans_kept = self._mule_income.scans_kept
        if scans_kept is None:
            return

        most_kept = float(variables.inputs.economy.scans_kept)
        one_a_moment = np.eye(scans_kept.so_far.size)
        program = variables.program
        not_kept = RowExpression(scans_kept.so_far.size)
        not_kept.add_expression(scans_kept.scan_chances_so_far)
        not_kept.add_coefficients(scans_kept.so_far, -one_a_moment)
        program.add_constraints(not_kept, lower=0.0)
        most_not_kept = np.maximum(scans_kept.most_scan_chances_so_far - most_kept, 0.0)
        not_kept.add_coefficients(scans_kept.are_all_kept, -np.diag(most_not_kept))
        program.add_constraints(not_kept, upper=0.0)
        kept_if_all_are = RowExpression(scans_kept.so_far.size)
        kept_if_all_are.add_coefficients(scans_kept.so_far, one_a_moment)
        kept_if_all_are.add_coefficients(scans_kept.are_all_kept, -most_kept * one_a_moment)
        program.add_constraints(kept_if_all_are, lower=0.0)

    def _constrain_workers(self) -> None:
        """Miners, collectors and each builder's share of an interval at most the SCVs alive at its start; with no
        walks, the builders counted whole where an interval is shorter than every build; and the workers that start to
        mine or to collect held at what the miners and collectors rise by. The builder of a structure the plan cancels
        is away for its walk back alone."""
        variables = self._variables
        walks = variables.builder_walks
        intervals = variables.interval_count
        working = variables.working_in((*variables.workers.mining, *variables.workers.collecting))
        builders = RowExpression(intervals)
        built = [(index, item) for index, item in enumerate(variables.inputs.items) if item.is_built_by_worker]
        for index, item in built:
            walk_there = walks.seconds_there(item.unit_type)
            away_after = walks.seconds_away_after(item.unit_type)
            busy_fraction = (
                variables.busy_seconds(index, before=walk_there, after=away_after) / variables.interval_seconds[:, None]
            )
            variables.add_starts_to(builders, index, busy_fraction)
        busy_seconds_of_builders = self._busy_seconds_of_builders_under_way()
        for unit_under_way, if_kept, if_cancelled in busy_seconds_of_builders:
            unit_under_way.add_amount_to(
                builders,
                if_kept=if_kept / variables.interval_seconds,
                if_cancelled=if_cancelled / variables.interval_seconds,
            )
        self._constrain_work_starts()
        workers = variables.count_alive(UnitTypeId.SCV, at_end=False)
        working_or_building = RowExpression(intervals)
        working_or_building.add_expression(working)
        working_or_building.add_expression(builders)
        self._constrain_at_most(working_or_building, workers)
        if not built or any(walks.seconds_there(item.unit_type) for _, item in built):
            return

        short_and_whole = variables.shorter_than_every_build_and_whole([index for index, _ in built])
        builders_whole = RowExpression(intervals)
        builders_whole.add_expression(working)
        for index, _ in built:
            is_busy = (variables.busy_seconds(index) > SECONDS_TOLERANCE).astype(float)
            variables.add_starts_to(builders_whole, index, is_busy)
        for unit_under_way, if_kept, if_cancelled in busy_seconds_of_builders:
            unit_under_way.add_amount_to(
                builders_whole,
                if_kept=(if_kept > SECONDS_TOLERANCE).astype(float),
                if_cancelled=(if_cancelled > SECONDS_TOLERANCE).astype(float),
            )
        self._constrain_at_most(builders_whole.selected_rows(short_and_whole), workers.selected_rows(short_and_whole))

    def _busy_seconds_of_builders_under_way(self) -> list[tuple[UnitUnderWay, FloatArray, FloatArray]]:
        """Each structure under way that a worker builds, with the seconds of each interval its builder is away if the
        plan keeps it and if the plan cancels it: until the structure is done and the worker has walked back, or for
        the walk back alone, each less the economy's `initial_harvest_delay`, which the worker pays as it starts
        work."""
        variables = self._variables
        busy_seconds_of_builders: list[tuple[UnitUnderWay, FloatArray, FloatArray]] = []
        for unit_under_way in variables.units_under_way:
            if unit_under_way.worker_build is None:
                continue

            away_after = variables.builder_walks.seconds_away_after(unit_under_way.unit_type)
            if_kept = variables.busy_seconds_until(unit_under_way.done_after_seconds + away_after)
            if_cancelled = variables.busy_seconds_until(away_after)
            busy_seconds_of_builders.append((unit_under_way, if_kept, if_cancelled))
        return busy_seconds_of_builders

    def _constrain_work_starts(self) -> None:
        """Hold the workers that start to mine or to collect in each interval at no fewer than those of each tier rise
        by: over those of the interval before, or over those of the state, where every SCV mines that neither collects
        nor builds nor is among the state's `idle_workers`. A builder back from its structure is one of them,
        at minerals or vespene alike, and so is the builder of a structure the plan cancels."""
        variables = self._variables
        if not variables.workers.started_mining and not variables.workers.started_collecting:
            return

        state = variables.inputs.state
        collecting_now = float(state.vespene_collectors)
        building_now = len(state.worker_builds)
        not_mining_now = collecting_now + building_now + state.idle_workers
        mining_now = max(state.units.get(UnitTypeId.SCV, 0) - not_mining_now, 0.0)
        self._hold_starts_at_rises(
            variables.workers.collecting,
            variables.workers.started_collecting,
            working_now=collecting_now,
            resource_count=state.gas_buildings_with_vespene,
        )
        self._hold_starts_at_rises(
            variables.workers.mining,
            variables.workers.started_mining,
            working_now=mining_now,
            resource_count=state.mineral_fields,
        )

    def _hold_starts_at_rises(
        self,
        tiers: Sequence[WorkerTier],
        started: Sequence[VariableBlock],
        *,
        working_now: float,
        resource_count: int,
    ) -> None:
        """Hold the workers `started` in each of `tiers` in each interval at no fewer than the tier rises by, from the
        `working_now` in them, as many in each tier as the `resource_count` fields or refineries now take, the better
        tiers first."""
        variables = self._variables
        intervals = variables.interval_count
        risen_by = np.eye(intervals) - np.eye(intervals, k=-1)
        for tier, started_in_tier in zip(tiers, started, strict=True):
            in_tier_now = min(working_now, float(tier.workers_per_resource * resource_count))
            working_now -= in_tier_now
            risen = RowExpression(intervals)
            risen.add_coefficients(tier.variables, risen_by)
            risen.add_coefficients(started_in_tier, -np.eye(intervals))
            risen.constant[0] = -in_tier_now
            variables.program.add_constraints(risen, upper=0.0)

    def _constrain_supply(self) -> None:
        """The supply taken at most the cap and the game's limit at each interval's start: taken as a unit starts, and
        the cap raised as a supply depot or a command center is done. From a state with more supply taken than its cap,
        nothing that takes supply starts until the cap is at least what is taken with it."""
        variables = self._variables
        inputs = variables.inputs
        intervals = variables.interval_count
        used = RowExpression(intervals)
        used.constant += inputs.state.supply_used
        cap = RowExpression(intervals)
        cap.constant += inputs.state.supply_cap
        for index, item in enumerate(inputs.items):
            if item.cost.supply:
                used.add_expression(variables.started_so_far(index), item.cost.supply)
            if item.supply_provided:
                cap.add_expression(variables.starts_done(index, at_end=False), item.supply_provided)
        for unit_under_way in variables.units_under_way:
            if provided := unit_under_way.item.supply_provided:
                is_done = variables.done_by(unit_under_way.done_after_seconds, at_end=False)
                unit_under_way.add_amount_to(cap, if_kept=provided * is_done)
        self._constrain_at_most(used, cap, most_used=Supply.LIMIT)
        limit = RowExpression(intervals)
        limit.constant += Supply.LIMIT
        self._constrain_at_most(used, limit)

    def _constrain_producers(self) -> None:
        """For each set of producers an item takes, what its items and every item taking fewer of them keep busy at most
        what those producers can make, and their tech labs for the items that need one. Where the plan tells a host
        with an add-on from one with none, each of the two has its own such rule in place of the one for all, which the
        two add up to. They do not where the state has more add-ons than hosts, a tech lab whose barracks fell: there
        the one for all stays, or the add-on left over would train by itself."""
        items = self._variables.inputs.items
        units = self._variables.inputs.state.units
        model = self._variables.inputs.model
        every_interval = np.ones(self._variables.interval_count, dtype=bool)
        producer_sets = {item.producers for item in items if not item.is_built_by_worker}
        for producers in sorted(producer_sets, key=sorted):
            members = [
                index for index, item in enumerate(items) if not item.is_built_by_worker and item.producers <= producers
            ]
            hosts_apart = self._constrain_hosts_with_and_without_add_on(producers, members)
            add_ons = sum(units.get(add_on, 0) for producer in producers for add_on in model.add_ons_of(producer))
            has_add_on_with_no_host = add_ons > sum(units.get(producer, 0) for producer in producers)
            intervals_of_all_hosts_together = every_interval if has_add_on_with_no_host else ~hosts_apart
            self._constrain_producer_time(
                producers, members, on_tech_labs=False, in_intervals=intervals_of_all_hosts_together
            )
            if needing_tech_lab := [index for index in members if items[index].needs_tech_lab]:
                self._constrain_producer_time(
                    producers, needing_tech_lab, on_tech_labs=True, in_intervals=every_interval
                )

    def _constrain_producer_time(
        self, producers: frozenset[UnitTypeId], members: list[int], *, on_tech_labs: bool, in_intervals: BoolArray
    ) -> None:
        """In each of `in_intervals`, the seconds the `members` and what is made now keep `producers` busy, or their
        tech labs, at most the seconds those can make, a reactor making a second; and where an interval is shorter than
        every member's build, the builds under way at most how many make them."""
        variables = self._variables
        model = variables.inputs.model
        intervals = variables.interval_count
        capacity = RowExpression(intervals)
        for producer in sorted(producers):
            add_on = model.tech_lab_of(producer) if on_tech_labs else model.reactor_of(producer)
            types_adding_capacity = [add_on] if on_tech_labs else [producer, add_on]
            for unit_type in types_adding_capacity:
                if unit_type is not None:
                    capacity.add_expression(variables.count_alive(unit_type, at_end=False))
        producer_activities = [
            producer_activity
            for producer_activity in variables.inputs.state.producer_activities
            if producer_activity.producer_type in producers and (producer_activity.needs_tech_lab or not on_tech_labs)
        ]
        busy = RowExpression(intervals)
        running = RowExpression(intervals)
        for index in members:
            busy_seconds = variables.busy_seconds(index)
            variables.add_starts_to(busy, index, busy_seconds)
            variables.add_starts_to(running, index, (busy_seconds > SECONDS_TOLERANCE).astype(float))
        for producer_activity in producer_activities:
            seconds = variables.busy_seconds_until(
                producer_activity.time_left.seconds, start_seconds=producer_activity.time_until_start.seconds
            )
            busy.constant += seconds
            running.constant += seconds > SECONDS_TOLERANCE
        self._constrain_busy_at_most_capacity(busy, running, capacity, members, in_intervals=in_intervals)

    def _constrain_hosts_with_and_without_add_on(
        self, producers: frozenset[UnitTypeId], members: list[int]
    ) -> BoolArray:
        """Where the plan tells a host with an add-on from one with none, hold each of the two to what it can make, and
        return the intervals that is done in: those of the variables' `add_on_hosts_apart`, or none where no member is
        a unit a host makes either way.

        A host with no add-on makes one thing at a time (in game): such a unit started there, or its add-on, which it
        builds while it has none. The hosts with an add-on make a unit for each tech lab and two for each reactor: those
        that need a tech lab, and the others started there. So a plan starts no add-on on a host that is training, which
        the one rule for all hosts allows wherever another host is free. An add-on whose host has flown off still counts
        as its host's."""
        variables = self._variables
        model = variables.inputs.model
        intervals = variables.interval_count
        hosts_apart = variables.add_on_hosts_apart
        if not any(index in variables.starts_without_add_on for index in members):
            return np.zeros(intervals, dtype=bool)

        hosts_without_add_on = RowExpression(intervals)
        units_made_at_once_with_add_on = RowExpression(intervals)
        for producer in sorted(producers):
            hosts_without_add_on.add_expression(variables.count_alive(producer, at_end=False))
            for add_on, units_made_at_once in ((model.tech_lab_of(producer), 1.0), (model.reactor_of(producer), 2.0)):
                if add_on is not None:
                    add_ons_done = variables.count_alive(add_on, at_end=False)
                    hosts_without_add_on.add_expression(add_ons_done, -1.0)
                    units_made_at_once_with_add_on.add_expression(add_ons_done, units_made_at_once)
        for with_add_on, capacity in ((False, hosts_without_add_on), (True, units_made_at_once_with_add_on)):
            busy, running = self._build_busy_expressions_of_hosts(producers, members, with_add_on=with_add_on)
            self._constrain_busy_at_most_capacity(busy, running, capacity, members, in_intervals=hosts_apart)
        return hosts_apart

    def _build_busy_expressions_of_hosts(
        self, producers: frozenset[UnitTypeId], members: list[int], *, with_add_on: bool
    ) -> tuple[RowExpression, RowExpression]:
        """The seconds of each interval that the `members` and what is made now keep busy the `producers` that have an
        add-on, or those that have none, and how many builds are under way at them in it.

        At those with none are the add-ons and, of each unit a host makes either way, the starts the variables'
        `starts_without_add_on` hold. At those with one is every other start of a unit. What the state has in
        production is at one with an add-on if it needs a tech lab or its `producer_has_add_on` says so."""
        variables = self._variables
        inputs = variables.inputs
        busy = RowExpression(variables.interval_count)
        running = RowExpression(variables.interval_count)
        for index in members:
            busy_seconds = variables.busy_seconds(index)
            is_running = (busy_seconds > SECONDS_TOLERANCE).astype(float)
            is_add_on = inputs.items[index].kind is ProductionKind.ADD_ON
            if is_add_on != with_add_on:
                variables.add_starts_but_those_without_add_on_to(busy, index, busy_seconds)
                variables.add_starts_but_those_without_add_on_to(running, index, is_running)
            elif index in variables.starts_without_add_on:
                variables.add_starts_without_add_on_to(busy, index, busy_seconds)
                variables.add_starts_without_add_on_to(running, index, is_running)
        for producer_activity in inputs.state.producer_activities:
            is_with_add_on = producer_activity.needs_tech_lab or producer_activity.producer_has_add_on
            if producer_activity.producer_type in producers and is_with_add_on == with_add_on:
                seconds = variables.busy_seconds_until(
                    producer_activity.time_left.seconds, start_seconds=producer_activity.time_until_start.seconds
                )
                busy.constant += seconds
                running.constant += seconds > SECONDS_TOLERANCE
        return busy, running

    def _constrain_busy_at_most_capacity(
        self,
        busy: RowExpression,
        running: RowExpression,
        capacity: RowExpression,
        members: list[int],
        *,
        in_intervals: BoolArray,
    ) -> None:
        """In each of `in_intervals`, hold the `busy` seconds at most the seconds `capacity` producers can make in it;
        and where the interval is shorter than every build of the items `members` and their starts in it are whole,
        the builds `running` at most `capacity`."""
        variables = self._variables
        seconds_of_capacity = RowExpression(variables.interval_count)
        seconds_of_capacity.add_expression(capacity, variables.interval_seconds)
        short_and_whole = variables.shorter_than_every_build_and_whole(members) & in_intervals
        if in_intervals.all():
            self._constrain_at_most(busy, seconds_of_capacity)
        elif in_intervals.any():
            self._constrain_at_most(busy.selected_rows(in_intervals), seconds_of_capacity.selected_rows(in_intervals))
        if short_and_whole.any():
            self._constrain_at_most(running.selected_rows(short_and_whole), capacity.selected_rows(short_and_whole))

    def _constrain_counts(self) -> None:
        """What the game's counts bound: workers at the fields and refineries there are, the state's fields until each
        runs out, each tier its share of each, an add-on a host, a morph a townhall, an item its limit of starts, a
        refinery a geyser, and an upgrade once. A refinery the plan cancels leaves its geyser free from the plan's
        start."""
        variables = self._variables
        inputs = variables.inputs
        intervals = variables.interval_count
        fields, geysers = self._fields_and_geysers_of_planned_expansions()
        fields.constant += variables.mineral_fields_of_the_state()
        self.base_resources = {
            UnitTypeId.MINERAL_FIELD: fields,
            UnitTypeId.VESPENE_GEYSER: self._geysers_with_and_without_refinery(geysers),
        }
        refineries = variables.made_since_start(UnitTypeId.REFINERY)
        refineries.constant += inputs.state.gas_buildings_with_vespene
        workers_and_resources = ((variables.workers.mining, fields), (variables.workers.collecting, refineries))
        for tiers, resource_counts in workers_and_resources:
            for tier in tiers:
                working = RowExpression(intervals)
                working.add_coefficients(tier.variables, np.eye(intervals))
                most_working = RowExpression(intervals)
                most_working.add_expression(resource_counts, tier.workers_per_resource)
                self._constrain_at_most(working, most_working)
        self._constrain_add_ons_and_morphs()
        for index, item in enumerate(inputs.items):
            limit = variables.start_limit_of(item)
            if math.isfinite(limit):
                variables.program.add_constraints(variables.starts_over_the_plan(index), upper=limit)
        if (command_center := variables.item_index_by_unit_type.get(UnitTypeId.COMMAND_CENTER)) is not None:
            variables.program.add_constraints(
                variables.starts_over_the_plan(command_center), upper=float(len(inputs.planned_expansions))
            )
        if (refinery := variables.item_index_by_unit_type.get(UnitTypeId.REFINERY)) is not None:
            geysers.constant += inputs.state.free_geysers
            for unit_under_way in variables.units_under_way:
                if unit_under_way.unit_type is UnitTypeId.REFINERY:
                    unit_under_way.add_amount_to(geysers, if_kept=0.0, if_cancelled=1.0)
            self._constrain_at_most(variables.started_so_far(refinery), geysers)
        for index, item in enumerate(inputs.items):
            if item.upgrade is not None:
                variables.program.add_constraints(variables.starts_over_the_plan(index), upper=1.0)

    def _geysers_with_and_without_refinery(self, geysers_of_new_bases: RowExpression) -> RowExpression:
        """The state's geysers and `geysers_of_new_bases`, with a refinery or without. A refinery the plan starts or
        cancels changes nothing in it."""
        geysers = RowExpression(self._variables.interval_count)
        geysers.add_expression(geysers_of_new_bases)
        geysers.constant += self._variables.geysers_of_the_state()
        return geysers

    def _fields_and_geysers_of_planned_expansions(self) -> tuple[RowExpression, RowExpression]:
        """The mineral fields and the geysers that the townhalls done since the plan's start bring by each interval's
        start. One in production that the plan keeps brings what the state says of it, from when it is done. Of those
        the plan starts, the first done brings the first planned expansion's, and so on. A townhall's fields count only
        from the economy's `new_base_walk_time` after it is done: of expansions that bring different fields, the fewest
        any brings.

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
            fields_added = build.mineral_fields_added * variables.done_by(done_after + walk, at_end=False)
            unit_under_way.add_amount_to(fields, if_kept=fields_added)
            geysers_added = build.geysers_added * variables.done_by(done_after, at_end=False)
            unit_under_way.add_amount_to(geysers, if_kept=geysers_added)
        command_center = variables.item_index_by_unit_type.get(UnitTypeId.COMMAND_CENTER)
        if command_center is None:
            return fields, geysers

        done = variables.starts_done(command_center, at_end=False)
        expansions = variables.inputs.planned_expansions
        if expansions and walk > 0:
            walked_to = variables.starts_done(command_center, at_end=False, later_by=walk)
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
        """Add to `fields` and `geysers` what planned expansions that bring different counts bring by each interval's
        start. Each has a variable an interval, how much of it is taken: all of them together as many as `done`, the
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

    def _constrain_add_ons_and_morphs(self) -> None:
        """At most one add-on a host, those standing and those in production counted, and at most one morph a command
        center, those in production counted: of every type that takes the host, the plan's items or not."""
        variables = self._variables
        inputs = variables.inputs
        sources: dict[UnitTypeId, list[int]] = {}
        for index, item in enumerate(inputs.items):
            if item.unit_type in UnitType.AnyAddOn.type_ids:
                for host_type in sorted(item.producers):
                    sources.setdefault(host_type, []).append(index)
            elif item.morphed_from is not None:
                sources.setdefault(item.morphed_from, []).append(index)
        for source, indices in sorted(sources.items()):
            is_host = inputs.items[indices[0]].morphed_from is None
            taking_it = inputs.model.add_ons_of(source) if is_host else inputs.model.types_morphed_from(source)
            started = RowExpression(variables.interval_count)
            for index in indices:
                started.add_expression(variables.started_so_far(index))
            for unit_under_way in variables.units_under_way:
                if unit_under_way.unit_type in taking_it:
                    unit_under_way.add_amount_to(started, if_kept=1.0)
            if is_host:
                started.constant += sum(inputs.state.units.get(add_on, 0) for add_on in taking_it)
            available = variables.made_since_start(source)
            available.constant += inputs.state.units.get(source, 0)
            self._constrain_at_most(started, available)

    def _constrain_prerequisites(self) -> None:
        """No item starts in an interval before the techs and upgrades it needs are done by the interval's start: before
        the unlock fraction of a structure granting each tech, and of each upgrade, is; with one of 0, in the fraction
        that the fractions done of them allow."""
        variables = self._variables
        inputs = variables.inputs
        met: dict[frozenset[UnitTypeId] | UpgradeId, RowExpression] = {}
        for index, item in enumerate(inputs.items):
            needed: list[RowExpression] = []
            for tech in sorted(item.required_techs, key=lambda tech: tech.name):
                granting = inputs.model.types_granting_tech(tech)
                if any(inputs.state.units.get(unit_type, 0) for unit_type in granting):
                    continue
                if granting not in met:
                    granted = RowExpression(variables.interval_count)
                    for unit_type in sorted(granting):
                        granted.add_expression(variables.count_alive(unit_type, at_end=False))
                    counted = [
                        made
                        for made, other in enumerate(inputs.items)
                        if other.unit_type in granting or other.morphed_from in granting
                    ]
                    met[granting] = self._build_unlocked_expression(granted, counted)
                needed.append(met[granting])
            for upgrade in sorted(item.required_upgrades):
                if upgrade in inputs.state.upgrades:
                    continue
                if upgrade not in met:
                    researched = variables.item_index_by_upgrade.get(upgrade)
                    is_under_way = upgrade in inputs.state.upgrade_completions
                    counted = [] if researched is None or is_under_way else [researched]
                    done = variables.upgrade_done(upgrade, at_end=False)
                    met[upgrade] = self._build_unlocked_expression(done, counted)
                needed.append(met[upgrade])
            bound = variables.most_starts_in_an_interval(item)
            for requirement_met in needed:
                available = RowExpression(variables.interval_count)
                available.add_expression(requirement_met, bound)
                self._constrain_at_most(variables.starts_in_interval(index), available)

    def _build_unlocked_expression(self, done: RowExpression, counted: Sequence[int]) -> RowExpression:
        """Whether what `done` counts by each interval's start unlocks what needs it, 0 or 1: 1 only where the unlock
        fraction of one is done. With an unlock fraction of 0 it is `done` itself. `done` counts the starts of the items
        `counted`, and so in whole numbers until a fluid start of one of them can be done: the 0 or 1 is held whole from
        that edge on alone, and `done` returned if there is no such edge."""
        variables = self._variables
        intervals = variables.interval_count
        unlock_fraction = variables.inputs.unlock_fraction
        starts_counted = [variables.item_starts[index] for index in counted]
        fractional_from = min(
            (starts.completion_edges[~starts.is_whole].min(initial=math.inf) for starts in starts_counted),
            default=math.inf,
        )
        if not unlock_fraction or fractional_from >= intervals:
            return done

        unlocked = variables.program.add_variables(
            intervals, upper=1.0, integral=np.arange(intervals) >= fractional_from
        )
        needed = RowExpression(intervals)
        needed.add_coefficients(unlocked, np.eye(intervals) * unlock_fraction)
        self._constrain_at_most(needed, done)
        is_unlocked = RowExpression(intervals)
        is_unlocked.add_coefficients(unlocked, np.eye(intervals))
        return is_unlocked
