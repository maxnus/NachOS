"""What the orbital commands' MULEs mine in one plan, and the scans kept in place of MULEs."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._economy_model import (
    ENERGY_OF_A_NEW_ORBITAL_COMMAND,
    MULE_MINERALS_PER_MINING_SECOND,
    MULE_MINING_SECONDS,
    MULE_SECONDS_ALIVE_PAST_ITS_MINING,
)
from sc2nachos.extensions.planner._milp import BoolArray, FloatArray, RowExpression, VariableBlock
from sc2nachos.extensions.planner._mule_schedule import MuleSchedule
from sc2nachos.extensions.planner._time_grid import SECONDS_TOLERANCE
from sc2nachos.ids import UnitTypeId

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._plan_variables import PlanVariables


@final
@dataclass(frozen=True, slots=True, eq=False, kw_only=True)
class ScansKept:
    """The variables of the scans kept in one plan, one to each moment at which what the plan starts decides how many
    are kept. A moment is a time an orbital command has the energy of a scan to keep."""

    so_far: VariableBlock
    """How many scans are kept by each moment."""
    are_all_kept: VariableBlock
    """Whether as many are kept by each moment as the economy's `scans_kept`: 1 or 0."""
    scan_chances_so_far: RowExpression
    """How many times an orbital command has had the energy of a scan to keep by each moment, each a chance to keep
    one, and each orbital command counted for no more times than the economy's `scans_kept`."""
    most_scan_chances_so_far: FloatArray
    """The most `scan_chances_so_far` can come to at each moment."""


