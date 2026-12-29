"""The build planner's economy model: what workers and MULEs bring in, and how long an SCV walks."""

import dataclasses
from typing import Any

import pytest

from planner_support import (
    START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    make_best_plan,
    make_game_start_state,
    minerals_collected_by,
    start_seconds,
    start_seconds_of_units_done_in_time,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import EconomyModel, Reward, Solver, TimeGrid, UnitCompletion, WorkerBuild
from sc2nachos.extensions.planner._economy_model import rate_tiers
from sc2nachos.ids import UnitTypeId


class TestEconomy:
    @pytest.mark.parametrize(
        "arguments",
        [
            {"minerals_per_miner_second": (1.0, 1.1)},
            {"vespene_per_collector_second": (-0.1,)},
            {"mule_energy_fraction": -0.1},
            {"mule_energy_fraction": 1.1},
            {"scans_kept": -1},
            {"scans_kept": 1.0},
            {"initial_harvest_delay": GameTime(seconds=-1)},
            {"new_base_walk_time": GameTime(seconds=-1)},
        ],
        ids=[
            "a rate above the one before",
            "a negative rate",
            "a negative share of the energy for MULEs",
            "more than all the energy for MULEs",
            "a negative number of scans kept",
            "a float for the scans kept",
            "a negative initial harvest delay",
            "a negative walk to a new base",
        ],
    )
    def test_a_rate_above_the_one_before_or_a_number_out_of_range_raises(self, arguments: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            EconomyModel(**arguments)

    def test_rates_become_tiers_of_equal_rates_above_0(self) -> None:
        assert rate_tiers((1.0, 1.0, 0.5, 0.0)) == ((2, 1.0), (1, 0.5))

    def test_a_builder_walks_8_seconds_to_a_command_center_and_3_to_any_other_structure_by_default(self) -> None:
        economy = EconomyModel()
        assert economy.builder_walk_time_of(UnitTypeId.COMMAND_CENTER) == GameTime(seconds=8)
        assert economy.builder_walk_time_of(UnitTypeId.SUPPLY_DEPOT) == GameTime(seconds=3)
        assert economy.builder_walk_time_of(UnitTypeId.BARRACKS) == GameTime(seconds=3)

    def test_a_builder_walks_for_what_builder_walk_time_returns_and_the_default_where_that_is_none(self) -> None:
        depots_far = EconomyModel(
            builder_walk_time=lambda t: GameTime(seconds=6) if t is UnitTypeId.SUPPLY_DEPOT else None
        )
        assert depots_far.builder_walk_time_of(UnitTypeId.SUPPLY_DEPOT) == GameTime(seconds=6)
        assert depots_far.builder_walk_time_of(UnitTypeId.COMMAND_CENTER) == GameTime(seconds=8)

    def test_an_scv_walks_to_a_command_center_for_as_long_as_workers_walk_to_a_new_base_by_default(self) -> None:
        economy = EconomyModel(new_base_walk_time=GameTime(seconds=12))
        assert economy.builder_walk_time_of(UnitTypeId.COMMAND_CENTER) == GameTime(seconds=12)
        assert economy.builder_walk_time_of(UnitTypeId.BARRACKS) == GameTime(seconds=3)

    def test_a_negative_walk_raises(self) -> None:
        with pytest.raises(ValueError, match="BARRACKS"):
            EconomyModel(builder_walk_time=lambda _: GameTime(seconds=-1)).builder_walk_time_of(UnitTypeId.BARRACKS)

    def test_mules_mine_the_fraction_of_an_orbital_commands_energy_they_are_given(self) -> None:
        all_of_it = EconomyModel().mule_minerals_per_orbital_second
        assert all_of_it == pytest.approx(225 / (50 / 0.7875))
        assert EconomyModel(mule_energy_fraction=0.5).mule_minerals_per_orbital_second == pytest.approx(all_of_it / 2)
        assert EconomyModel(mule_energy_fraction=0.0).mule_minerals_per_orbital_second == 0.0

    @pytest.mark.parametrize(
        ("contents", "minerals_collected"),
        [
            (None, [257.2, 343.0, 428.7]),
            ((5000.0, 150.0), [257.2, 321.5, 364.4]),
            ((5000.0, 0.0), [128.6, 171.5, 214.4]),
        ],
        ids=["not said", "one with 150 minerals left", "one with none left"],
    )
    def test_a_mineral_field_takes_workers_until_what_it_has_left_is_mined(
        self, contents: tuple[float, ...] | None, minerals_collected: list[float]
    ) -> None:
        """Four SCVs at two fields, and nothing to start. Of the minerals collected by 60, 80 and 100 seconds: two SCVs
        mine 150 minerals in 70 seconds, and the two of them mine nothing after. Fields the state does not say the
        minerals of never run out."""
        state = make_game_start_state(
            minerals=0.0, units={UnitTypeId.SCV: 4}, mineral_fields=2, mineral_field_contents=contents, free_geysers=0
        )

        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.ORBITAL_COMMAND: 1.0}, half_life=None),
            horizon_seconds=100,
            start_limits=START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
        )

        collected = [minerals_collected_by(plan, seconds) for seconds in (60, 80, 100)]
        assert collected == pytest.approx(minerals_collected, abs=0.05)

    def test_a_field_is_mined_out_at_the_rate_of_every_worker_it_takes(self) -> None:
        assert EconomyModel(minerals_per_miner_second=(1.0, 1.0, 0.5)).minerals_per_full_field_second == 2.5

    @pytest.mark.parametrize(
        ("rates", "marine_start"),
        [((1.0718, 1.0718, 0.5359), 2.0), ((1.0718, 1.0718), 3.0), ((1.0718,), 6.0)],
        ids=["three a field", "two a field", "one a field"],
    )
    def test_a_worker_past_the_mining_rates_mines_nothing(self, rates: tuple[float, ...], marine_start: float) -> None:
        """24 SCVs on 8 fields and no minerals, on 1-second intervals: a start pays from the stock at its interval's
        start and half the interval's income, so the marine's 50 minerals come at 2, 3 and 6 seconds, mined at 21.4,
        17.1 and 8.6 a second."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=24.0,
            supply_cap=30.0,
            units={UnitTypeId.SCV: 24, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=30,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(minerals_per_miner_second=rates),
        )
        assert start_seconds(plan, UnitTypeId.MARINE) == [marine_start]

    @pytest.mark.parametrize(
        ("rates", "marauder_start"),
        [((0.9083, 0.9083, 0.9083), 9.0), ((0.9083, 0.9083), 14.0)],
        ids=["three a refinery", "two a refinery"],
    )
    def test_a_worker_past_the_collecting_rates_collects_nothing(
        self, rates: tuple[float, ...], marauder_start: float
    ) -> None:
        """No vespene and one refinery with three SCVs at it, on 1-second intervals: the marauder's 25 vespene come at 9
        and 14 seconds, collected at 2.7 and 1.8 a second."""
        state = make_game_start_state(
            minerals=500.0,
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 1,
                UnitTypeId.REFINERY: 1,
            },
            gas_buildings_with_vespene=1,
            vespene_collectors=3,
            free_geysers=1,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(vespene_per_collector_second=rates),
        )
        assert start_seconds(plan, UnitTypeId.MARAUDER) == [marauder_start]

    @pytest.mark.parametrize(
        ("initial_harvest_delay_seconds", "marauder_start"),
        [(3.0, 12.0), (2.0, 11.0), (0.0, 9.0)],
        ids=["3 s", "2 s", "none"],
    )
    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_a_worker_moved_to_a_refinery_collects_nothing_for_the_initial_harvest_delay(
        self, initial_harvest_delay_seconds: float, marauder_start: float, solver: Solver
    ) -> None:
        """No vespene and one refinery with no SCV at it, on 1-second intervals: the marauder's 25 vespene, 9 seconds'
        collecting of three SCVs, come that long after they got there."""
        state = make_game_start_state(
            minerals=500.0,
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 1,
                UnitTypeId.REFINERY: 1,
            },
            gas_buildings_with_vespene=1,
            free_geysers=1,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds)),
            solver=solver,
        )
        assert start_seconds(plan, UnitTypeId.MARAUDER) == [marauder_start]

    @pytest.mark.parametrize(
        ("initial_harvest_delay_seconds", "marine_start"), [(3.0, 19.0), (0.0, 16.0)], ids=["3 s", "none"]
    )
    def test_a_worker_moved_from_a_refinery_mines_nothing_for_the_initial_harvest_delay(
        self, initial_harvest_delay_seconds: float, marine_start: float
    ) -> None:
        """No minerals and the only three SCVs at a refinery, on 1-second intervals: the marine's 50 minerals, 16
        seconds' mining of the three, come that long after they left it."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=3.0,
            units={
                UnitTypeId.SCV: 3,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.REFINERY: 1,
            },
            gas_buildings_with_vespene=1,
            vespene_collectors=3,
            free_geysers=1,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds)),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [marine_start]

    @pytest.mark.parametrize(
        ("initial_harvest_delay_seconds", "marine_start"), [(3.0, 55.0), (0.0, 52.0)], ids=["3 s", "none"]
    )
    def test_a_new_scv_mines_nothing_for_the_initial_harvest_delay(
        self, initial_harvest_delay_seconds: float, marine_start: float
    ) -> None:
        """No minerals and no SCV but one done in 5 seconds, on 1-second intervals: the marine's 50 minerals, 47
        seconds' mining of one, come that long after it is done."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.SCV, time_left=GameTime(seconds=5)),),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds)),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [marine_start]

    def test_a_new_scv_mines_nothing_for_the_initial_harvest_delay_where_no_worker_collects(self) -> None:
        """As above, by an economy with no rate for a worker at a refinery: the marine starts at 55 seconds all the
        same."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.SCV, time_left=GameTime(seconds=5)),),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=EconomyModel(vespene_per_collector_second=()),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [55.0]

    @pytest.mark.parametrize("initial_harvest_delay_seconds", [3.0, 0.0], ids=["3 s", "none"])
    def test_a_builder_back_from_its_structure_mines_from_the_end_of_its_walk_back(
        self, initial_harvest_delay_seconds: float
    ) -> None:
        """No minerals and the only SCV building a supply depot for 5 seconds more, 6 seconds' walk from the fields, on
        1-second intervals: the marine's 50 minerals, 47 seconds' mining, come that long after its walk back, whatever
        the initial harvest delay."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=5), builder_walks_there=False
                ),
            ),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=dataclasses.replace(
                WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
                initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds),
            ),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [58.0]

    @pytest.mark.parametrize("initial_harvest_delay_seconds", [3.0, 0.0], ids=["3 s", "none"])
    def test_a_builder_back_at_a_refinery_collects_from_the_end_of_its_walk_back(
        self, initial_harvest_delay_seconds: float
    ) -> None:
        """No vespene, a refinery and the only SCV building a supply depot for 5 seconds more, 6 seconds' walk away, on
        1-second intervals: the first marauder's 25 vespene, 23 seconds' collecting, come that long after its walk back,
        whatever the initial harvest delay, as a builder back at the minerals mines from the end of its walk."""
        state = make_game_start_state(
            minerals=500.0,
            supply_used=1.0,
            units={
                UnitTypeId.SCV: 1,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 1,
                UnitTypeId.REFINERY: 1,
            },
            gas_buildings_with_vespene=1,
            free_geysers=1,
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=5), builder_walks_there=False
                ),
            ),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=dataclasses.replace(
                WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
                initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds),
            ),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARAUDER)[0] == 34.0

    @pytest.mark.parametrize(
        ("initial_harvest_delay_seconds", "marine_start"), [(3.0, 55.0), (0.0, 53.0)], ids=["3 s", "none"]
    )
    def test_a_builder_whose_walk_back_is_shorter_than_the_initial_harvest_delay_pays_the_delay(
        self, initial_harvest_delay_seconds: float, marine_start: float
    ) -> None:
        """As a builder back at the minerals, with a walk of 1 second: it starts to mine as any worker does, so for the
        whole initial harvest delay, longer than its walk."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=5), builder_walks_there=False
                ),
            ),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=EconomyModel(
                initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds),
                builder_walk_time=lambda _: GameTime(seconds=1),
            ),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [marine_start]

    @pytest.mark.parametrize(("walk_seconds", "first_more"), [(8.0, 13.0), (0.0, 5.0)], ids=["8 s", "none"])
    def test_a_new_base_s_fields_count_from_the_walk_there_after_it_is_done(
        self, walk_seconds: float, first_more: float
    ) -> None:
        """Twenty SCVs, a main of eight fields that takes sixteen, and a command center bringing eight more done in 5
        seconds, its builder there already, on 1-second intervals: more than sixteen mine only from the walk to the new
        base after it is done."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=20.0,
            supply_cap=30.0,
            units={UnitTypeId.SCV: 20, UnitTypeId.COMMAND_CENTER: 1},
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.COMMAND_CENTER,
                    time_left=GameTime(seconds=5),
                    builder_walks_there=False,
                    mineral_fields_added=8,
                ),
            ),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=30,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(new_base_walk_time=GameTime(seconds=walk_seconds)),
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0},
        )
        more_than_the_main_takes = [
            interval.start.time.seconds for interval in plan.intervals if interval.miners > 16 + 1e-6
        ]
        assert more_than_the_main_takes[0] == first_more

    def test_an_initial_harvest_delay_costs_its_time_of_an_interval_however_long_the_interval(self) -> None:
        """No vespene and one refinery with no SCV at it, on 10-second intervals: each SCV sent there collects for 7 of
        the first 10 seconds, up to 19 vespene from three, which with half the next interval's pay for a marauder at 10
        seconds; nothing from the first interval would not."""
        state = make_game_start_state(
            minerals=500.0,
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 1,
                UnitTypeId.REFINERY: 1,
            },
            gas_buildings_with_vespene=1,
            free_geysers=1,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=60,
            grid=TimeGrid.uniform(GameTime(seconds=10)),
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=3)),
        )
        assert start_seconds(plan, UnitTypeId.MARAUDER)[0] == 10.0
        first = plan.intervals[0]
        assert first.collectors > 0
        collected = first.collectors * 7 * EconomyModel().vespene_per_collector_second[0]
        assert first.end.resources.vespene == pytest.approx(collected)

    def test_a_plan_holds_how_many_workers_mine_and_collect_in_each_interval(self) -> None:
        """One refinery and nothing to start but marauders, on 1-second intervals, with no initial harvest delay: until
        the first marauder starts, each stock rises by what the plan's miners and collectors bring in."""
        economy = EconomyModel(initial_harvest_delay=GameTime.ZERO)
        state = make_game_start_state(
            minerals=0.0,
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 1,
                UnitTypeId.REFINERY: 1,
            },
            gas_buildings_with_vespene=1,
            free_geysers=1,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=economy,
            start_limits={**START_LIMITS_OF_NO_ECONOMY_STRUCTURES, UnitTypeId.SCV: 0, UnitTypeId.BARRACKS: 0},
        )
        first_start = int(start_seconds(plan, UnitTypeId.MARAUDER)[0])
        assert first_start > 0
        for interval in plan.intervals[:first_start]:
            brought_in = interval.end.resources - interval.start.resources
            assert brought_in.minerals == pytest.approx(interval.miners * economy.minerals_per_miner_second[0])
            first_two, _, third = economy.vespene_per_collector_second
            collected = min(interval.collectors, 2) * first_two + max(interval.collectors - 2, 0) * third
            assert brought_in.vespene == pytest.approx(collected)
            assert interval.miners + interval.collectors <= 12 + 1e-6

    def test_every_worker_mines_and_its_minerals_are_in_stock_where_they_buy_nothing(self) -> None:
        """One SCV to train over 14 seconds, done too late to mine, and nothing else to buy: for the stock left at the
        horizon alone, the state's twelve mine throughout, and each interval's stock rises by what they bring in."""
        plan = make_best_plan(
            make_game_start_state(), Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None), horizon_seconds=14
        )

        assert start_seconds(plan, UnitTypeId.SCV) == [0.0]
        mined_in_an_interval = 12 * 2 * EconomyModel().minerals_per_miner_second[0]
        assert [interval.miners for interval in plan.intervals] == pytest.approx([12.0] * 7)
        assert [interval.end.resources.minerals for interval in plan.intervals] == pytest.approx(
            [mined_in_an_interval * intervals for intervals in range(1, 8)]
        )

    @pytest.mark.parametrize(
        ("workers_not_working", "initial_harvest_delay_seconds", "worker_seconds_mined_by_each_interval_s_end"),
        [
            (12, 3.0, [0, 12, 36, 60, 84, 108, 132]),
            (4, 3.0, [16, 36, 60, 84, 108, 132, 156]),
            (12, 0.0, [24, 48, 72, 96, 120, 144, 168]),
        ],
        ids=["all twelve", "four", "no delay"],
    )
    def test_a_worker_not_working_at_the_plan_s_start_mines_nothing_for_the_initial_harvest_delay(
        self,
        workers_not_working: int,
        initial_harvest_delay_seconds: float,
        worker_seconds_mined_by_each_interval_s_end: list[int],
    ) -> None:
        """As above, with some of the state's twelve not working: all mine from the start, and those bring in nothing
        for 3 seconds, the first 2-second interval and half the second."""
        plan = make_best_plan(
            make_game_start_state(workers_not_working=workers_not_working),
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=14,
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=initial_harvest_delay_seconds)),
        )

        assert start_seconds(plan, UnitTypeId.SCV) == [0.0]
        mined_in_a_worker_second = EconomyModel().minerals_per_miner_second[0]
        assert [interval.miners for interval in plan.intervals] == pytest.approx([12.0] * 7)
        assert [interval.end.resources.minerals for interval in plan.intervals] == pytest.approx(
            [mined_in_a_worker_second * seconds for seconds in worker_seconds_mined_by_each_interval_s_end]
        )

    def test_a_plan_is_found_where_fewer_scvs_are_left_than_the_state_has_collecting(self) -> None:
        """Six collecting by the state, of three SCVs, one of them building a supply depot, and no field to mine: the
        collectors fall as they must."""
        state = make_game_start_state(
            units={UnitTypeId.SCV: 3, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1, UnitTypeId.REFINERY: 1},
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=20), builder_walks_there=False
                ),
            ),
            mineral_fields=0,
            gas_buildings_with_vespene=1,
            vespene_collectors=6,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
        )
        assert plan.intervals[0].collectors <= 2.0 + 1e-6

    @pytest.mark.parametrize(
        ("mule_energy_fraction", "marine_starts"), [(1.0, [14.0]), (0.0, [])], ids=["MULEs", "no MULEs"]
    )
    def test_an_orbital_commands_mules_mine_what_the_economy_says(
        self, mule_energy_fraction: float, marine_starts: list[float]
    ) -> None:
        """No SCV and no minerals, on 1-second intervals: the MULEs' 3.5 minerals a second pay for a marine at 14
        seconds, and with none, nothing pays for one. Of the marines done by the plan's end."""
        state = make_game_start_state(
            minerals=0.0,
            supply_used=0.0,
            units={UnitTypeId.ORBITAL_COMMAND: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=dataclasses.replace(
                WALKING_6_SECONDS_TO_EVERY_STRUCTURE, mule_energy_fraction=mule_energy_fraction
            ),
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == marine_starts
