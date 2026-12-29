"""The build planner's state: what one must hold, and what is left of it without the units a bot expects to lose."""

import pytest

from planner_support import make_best_plan, make_game_start_state, without_expected_losses
from sc2nachos import GameTime
from sc2nachos.extensions.planner import Reward, UnitCompletion
from sc2nachos.ids import UnitTypeId


class TestPlannerState:
    @pytest.mark.parametrize("energies", [(50.0,), (50.0, 50.0, 50.0)], ids=["of fewer", "of more"])
    def test_a_state_with_the_energy_of_fewer_or_more_orbital_commands_than_it_counts_raises(
        self, energies: tuple[float, ...]
    ) -> None:
        with pytest.raises(ValueError, match=f"energy of {len(energies)} orbital commands, but units counts 2"):
            make_game_start_state(units={UnitTypeId.ORBITAL_COMMAND: 2}, orbital_command_energies=energies)

    def test_a_state_with_a_negative_number_of_workers_not_working_raises(self) -> None:
        with pytest.raises(ValueError, match="workers_not_working must not be negative, not -1"):
            make_game_start_state(workers_not_working=-1)

    def test_scvs_expected_lost_leave_no_more_workers_not_working_than_scvs(self) -> None:
        state = make_game_start_state(workers_not_working=12)
        assert without_expected_losses(state, {UnitTypeId.SCV: 2}).workers_not_working == 10
        assert without_expected_losses(state, {UnitTypeId.COMMAND_CENTER: 1}).workers_not_working == 12

    def test_a_state_that_does_not_say_the_energy_of_its_orbital_commands_is_taken(self) -> None:
        assert make_game_start_state(units={UnitTypeId.ORBITAL_COMMAND: 2}).orbital_command_energies is None

    def test_an_orbital_command_expected_lost_takes_the_least_energy_with_it(self) -> None:
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.ORBITAL_COMMAND: 3}, orbital_command_energies=(20.0, 150.0, 75.0)
        )
        without = without_expected_losses(state, {UnitTypeId.ORBITAL_COMMAND: 2})
        assert without.units[UnitTypeId.ORBITAL_COMMAND] == 1
        assert without.orbital_command_energies == (150.0,)
        not_said = make_game_start_state(units={UnitTypeId.SCV: 12, UnitTypeId.ORBITAL_COMMAND: 3})
        without = without_expected_losses(not_said, {UnitTypeId.ORBITAL_COMMAND: 2})
        assert without.orbital_command_energies is None

    def test_a_mule_expected_lost_takes_the_shortest_time_left_with_it(self) -> None:
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.MULE: 2},
            mule_times_left=(GameTime(seconds=10), GameTime(seconds=40)),
        )
        without = without_expected_losses(state, {UnitTypeId.MULE: 1})
        assert without.mule_times_left == (GameTime(seconds=40),)
        assert without_expected_losses(state, {UnitTypeId.SCV: 1}).mule_times_left == (
            GameTime(seconds=40),
            GameTime(seconds=10),
        )

    @pytest.mark.parametrize("contents", [(1800.0,), (1800.0, 900.0, 900.0)], ids=["of fewer", "of more"])
    def test_a_state_with_the_minerals_of_fewer_or_more_fields_than_it_counts_raises(
        self, contents: tuple[float, ...]
    ) -> None:
        with pytest.raises(ValueError, match=f"minerals of {len(contents)} fields, but mineral_fields is 2"):
            make_game_start_state(mineral_fields=2, mineral_field_contents=contents)

    def test_a_state_with_a_unit_in_production_that_terran_does_not_make_raises(self) -> None:
        """A state made by hand, since the planner reads no such unit off a game."""
        state = make_game_start_state(
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.MULE, time_left=GameTime(seconds=5)),)
        )
        with pytest.raises(ValueError, match="MULE in production"):
            make_best_plan(
                state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=10
            )

    def test_a_state_without_expected_losses_has_fewer_units_and_gives_their_supply_back(self) -> None:
        """Two marines, at a supply each, and a hellbat, which counts as a hellion, at two."""
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.MARINE: 3, UnitTypeId.HELLION: 1},
            supply_used=17.0,
        )
        without = without_expected_losses(state, {UnitTypeId.MARINE: 2, UnitTypeId.HELLBAT: 1, UnitTypeId.BARRACKS: 0})
        assert without.units == {
            UnitTypeId.SCV: 12,
            UnitTypeId.COMMAND_CENTER: 1,
            UnitTypeId.MARINE: 1,
            UnitTypeId.HELLION: 0,
        }
        assert without.supply_used == 13.0
        assert without.supply_cap == 15.0
        assert state.units[UnitTypeId.MARINE] == 3

    def test_a_state_without_a_supply_depot_expected_lost_has_the_cap_the_units_left_give(self) -> None:
        """A command center's 15 and a depot's 8 are left of 31. Of thirty depots, losing one leaves the limit of 200,
        which the state's cap already is."""
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.SUPPLY_DEPOT: 2}, supply_cap=31.0
        )
        without = without_expected_losses(state, {UnitTypeId.SUPPLY_DEPOT_LOWERED: 1})
        assert without.supply_cap == 23.0
        at_the_limit = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.SUPPLY_DEPOT: 30}, supply_cap=200.0
        )
        without = without_expected_losses(at_the_limit, {UnitTypeId.SUPPLY_DEPOT: 1})
        assert without.supply_cap == 200.0

    def test_a_state_without_scvs_expected_lost_has_no_more_collecting_than_are_left(self) -> None:
        state = make_game_start_state(vespene_collectors=6, gas_buildings_with_vespene=2)
        without = without_expected_losses(state, {UnitTypeId.SCV: 8})
        assert without.vespene_collectors == 4
        assert without.supply_used == 4.0

    def test_a_state_with_no_expected_losses_is_the_state(self) -> None:
        state = make_game_start_state()
        assert without_expected_losses(state, {}) is state
        assert without_expected_losses(state, {UnitTypeId.MARINE: 0}) is state

    @pytest.mark.parametrize(
        ("expected_losses", "said"),
        [
            ({UnitTypeId.SCV: -1}, "must not be negative"),
            ({UnitTypeId.SCV: 13}, "12 SCV alive, fewer than the 13 expected lost"),
            ({UnitTypeId.MARINE: 1}, "0 MARINE alive, fewer than the 1 expected lost"),
        ],
        ids=["negative", "more than alive", "none alive"],
    )
    def test_expected_losses_that_are_negative_or_more_than_are_alive_raise(
        self, expected_losses: dict[UnitTypeId, int], said: str
    ) -> None:
        with pytest.raises(ValueError, match=said):
            without_expected_losses(make_game_start_state(), expected_losses)
