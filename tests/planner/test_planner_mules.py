"""The build planner's MULEs: when an orbital command calls one, and the scans kept in their place."""

import dataclasses
import math
from typing import Any

import pytest

from planner_support import (
    START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
    TERRAN_MODEL,
    UNIFORM_2_SECOND_TIME_GRID,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    make_best_plan,
    make_game_start_state,
    minerals_collected_by,
    start_seconds,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import BuildPlan, EconomyModel, PlannerState, Reward, UnitCompletion
from sc2nachos.extensions.planner._economy_model import MULE_MINING_SECONDS
from sc2nachos.extensions.planner._plan_inputs import PlanInputs
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.ids import UnitTypeId, UpgradeId

_ONE_FOR_EACH_ORBITAL_COMMAND = Reward.from_unit_weights({UnitTypeId.ORBITAL_COMMAND: 1.0}, half_life=None)

# Limits that leave a plan nothing to start, so that nothing but MULEs brings minerals in.
_START_LIMITS_OF_NO_ECONOMY: dict[UnitTypeId | UpgradeId, int] = START_LIMITS_OF_NO_ECONOMY_STRUCTURES | {
    UnitTypeId.SCV: 0
}


def _make_state_without_scvs(*, minerals: float = 0.0, **changes: Any) -> PlannerState:
    """A state with no SCV: a command center and a barracks, which an orbital command needs, then what `changes`
    says."""
    changes.setdefault("units", {UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1})
    return make_game_start_state(minerals=minerals, **changes)


def _minerals_collected(plan: BuildPlan, by_seconds: tuple[int, ...]) -> list[float]:
    """The minerals `plan` expects collected by each of `by_seconds` after its start."""
    return [minerals_collected_by(plan, seconds) for seconds in by_seconds]


def _plan_over_220_seconds(
    state: PlannerState,
    *,
    economy_changes: dict[str, Any],
    start_limits: dict[UnitTypeId | UpgradeId, int] = _START_LIMITS_OF_NO_ECONOMY,
) -> BuildPlan:
    """The best plan from `state` over 220 seconds of 2-second intervals, every start whole, by the economy the tests
    plan with, changed as `economy_changes` says."""
    return make_best_plan(
        state,
        _ONE_FOR_EACH_ORBITAL_COMMAND,
        horizon_seconds=220,
        fluid_after=whole_over_any_horizon,
        economy=dataclasses.replace(WALKING_6_SECONDS_TO_EVERY_STRUCTURE, **economy_changes),
        start_limits=start_limits,
    )


class TestMuleEnergy:
    def test_a_new_orbital_command_has_the_energy_of_a_mule_at_once_and_of_the_next_63_seconds_later(self) -> None:
        assert EconomyModel().seconds_until_each_mule(energy=50, until_seconds=200) == pytest.approx(
            [0.0, MULE_MINING_SECONDS, 2 * MULE_MINING_SECONDS, 3 * MULE_MINING_SECONDS]
        )

    def test_with_half_the_energy_for_mules_the_next_takes_twice_as_long(self) -> None:
        half = EconomyModel(mule_energy_fraction=0.5)
        assert half.seconds_until_each_mule(energy=50, until_seconds=300) == pytest.approx(
            [0.0, 2 * MULE_MINING_SECONDS, 4 * MULE_MINING_SECONDS]
        )

    def test_energy_an_orbital_command_has_counts_in_full_whatever_the_fraction_for_mules(self) -> None:
        """120 energy is two MULEs at once, and the 30 the third lacks takes 38 seconds, or 76 at half the share."""
        assert EconomyModel().seconds_until_each_mule(energy=120, until_seconds=100) == pytest.approx(
            [0.0, 0.0, 30 / 0.7875]
        )
        half = EconomyModel(mule_energy_fraction=0.5)
        assert half.seconds_until_each_mule(energy=120, until_seconds=100) == pytest.approx([0.0, 0.0, 60 / 0.7875])

    def test_with_no_energy_for_mules_an_orbital_command_never_has_that_of_one(self) -> None:
        assert EconomyModel(mule_energy_fraction=0.0).seconds_until_each_mule(energy=200, until_seconds=300) == ()

    def test_with_all_the_energy_for_mules_those_called_as_it_is_gained_mine_without_a_pause(self) -> None:
        """One stretch without an end, after a stretch each for the MULEs called at once with energy it has."""
        assert EconomyModel().mule_mining_windows(energy=50, until_seconds=300) == ((0.0, math.inf),)
        assert EconomyModel().mule_mining_windows(energy=25, until_seconds=300) == (
            (pytest.approx(25 / 0.7875), math.inf),
        )
        assert EconomyModel().mule_mining_windows(energy=120, until_seconds=300) == (
            (0.0, pytest.approx(MULE_MINING_SECONDS)),
            (0.0, pytest.approx(MULE_MINING_SECONDS)),
            (pytest.approx(30 / 0.7875), math.inf),
        )

    def test_with_a_fraction_of_the_energy_for_mules_each_mines_for_63_seconds_and_the_next_comes_later(self) -> None:
        windows = EconomyModel(mule_energy_fraction=0.5).mule_mining_windows(energy=50, until_seconds=300)
        assert [second for window in windows for second in window] == pytest.approx(
            [
                0.0,
                MULE_MINING_SECONDS,
                2 * MULE_MINING_SECONDS,
                3 * MULE_MINING_SECONDS,
                4 * MULE_MINING_SECONDS,
                5 * MULE_MINING_SECONDS,
            ]
        )

    def test_with_no_energy_for_mules_none_mines(self) -> None:
        assert EconomyModel(mule_energy_fraction=0.0).mule_mining_windows(energy=200, until_seconds=300) == ()


class TestMulesInAPlan:
    @pytest.mark.parametrize("started_by_the_plan", [False, True], ids=["in production", "started by the plan"])
    @pytest.mark.parametrize(
        ("economy_changes", "minerals_collected"),
        [
            ({}, [113.4, 226.8, 453.6, 680.4]),
            ({"scans_kept": 1}, [0.0, 1.8, 228.6, 455.4]),
            ({"mule_energy_fraction": 0.5}, [113.4, 225.0, 228.6, 450.0]),
            ({"scans_kept": 1, "mule_energy_fraction": 0.5}, [0.0, 0.0, 3.6, 225.0]),
            ({"scans_kept": 2}, [0.0, 0.0, 3.6, 230.4]),
            ({"mule_energy_fraction": 0.0}, [0.0, 0.0, 0.0, 0.0]),
        ],
        ids=[
            "every MULE",
            "a scan kept",
            "half the energy",
            "a scan kept of half the energy",
            "two scans kept",
            "none",
        ],
    )
    def test_an_orbital_command_done_within_the_plan_calls_its_mules_when_the_economy_says(
        self, economy_changes: dict[str, Any], minerals_collected: list[float], started_by_the_plan: bool
    ) -> None:
        """An orbital command done 26 seconds into the plan, in production or morphed by the plan at once, which takes
        25 seconds on 2-second intervals. Of the minerals collected by 58, 90, 154 and 218 seconds: a MULE mines 225
        in 63.5 seconds, and the orbital command has the energy of one at 26 seconds and every 63.5 after, or every
        127 with half the energy. A scan kept takes the first of those times, and two the first two."""
        if started_by_the_plan:
            state = _make_state_without_scvs(minerals=150.0)
            limits = _START_LIMITS_OF_NO_ECONOMY | {UnitTypeId.ORBITAL_COMMAND: 1}
        else:
            morphing = UnitCompletion(unit_type=UnitTypeId.ORBITAL_COMMAND, time_left=GameTime(seconds=26))
            state = _make_state_without_scvs(unit_completions=(morphing,))
            limits = _START_LIMITS_OF_NO_ECONOMY

        plan = _plan_over_220_seconds(state, economy_changes=economy_changes, start_limits=limits)

        assert _minerals_collected(plan, (58, 90, 154, 218)) == pytest.approx(minerals_collected, abs=0.05)

    @pytest.mark.parametrize(
        ("economy_changes", "minerals_collected"),
        [
            ({}, [226.8, 453.6, 907.2, 1360.8]),
            ({"scans_kept": 1}, [113.4, 228.6, 682.2, 1135.8]),
            ({"scans_kept": 2}, [0.0, 3.6, 457.2, 910.8]),
            ({"scans_kept": 1, "mule_energy_fraction": 0.5}, [113.4, 225.0, 232.2, 675.0]),
        ],
        ids=["no scan kept", "a scan kept", "two scans kept", "a scan kept of half the energy"],
    )
    def test_a_scan_is_kept_once_over_all_the_orbital_commands(
        self, economy_changes: dict[str, Any], minerals_collected: list[float]
    ) -> None:
        """Two orbital commands the plan morphs at once, both done at 26 seconds. With one scan kept, one of them
        keeps it and the other calls a MULE the moment it is done."""
        state = _make_state_without_scvs(minerals=300.0, units={UnitTypeId.COMMAND_CENTER: 2, UnitTypeId.BARRACKS: 1})

        plan = _plan_over_220_seconds(
            state,
            economy_changes=economy_changes,
            start_limits=_START_LIMITS_OF_NO_ECONOMY | {UnitTypeId.ORBITAL_COMMAND: 2},
        )

        assert start_seconds(plan, UnitTypeId.ORBITAL_COMMAND) == [0.0, 0.0]
        assert _minerals_collected(plan, (58, 90, 154, 218)) == pytest.approx(minerals_collected, abs=0.05)

    @pytest.mark.parametrize(
        ("energies", "economy_changes", "minerals_collected"),
        [
            (None, {}, [205.5, 318.9, 545.7, 772.5]),
            ((50.0,), {}, [205.5, 318.9, 545.7, 772.5]),
            ((10.0,), {}, [25.5, 138.9, 365.7, 592.5]),
            ((120.0,), {}, [481.6, 633.9, 860.7, 1087.5]),
            ((120.0,), {"scans_kept": 1}, [276.1, 408.9, 635.7, 862.5]),
            ((120.0,), {"scans_kept": 1, "mule_energy_fraction": 0.5}, [205.5, 273.9, 450.0, 502.5]),
            ((200.0,), {"mule_energy_fraction": 0.0}, [0.0, 0.0, 0.0, 0.0]),
        ],
        ids=[
            "energy not said",
            "that of a MULE",
            "too little for a MULE",
            "that of two MULEs and more",
            "that of two, one kept as a scan",
            "that of two, one kept, and half of what it gains",
            "none of it for MULEs",
        ],
    )
    def test_an_orbital_command_that_stands_calls_its_mules_from_the_energy_the_state_says_it_has(
        self, energies: tuple[float, ...] | None, economy_changes: dict[str, Any], minerals_collected: list[float]
    ) -> None:
        """Of the minerals collected by 58, 90, 154 and 218 seconds. With 10 energy the first MULE comes when the
        other 40 are gained, after 50.8 seconds. With 120 two are called at once and the third after 38.1 seconds, or
        after 76.2 with half the energy."""
        state = _make_state_without_scvs(units={UnitTypeId.ORBITAL_COMMAND: 1}, orbital_command_energies=energies)

        plan = _plan_over_220_seconds(state, economy_changes=economy_changes)

        assert _minerals_collected(plan, (58, 90, 154, 218)) == pytest.approx(minerals_collected, abs=0.05)

    @pytest.mark.parametrize("mule_energy_fraction", [1.0, 0.0], ids=["all the energy for MULEs", "none of it"])
    def test_a_mule_alive_mines_for_the_time_it_has_left_whatever_the_economy_says(
        self, mule_energy_fraction: float
    ) -> None:
        """A MULE with 992 of its 1440 steps left, 44.3 seconds, and no orbital command. It is counted as mining for
        63.5 seconds of the 64.3 it lives, so for 43.5 more: 106.3 minerals by 30 seconds and 154.1 in all."""
        state = _make_state_without_scvs(mule_times_left=(GameTime(steps=992),))

        plan = _plan_over_220_seconds(state, economy_changes={"mule_energy_fraction": mule_energy_fraction})

        assert _minerals_collected(plan, (30, 58, 218)) == pytest.approx([106.3, 154.1, 154.1], abs=0.05)

    def test_an_orbital_command_and_the_mule_it_called_bring_in_what_one_mule_after_another_does(self) -> None:
        """An orbital command that called a MULE 20 seconds ago has gained 15.75 energy since, and the MULE has 44.3
        seconds left. The next MULE is called as this one is done mining, so the minerals come in without a pause, as
        from an orbital command that calls one now."""
        a_mule_out = _make_state_without_scvs(
            units={UnitTypeId.ORBITAL_COMMAND: 1},
            orbital_command_energies=(15.75,),
            mule_times_left=(GameTime(steps=992),),
        )
        calling_one_now = _make_state_without_scvs(
            units={UnitTypeId.ORBITAL_COMMAND: 1}, orbital_command_energies=(50.0,)
        )

        with_a_mule_out = _minerals_collected(_plan_over_220_seconds(a_mule_out, economy_changes={}), (30, 58, 90, 218))

        assert with_a_mule_out == pytest.approx(
            _minerals_collected(_plan_over_220_seconds(calling_one_now, economy_changes={}), (30, 58, 90, 218))
        )
        assert with_a_mule_out == pytest.approx([106.3, 205.5, 318.9, 772.5], abs=0.05)

    def test_energy_at_two_orbital_commands_that_is_a_scan_only_together_is_none_kept(self) -> None:
        """Two orbital commands with 25 energy each, and one scan to keep. Both have 50 after 31.7 seconds: one keeps
        the scan and the other calls a MULE, and both call one after 95.2 seconds."""
        state = _make_state_without_scvs(units={UnitTypeId.ORBITAL_COMMAND: 2}, orbital_command_energies=(25.0, 25.0))

        plan = _plan_over_220_seconds(state, economy_changes={"scans_kept": 1})

        assert _minerals_collected(plan, (30, 58, 90, 154)) == pytest.approx([0.0, 93.0, 206.4, 641.5], abs=0.05)

    def test_an_orbital_command_the_plan_starts_keeps_the_scan_if_it_has_the_energy_first(self) -> None:
        """An orbital command with 10 energy has that of a scan after 50.8 seconds, and one the plan morphs at once
        after 26. The new one keeps the scan and calls its first MULE at 89.5 seconds, and the other at 50.8."""
        state = _make_state_without_scvs(
            minerals=150.0,
            units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.ORBITAL_COMMAND: 1, UnitTypeId.BARRACKS: 1},
            orbital_command_energies=(10.0,),
        )

        plan = _plan_over_220_seconds(
            state,
            economy_changes={"scans_kept": 1},
            start_limits=_START_LIMITS_OF_NO_ECONOMY | {UnitTypeId.ORBITAL_COMMAND: 1},
        )

        assert start_seconds(plan, UnitTypeId.ORBITAL_COMMAND) == [0.0]
        assert _minerals_collected(plan, (50, 58, 90, 154)) == pytest.approx([0.0, 25.5, 140.7, 594.3], abs=0.05)

    @pytest.mark.parametrize(
        ("energies", "scans_kept", "whole_numbers_added"),
        [((50.0,), 0, 0), ((50.0,), 1, 0), ((120.0,), 2, 0), ((10.0,), 1, 13), ((50.0,), 2, 19)],
        ids=[
            "no scan to keep",
            "a scan kept from the start",
            "two scans kept from the start",
            "a scan the state keeps after 50.8 seconds",
            "a second scan the state keeps after 63.5 seconds",
        ],
    )
    def test_a_program_has_whole_numbers_for_the_scans_only_while_what_it_starts_could_keep_one(
        self, energies: tuple[float, ...], scans_kept: int, whole_numbers_added: int
    ) -> None:
        """Over 120 seconds of 2-second intervals, an orbital command the plan starts is done 26 seconds in at the
        earliest: one whole number for each edge from there at which it could be done before the state has kept every
        scan, 13 edges up to 50 seconds and 19 up to 62."""
        reward = _ONE_FOR_EACH_ORBITAL_COMMAND
        items = TERRAN_MODEL.items_for(unit_types=reward.unit_types, upgrades=reward.upgrades)

        def whole_numbers(economy: EconomyModel) -> int:
            inputs = PlanInputs(
                items=items,
                model=TERRAN_MODEL,
                edge_seconds=UNIFORM_2_SECOND_TIME_GRID.edge_seconds(GameTime(seconds=120)),
                state=_make_state_without_scvs(
                    units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.ORBITAL_COMMAND: 1, UnitTypeId.BARRACKS: 1},
                    orbital_command_energies=energies,
                ),
                reward=reward,
                economy=economy,
                start_limits={},
                planned_expansions=(),
                fluid_after_seconds=[0.0] * len(items),
                max_ignored_overrun=0.25,
                unlock_fraction=0.0,
                spendable_income_fraction=0.5,
            )
            return PlanProgram(inputs).linear_program.integral_count

        assert whole_numbers(EconomyModel(scans_kept=scans_kept)) - whole_numbers(EconomyModel()) == whole_numbers_added