@final
class MuleIncome:
    """The minerals the orbital commands' MULEs mine in one plan, that of the program of `variables`.

    Each orbital command has the energy of a MULE at the times the economy's `MuleSchedule` gives
    (`seconds_until_each_mule`): one that stands, counted from the energy the state says it has, and one
    in production or started by the plan, counted from the 50 energy it has at the edge it is done by. The first of
    those times over all the orbital commands, as many as the economy's `scans_kept`, each keep a scan. At every other
    a MULE is called, which mines for `MULE_MINING_SECONDS`. A MULE the state has alive mines for the time it has left,
    less `MULE_SECONDS_ALIVE_PAST_ITS_MINING`, whatever the economy says.

    Where what the plan starts decides which of the times keep a scan, this adds variables to the program,
    `scans_kept`, which `PlanConstraints` holds to what they mean.
    """

    __slots__ = ("per_second", "scans_kept", "_schedule", "_variables")

    per_second: RowExpression
    """The minerals the MULEs mine a second in each interval."""
    scans_kept: ScansKept | None
    """The variables of the scans kept, or `None` where the plan needs none: with no scan to keep, and where the
    orbital commands of the state keep them all before one the plan starts could."""

    def __init__(self, variables: PlanVariables) -> None:
        self._variables = variables
        self._schedule = MuleSchedule(variables.inputs.economy)
        self.per_second = RowExpression(variables.interval_count)
        self.scans_kept = None
        self._add_income_of_the_mules_alive()
        economy = variables.inputs.economy
        if not economy.mule_energy_fraction:
            return

        self._add_income_with_no_scan_kept()
        if economy.scans_kept:
            self.scans_kept = self._keep_scans()

    def _add_income_of_the_mules_alive(self) -> None:
        """Add to `per_second` what the MULEs the state has alive mine from the plan's start."""
        times_left = self._variables.inputs.state.mule_times_left
        mining_seconds_left = np.array(
            [max(time_left.seconds - MULE_SECONDS_ALIVE_PAST_ITS_MINING, 0.0) for time_left in times_left]
        )
        mining_fractions = self._fractions_within(np.zeros(len(times_left)), mining_seconds_left)
        self.per_second.constant += MULE_MINERALS_PER_MINING_SECOND * mining_fractions.sum(axis=1)

    def _add_income_with_no_scan_kept(self) -> None:
        """Add to `per_second` what the MULEs mine if one is called every time an orbital command has the energy."""
        variables = self._variables
        for (from_seconds, energy), count in Counter(self._orbital_commands_of_the_state()).items():
            mining_fractions = self._mining_fractions(np.array([from_seconds]), energy=energy)[:, 0]
            self.per_second.constant += count * MULE_MINERALS_PER_MINING_SECOND * mining_fractions
        if (index := variables.item_index_by_unit_type.get(UnitTypeId.ORBITAL_COMMAND)) is not None:
            done_seconds = self._seconds_of_edges(variables.item_starts[index].completion_edges)
            mining_fractions = self._mining_fractions(done_seconds, energy=ENERGY_OF_A_NEW_ORBITAL_COMMAND)
            variables.add_starts_to(self.per_second, index, MULE_MINERALS_PER_MINING_SECOND * mining_fractions)

    def _orbital_commands_of_the_state(self) -> list[tuple[float, float]]:
        """Each orbital command the state has, as the seconds from the plan's start from which its energy counts and
        the energy it has then: one that stands from the start, with the state's energy, and one in production from
        the edge it is done by, if the plan has one, with that of a new one."""
        variables = self._variables
        state = variables.inputs.state
        energies = state.orbital_command_energies
        if energies is None:
            energies = (ENERGY_OF_A_NEW_ORBITAL_COMMAND,) * state.units.get(UnitTypeId.ORBITAL_COMMAND, 0)
        orbital_commands = [(0.0, float(energy)) for energy in energies]
        for unit_under_way in variables.units_under_way:
            done_edge = variables.edge_index(np.array([unit_under_way.done_after_seconds]))
            done_seconds = float(self._seconds_of_edges(done_edge)[0])
            if unit_under_way.unit_type is UnitTypeId.ORBITAL_COMMAND and math.isfinite(done_seconds):
                orbital_commands.append((done_seconds, ENERGY_OF_A_NEW_ORBITAL_COMMAND))
        return orbital_commands

    def _seconds_of_edges(self, edge_indices: FloatArray) -> FloatArray:
        """The seconds from the plan's start of the edges of `edge_indices`, infinite for one past the last edge's."""
        edge_seconds = self._variables.edge_seconds
        last_edge = len(edge_seconds) - 1
        seconds_of_edges = edge_seconds[np.minimum(edge_indices, last_edge).astype(int)]
        return np.where(edge_indices <= last_edge, seconds_of_edges, math.inf)

    def _mining_fractions(self, from_seconds: FloatArray, *, energy: float) -> FloatArray:
        """The fraction of each interval, by row, in which a MULE mines of an orbital command that has `energy` at
        each of `from_seconds`, by column, and keeps no scan. Two MULEs mining at once count twice."""
        variables = self._variables
        windows = self._schedule.mule_mining_windows(energy=energy, until_seconds=variables.edge_seconds[-1])
        mining_fractions = np.zeros((variables.interval_count, len(from_seconds)))
        for window in windows:
            mining_fractions += self._fractions_within(
                from_seconds + window.start_seconds, from_seconds + window.end_seconds
            )
        return mining_fractions

    def _fractions_within(self, start_seconds: FloatArray, end_seconds: FloatArray) -> FloatArray:
        """The fraction of each interval, by row, within each stretch of `start_seconds` to `end_seconds`, by
        column."""
        edge_seconds = self._variables.edge_seconds
        overlap_start = np.maximum(start_seconds[None, :], edge_seconds[:-1][:, None])
        overlap_end = np.minimum(end_seconds[None, :], edge_seconds[1:][:, None])
        return np.maximum(overlap_end - overlap_start, 0.0) / self._variables.interval_seconds[:, None]

    def _keep_scans(self) -> ScansKept | None:
        """Take from `per_second` what the MULEs not called, for the scans kept in their place, would mine. Returns the
        variables that takes, or `None` if none."""
        variables = self._variables
        most_kept = variables.inputs.economy.scans_kept
        of_the_state = self._scan_energy_seconds_of_the_state()
        of_each_start = self._scan_energy_seconds_of_each_start()
        all_kept_by_the_state_after = of_the_state[most_kept - 1] if len(of_the_state) >= most_kept else math.inf
        moments = np.unique(np.concatenate([of_the_state, of_each_start.ravel()]))
        moments = moments[(moments < variables.edge_seconds[-1]) & (moments <= all_kept_by_the_state_after)]
        scan_chances_so_far = RowExpression(len(moments))
        scan_chances_so_far.constant = _count_at_or_before(of_the_state[:, None], moments)[:, 0]
        scan_chances_of_a_start = _count_at_or_before(of_each_start, moments)
        is_decided_by_starts = scan_chances_of_a_start.any(axis=1) & (scan_chances_so_far.constant < most_kept)
        scans_kept = None
        kept_so_far = RowExpression(len(moments))
        kept_so_far.constant = np.where(is_decided_by_starts, 0.0, np.minimum(scan_chances_so_far.constant, most_kept))
        if is_decided_by_starts.any():
            index = variables.item_index_by_unit_type[UnitTypeId.ORBITAL_COMMAND]
            variables.add_starts_to(scan_chances_so_far, index, scan_chances_of_a_start)
            most_started = variables.most_starts_in_an_interval(variables.inputs.items[index])
            most_scan_chances = scan_chances_so_far.constant + scan_chances_of_a_start.max(axis=1) * most_started
            scans_kept = self._add_scans_kept(scan_chances_so_far, most_scan_chances, is_decided_by_starts)
            kept_so_far.add_coefficients(scans_kept.so_far, np.eye(len(moments))[:, is_decided_by_starts])
        kept_at_each_moment = np.eye(len(moments)) - np.eye(len(moments), k=-1)
        mining_fractions = self._fractions_within(moments, moments + MULE_MINING_SECONDS)
        not_mined = kept_so_far.weighted_sum(mining_fractions @ kept_at_each_moment)
        self.per_second.add_expression(not_mined, -MULE_MINERALS_PER_MINING_SECOND)
        return scans_kept

    def _add_scans_kept(
        self, scan_chances_so_far: RowExpression, most_scan_chances_so_far: FloatArray, is_decided_by_starts: BoolArray
    ) -> ScansKept:
        """The variables of the scans kept at the moments `is_decided_by_starts` marks, of those `scan_chances_so_far`
        and `most_scan_chances_so_far` have a row to."""
        program = self._variables.program
        moments = int(is_decided_by_starts.sum())
        return ScansKept(
            so_far=program.add_variables(moments, upper=float(self._variables.inputs.economy.scans_kept)),
            are_all_kept=program.add_variables(moments, upper=1.0, integral=True),
            scan_chances_so_far=scan_chances_so_far.selected_rows(is_decided_by_starts),
            most_scan_chances_so_far=most_scan_chances_so_far[is_decided_by_starts],
        )

    def _scan_energy_seconds_of_the_state(self) -> FloatArray:
        """The seconds from the plan's start at which an orbital command of the state has the energy of a scan it may
        keep, the earliest first: each one's first times, as many as the economy's `scans_kept`."""
        variables = self._variables
        economy = variables.inputs.economy
        seconds = [
            from_seconds + after
            for from_seconds, energy in self._orbital_commands_of_the_state()
            for after in self._schedule.seconds_until_each_mule(
                energy=energy, until_seconds=variables.edge_seconds[-1]
            )[: economy.scans_kept]
        ]
        return np.sort(np.asarray(seconds, dtype=float))

    def _scan_energy_seconds_of_each_start(self) -> FloatArray:
        """The seconds from the plan's start at which an orbital command the plan starts in each interval, by column,
        has the energy of a scan it may keep: its first times, as many as the economy's `scans_kept`, by row. Infinite
        for one not done within the plan, and no column if the plan starts none."""
        variables = self._variables
        economy = variables.inputs.economy
        index = variables.item_index_by_unit_type.get(UnitTypeId.ORBITAL_COMMAND)
        if index is None:
            return np.zeros((0, 0))

        done_seconds = self._seconds_of_edges(variables.item_starts[index].completion_edges)
        after = self._schedule.seconds_until_each_mule(
            energy=ENERGY_OF_A_NEW_ORBITAL_COMMAND, until_seconds=variables.edge_seconds[-1]
        )[: economy.scans_kept]
        return done_seconds[None, :] + np.asarray(after, dtype=float)[:, None]


def _count_at_or_before(seconds_by_column: FloatArray, moments: FloatArray) -> FloatArray:
    """For each of `moments`, by row, how many of the seconds in each column of `seconds_by_column` are at or before
    it."""
    at_or_before = seconds_by_column[None, :, :] <= moments[:, None, None] + SECONDS_TOLERANCE
    return at_or_before.sum(axis=1).astype(float)
