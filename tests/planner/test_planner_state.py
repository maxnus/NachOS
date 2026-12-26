"""The state the build planner reads off a made-up game."""

import math

import pytest
from s2clientprotocol import raw_pb2, sc2api_pb2

from planner_support import (
    NATURAL_CENTER,
    TERRAN_MODEL,
    make_best_plan,
    make_game_start_state,
    make_main_base_game,
    make_main_base_observation,
)
from sc2nachos import Api, GameTime, Resources
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import Planner, PlannerState, ProducerActivity, Reward, UnitCompletion
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.ids.raw import RawAbilityId
from support import make_observation, make_order, make_unit


def _states_of(*observations: sc2api_pb2.ResponseObservation) -> list[PlannerState]:
    """The state of each turn of a game of `observations` on a map of open ground, as its planner reads it."""
    game = make_main_base_game(*observations, make_observation(observations[-1].observation.game_loop + 1))
    api = Api(extensions=Planner)
    states: list[PlannerState] = []

    @api.on(TurnEvent)
    def read_state(_: TurnEvent) -> None:
        states.append(api.extensions.read_state())

    api.play(game.joined())
    return states[: len(observations)]


def _unit_completions_in_seconds(state: PlannerState) -> list[tuple[UnitTypeId, float]]:
    """`state`'s unit completions, each as its type and its seconds left."""
    return [(completion.unit_type, completion.time_left.seconds) for completion in state.unit_completions]


def _worker_builds_in_seconds(state: PlannerState) -> list[tuple[UnitTypeId, float, bool]]:
    """`state`'s worker builds, each as its type, its seconds left to a hundredth, and whether its SCV walks there."""
    return [
        (build.unit_type, round(build.time_left.seconds, 2), build.builder_walks_there) for build in state.worker_builds
    ]


def _producer_activities_in_seconds(state: PlannerState) -> list[tuple[UnitTypeId, float, float, bool]]:
    """`state`'s producer activities, each as its producer, its seconds until it starts and until it is done, and
    whether it needs a tech lab, in order of start."""
    return sorted(
        (
            producer_activity.producer_type,
            producer_activity.time_until_start.seconds,
            producer_activity.time_left.seconds,
            producer_activity.needs_tech_lab,
        )
        for producer_activity in state.producer_activities
    )


class TestPlannerState:
    def test_it_reads_stock_supply_and_finished_units_by_the_type_each_counts_as(self) -> None:
        (state,) = _states_of(make_main_base_observation(0))

        assert (state.resources, state.supply_used, state.supply_cap) == (Resources(200, 25), 15, 23)
        assert state.units == {
            UnitTypeId.SCV: 12,
            UnitTypeId.COMMAND_CENTER: 1,
            UnitTypeId.BARRACKS: 1,
            UnitTypeId.TECH_LAB_BARRACKS: 1,
            UnitTypeId.REFINERY: 1,
        }

    def test_it_reads_what_the_score_counts_as_collected(self) -> None:
        observation = make_main_base_observation(0)
        details = observation.observation.score.score_details
        details.collected_minerals, details.collected_vespene = 650, 100
        (state,) = _states_of(observation)

        assert state.collected_resources == Resources(650, 100)

    def test_it_reads_what_is_in_production_with_the_seconds_until_done_and_what_keeps_each_producer_busy(self) -> None:
        """A marine queued behind a marauder waits for it; the depot an SCV walks to build waits for its walk, which the
        state leaves to the economy."""
        (state,) = _states_of(make_main_base_observation(0))
        scv_build_seconds = TERRAN_MODEL.unit_items[UnitTypeId.SCV].build_seconds
        marauder_build_seconds = TERRAN_MODEL.unit_items[UnitTypeId.MARAUDER].build_seconds
        marine_build_seconds = TERRAN_MODEL.unit_items[UnitTypeId.MARINE].build_seconds
        depot_build_seconds = TERRAN_MODEL.unit_items[UnitTypeId.SUPPLY_DEPOT].build_seconds
        stimpack_build_seconds = TERRAN_MODEL.upgrade_items[UpgradeId.STIMPACK].build_seconds

        assert sorted(_unit_completions_in_seconds(state)) == pytest.approx(
            sorted(
                [
                    (UnitTypeId.SCV, 0.75 * scv_build_seconds),
                    (UnitTypeId.MARAUDER, 0.5 * marauder_build_seconds),
                    (UnitTypeId.MARINE, 0.5 * marauder_build_seconds + marine_build_seconds),
                ]
            ),
            abs=0.05,
        )
        assert {upgrade: time.seconds for upgrade, time in state.upgrade_completions.items()} == {
            UpgradeId.STIMPACK: pytest.approx(0.75 * stimpack_build_seconds, abs=0.05)
        }
        assert _worker_builds_in_seconds(state) == [(UnitTypeId.SUPPLY_DEPOT, round(depot_build_seconds, 2), True)]
        assert _producer_activities_in_seconds(state) == pytest.approx(
            sorted(
                [
                    (UnitTypeId.COMMAND_CENTER, 0.0, 0.75 * scv_build_seconds, False),
                    (UnitTypeId.BARRACKS, 0.0, 0.5 * marauder_build_seconds, True),
                    (UnitTypeId.TECH_LAB_BARRACKS, 0.0, 0.75 * stimpack_build_seconds, False),
                    (
                        UnitTypeId.BARRACKS,
                        0.5 * marauder_build_seconds,
                        0.5 * marauder_build_seconds + marine_build_seconds,
                        False,
                    ),
                ]
            ),
            abs=0.05,
        )

    def test_an_scv_inside_a_refinery_which_the_observation_leaves_out_counts(self) -> None:
        before = make_main_base_observation(0)
        before.observation.raw_data.units.append(make_unit(31, UnitTypeId.SCV, at=(31.0, 27.0), build_progress=1.0))
        _, inside = _states_of(before, make_main_base_observation(1))

        assert inside.units[UnitTypeId.SCV] == 13

    def test_it_reads_the_fields_and_free_geysers_of_its_bases_but_not_of_a_free_expansion(self) -> None:
        (state,) = _states_of(make_main_base_observation(0))

        assert (state.mineral_fields, state.free_geysers, state.gas_buildings_with_vespene) == (8, 1, 1)

    def test_it_reads_the_energy_of_each_finished_orbital_command_the_most_first(self) -> None:
        """A flying one counts as an orbital command, and one still morphing from a command center is none yet."""
        observation = make_main_base_observation(224, morphing=True)
        observation.observation.raw_data.units.extend(
            [
                make_unit(41, UnitTypeId.ORBITAL_COMMAND, at=NATURAL_CENTER, build_progress=1.0, energy=37.5),
                make_unit(42, UnitTypeId.ORBITAL_COMMAND_FLYING, at=(40.0, 40.0), build_progress=1.0, energy=120.0),
            ]
        )
        _, state = _states_of(make_main_base_observation(0), observation)

        assert state.units[UnitTypeId.ORBITAL_COMMAND] == 2
        assert state.orbital_command_energies == (120.0, 37.5)

    def test_a_game_with_no_orbital_command_has_the_energy_of_none(self) -> None:
        (state,) = _states_of(make_main_base_observation(0))

        assert state.orbital_command_energies == ()

    @pytest.mark.parametrize("energies", [(50.0,), (50.0, 50.0, 50.0)], ids=["of fewer", "of more"])
    def test_a_state_with_the_energy_of_fewer_or_more_orbital_commands_than_it_counts_raises(
        self, energies: tuple[float, ...]
    ) -> None:
        with pytest.raises(ValueError, match=f"energy of {len(energies)} orbital commands, but units counts 2"):
            make_game_start_state(units={UnitTypeId.ORBITAL_COMMAND: 2}, orbital_command_energies=energies)

    def test_a_state_that_does_not_say_the_energy_of_its_orbital_commands_is_taken(self) -> None:
        assert make_game_start_state(units={UnitTypeId.ORBITAL_COMMAND: 2}).orbital_command_energies is None

    def test_an_orbital_command_expected_lost_takes_the_least_energy_with_it(self) -> None:
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.ORBITAL_COMMAND: 3}, orbital_command_energies=(20.0, 150.0, 75.0)
        )
        without = state.without_expected_losses({UnitTypeId.ORBITAL_COMMAND: 2}, model=TERRAN_MODEL)
        assert without.units[UnitTypeId.ORBITAL_COMMAND] == 1
        assert without.orbital_command_energies == (150.0,)
        not_said = make_game_start_state(units={UnitTypeId.SCV: 12, UnitTypeId.ORBITAL_COMMAND: 3})
        without = not_said.without_expected_losses({UnitTypeId.ORBITAL_COMMAND: 2}, model=TERRAN_MODEL)
        assert without.orbital_command_energies is None

    def test_it_reads_how_long_each_of_its_mules_has_left_the_longest_first(self) -> None:
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.extend(
            [
                make_unit(51, UnitTypeId.MULE, build_progress=1.0, buff_duration_remain=300, buff_duration_max=1440),
                make_unit(52, UnitTypeId.MULE, build_progress=1.0, buff_duration_remain=1441, buff_duration_max=1440),
            ]
        )
        (state,) = _states_of(observation)

        assert state.mule_times_left == (GameTime(steps=1441), GameTime(steps=300))
        assert state.units[UnitTypeId.MULE] == 2

    def test_a_game_with_no_mule_has_the_time_left_of_none(self) -> None:
        (state,) = _states_of(make_main_base_observation(0))

        assert state.mule_times_left == ()

    def test_a_mule_expected_lost_takes_the_shortest_time_left_with_it(self) -> None:
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.MULE: 2},
            mule_times_left=(GameTime(seconds=10), GameTime(seconds=40)),
        )
        without = state.without_expected_losses({UnitTypeId.MULE: 1}, model=TERRAN_MODEL)
        assert without.mule_times_left == (GameTime(seconds=40),)
        assert state.without_expected_losses({UnitTypeId.SCV: 1}, model=TERRAN_MODEL).mule_times_left == (
            GameTime(seconds=40),
            GameTime(seconds=10),
        )

    def test_it_reads_the_minerals_left_in_each_field_of_its_bases_the_most_first(self) -> None:
        """The main's four fields of 1800 and four of 900, and none of the natural's, which it has no townhall at."""
        (state,) = _states_of(make_main_base_observation(0))

        assert state.mineral_field_contents == (1800.0,) * 4 + (900.0,) * 4

    def test_a_field_the_game_reports_no_minerals_of_never_runs_out(self) -> None:
        observation = make_main_base_observation(0)
        fields = [unit for unit in observation.observation.raw_data.units if unit.mineral_contents == 900]
        fields[0].mineral_contents = 0
        (state,) = _states_of(observation)

        assert state.mineral_fields == 8
        assert state.mineral_field_contents == (math.inf,) + (1800.0,) * 4 + (900.0,) * 3

    @pytest.mark.parametrize("contents", [(1800.0,), (1800.0, 900.0, 900.0)], ids=["of fewer", "of more"])
    def test_a_state_with_the_minerals_of_fewer_or_more_fields_than_it_counts_raises(
        self, contents: tuple[float, ...]
    ) -> None:
        with pytest.raises(ValueError, match=f"minerals of {len(contents)} fields, but mineral_fields is 2"):
            make_game_start_state(mineral_fields=2, mineral_field_contents=contents)

    def test_it_reads_the_workers_assigned_to_its_refineries_as_those_collecting(self) -> None:
        (state,) = _states_of(make_main_base_observation(0))

        assert state.vespene_collectors == 3

    def test_a_refinery_an_scv_walks_to_build_takes_its_geyser(self) -> None:
        observation = make_main_base_observation(0)
        free_geyser_tag = 111
        order = raw_pb2.UnitOrder(ability_id=RawAbilityId.TerranBuild_Refinery, target_unit_tag=free_geyser_tag)
        observation.observation.raw_data.units.append(
            make_unit(11, UnitTypeId.SCV, at=(24.0, 30.0), build_progress=1.0, orders=[order])
        )
        (state,) = _states_of(observation)
        refinery = TERRAN_MODEL.unit_items[UnitTypeId.REFINERY].build_seconds

        assert state.free_geysers == 0
        assert (UnitTypeId.REFINERY, round(refinery, 2), True) in _worker_builds_in_seconds(state)

    def test_a_command_center_an_scv_walks_to_build_waits_for_its_walk(self) -> None:
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(
                11,
                UnitTypeId.SCV,
                at=(24.0, 40.0),
                build_progress=1.0,
                orders=[make_order(RawAbilityId.TerranBuild_CommandCenter, at=NATURAL_CENTER)],
            )
        )
        (state,) = _states_of(observation)

        assert (UnitTypeId.COMMAND_CENTER, 71.43, True) in _worker_builds_in_seconds(state)

    @pytest.mark.parametrize(
        ("built_at", "brought"),
        [(NATURAL_CENTER, (8, 2)), ((40.5, 38.5), (0, 0))],
        ids=["at the natural", "at no expansion"],
    )
    def test_a_command_center_an_scv_walks_to_build_brings_what_the_expansion_it_is_aimed_at_holds(
        self, built_at: tuple[float, float], brought: tuple[int, int]
    ) -> None:
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(
                11,
                UnitTypeId.SCV,
                at=(24.0, 40.0),
                build_progress=1.0,
                orders=[make_order(RawAbilityId.TerranBuild_CommandCenter, at=built_at)],
            )
        )
        (state,) = _states_of(observation)

        (command_center,) = (build for build in state.worker_builds if build.unit_type is UnitTypeId.COMMAND_CENTER)
        assert (command_center.mineral_fields_added, command_center.geysers_added) == brought
        (depot,) = (build for build in state.worker_builds if build.unit_type is UnitTypeId.SUPPLY_DEPOT)
        assert (depot.mineral_fields_added, depot.geysers_added) == (0, 0)

    def test_an_scvs_second_command_center_queued_reads_its_second_order(self) -> None:
        """One SCV sent to build a command center at the natural and, queued behind it, one at no expansion: each
        brings what its own order is aimed at, not both the natural's."""
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(
                11,
                UnitTypeId.SCV,
                at=(24.0, 40.0),
                build_progress=1.0,
                orders=[
                    make_order(RawAbilityId.TerranBuild_CommandCenter, at=NATURAL_CENTER),
                    make_order(RawAbilityId.TerranBuild_CommandCenter, at=(40.5, 38.5)),
                ],
            )
        )
        (state,) = _states_of(observation)

        brought = [
            (build.mineral_fields_added, build.geysers_added)
            for build in state.worker_builds
            if build.unit_type is UnitTypeId.COMMAND_CENTER
        ]
        assert brought == [(8, 2), (0, 0)]

    @pytest.mark.parametrize(
        ("built_at", "brought"),
        [(NATURAL_CENTER, (8, 2)), ((40.5, 38.5), (0, 0))],
        ids=["at the natural", "at no expansion"],
    )
    def test_a_command_center_going_up_brings_what_the_expansion_it_stands_at_holds(
        self, built_at: tuple[float, float], brought: tuple[int, int]
    ) -> None:
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(12, UnitTypeId.COMMAND_CENTER, at=built_at, build_progress=0.5)
        )
        (state,) = _states_of(observation)

        (command_center,) = (build for build in state.worker_builds if build.unit_type is UnitTypeId.COMMAND_CENTER)
        assert (command_center.mineral_fields_added, command_center.geysers_added) == brought
        assert state.mineral_fields == 8

    def test_a_command_centers_morph_counts_down_from_the_observation_before_the_first_showing_it(self) -> None:
        """Given after the observation at 0 and seen at 10 and 20 seconds, it has 5 of its 25 left at the last."""
        states = _states_of(
            make_main_base_observation(0),
            make_main_base_observation(224, morphing=True),
            make_main_base_observation(448, morphing=True),
        )[1:]
        orbital = TERRAN_MODEL.unit_items[UnitTypeId.ORBITAL_COMMAND].build_seconds
        left = [
            completion.time_left
            for state in states
            for completion in state.unit_completions
            if completion.unit_type is UnitTypeId.ORBITAL_COMMAND
        ]
        assert [time.seconds for time in left] == pytest.approx([orbital - 10, orbital - 20])
        assert all(
            ProducerActivity(
                producer_type=UnitTypeId.COMMAND_CENTER,
                time_until_start=GameTime.ZERO,
                time_left=time,
                needs_tech_lab=False,
            )
            in state.producer_activities
            for state, time in zip(states, left, strict=True)
        )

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
        without = state.without_expected_losses(
            {UnitTypeId.MARINE: 2, UnitTypeId.HELLBAT: 1, UnitTypeId.BARRACKS: 0}, model=TERRAN_MODEL
        )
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
        without = state.without_expected_losses({UnitTypeId.SUPPLY_DEPOT_LOWERED: 1}, model=TERRAN_MODEL)
        assert without.supply_cap == 23.0
        at_the_limit = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.SUPPLY_DEPOT: 30}, supply_cap=200.0
        )
        without = at_the_limit.without_expected_losses({UnitTypeId.SUPPLY_DEPOT: 1}, model=TERRAN_MODEL)
        assert without.supply_cap == 200.0

    def test_a_state_without_scvs_expected_lost_has_no_more_collecting_than_are_left(self) -> None:
        state = make_game_start_state(vespene_collectors=6, gas_buildings_with_vespene=2)
        without = state.without_expected_losses({UnitTypeId.SCV: 8}, model=TERRAN_MODEL)
        assert without.vespene_collectors == 4
        assert without.supply_used == 4.0

    def test_a_state_with_no_expected_losses_is_the_state(self) -> None:
        state = make_game_start_state()
        assert state.without_expected_losses({}, model=TERRAN_MODEL) is state
        assert state.without_expected_losses({UnitTypeId.MARINE: 0}, model=TERRAN_MODEL) is state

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
            make_game_start_state().without_expected_losses(expected_losses, model=TERRAN_MODEL)
