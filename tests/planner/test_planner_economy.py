"""The build planner's economy model: what workers and MULEs bring in, and how long an SCV walks."""

import dataclasses
import math
from typing import Any

import pytest

from planner_support import (
    NOTHING_BUT_UNITS,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    best_plan,
    game_start,
    start_seconds,
    start_seconds_of_units_done_in_time,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import EconomyModel, Reward, Solver, TimeGrid, UnitCompletion, WorkerBuild
from sc2nachos.extensions.planner._economy_model import mule_mining_windows, rate_tiers
from sc2nachos.ids import UnitTypeId


class TestEconomy:
    @pytest.mark.parametrize(
        "arguments",
        [
            {"minerals_per_miner_second": (1.0, 1.1)},
            {"vespene_per_collector_second": (-0.1,)},
            {"mule_energy_fraction": -0.1},
            {"mule_energy_fraction": 1.1},
            {"mule_energy_reserve": -1.0},
            {"mule_energy_reserve": 151.0},
            {"initial_harvest_delay": GameTime(seconds=-1)},
            {"new_base_walk_time": GameTime(seconds=-1)},
        ],
        ids=[
            "a rate above the one before",
            "a negative rate",
            "a negative share of the energy for MULEs",
            "more than all the energy for MULEs",
            "a negative reserve of energy",
            "a reserve that leaves no energy for a MULE",
            "a negative initial harvest delay",
            "a negative walk to a new base",
        ],
    )
    def test_a_rate_above_the_one_before_or_a_number_out_of_range_raises(self, arguments: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            EconomyModel(**arguments)

    def test_rates_become_tiers_of_equal_rates_above_0(self) -> None:
        assert rate_tiers((1.0, 1.0, 0.5, 0.0)) == ((2, 1.0), (1, 0.5))

    def test_an_scv_walks_8_seconds_to_a_command_center_and_3_to_any_other_structure_or_what_walk_time_returns(
        self,
    ) -> None:
        economy = EconomyModel()
        assert economy.builder_walk_time_of(UnitTypeId.COMMAND_CENTER) == GameTime(seconds=8)
        assert economy.builder_walk_time_of(UnitTypeId.SUPPLY_DEPOT) == GameTime(seconds=3)
        assert economy.builder_walk_time_of(UnitTypeId.BARRACKS) == GameTime(seconds=3)
        depots_far = EconomyModel(
            builder_walk_time=lambda t: GameTime(seconds=6) if t == UnitTypeId.SUPPLY_DEPOT else None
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

    def test_mules_mine_the_share_of_an_orbital_commands_energy_they_are_given(self) -> None:
        all_of_it = EconomyModel().mule_minerals_per_orbital_second
        assert all_of_it == pytest.approx(225 / (50 / 0.7875))
        assert EconomyModel(mule_energy_fraction=0.5).mule_minerals_per_orbital_second == pytest.approx(all_of_it / 2)
        assert EconomyModel(mule_energy_fraction=0.0).mule_minerals_per_orbital_second == 0.0

    def test_with_all_the_energy_spent_on_mules_they_mine_without_a_pause_from_when_the_reserve_is_gained(self) -> None:
        assert mule_mining_windows(EconomyModel(), until_seconds=300) == ((0.0, math.inf),)
        kept_for_a_scan = EconomyModel(mule_energy_reserve=50.0)
        assert mule_mining_windows(kept_for_a_scan, until_seconds=300) == ((pytest.approx(50 / 0.7875), math.inf),)

    def test_with_a_share_of_the_energy_spent_on_mules_each_mines_for_63_seconds_and_the_next_comes_later(self) -> None:
        """With half of it a MULE is called every 127 seconds, and with a reserve of 50 the first 63.5 seconds after
        the orbital command is done. Only those called before the time asked for are given."""
        a_mule = 50 / 0.7875
        half = mule_mining_windows(EconomyModel(mule_energy_fraction=0.5), until_seconds=300)
        assert [second for window in half for second in window] == pytest.approx(
            [0.0, a_mule, 2 * a_mule, 3 * a_mule, 4 * a_mule, 5 * a_mule]
        )
        half_after_a_reserve = mule_mining_windows(
            EconomyModel(mule_energy_fraction=0.5, mule_energy_reserve=50.0), until_seconds=200
        )
        assert [second for window in half_after_a_reserve for second in window] == pytest.approx(
            [a_mule, 2 * a_mule, 3 * a_mule, 4 * a_mule]
        )

    def test_with_no_energy_spent_on_mules_none_mines(self) -> None:
        assert mule_mining_windows(EconomyModel(mule_energy_fraction=0.0), until_seconds=300) == ()

    @pytest.mark.parametrize(
        ("rates", "marine_start"),
        [((1.0718, 1.0718, 0.5359), 2.0), ((1.0718, 1.0718), 3.0), ((1.0718,), 6.0)],
        ids=["three a field", "two a field", "one a field"],
    )
    def test_a_worker_past_the_mining_rates_mines_nothing(self, rates: tuple[float, ...], marine_start: float) -> None:
        """24 SCVs on 8 fields and no minerals, on 1-second intervals: a start pays from the stock at its interval's
        start and half the interval's income, so the marine's 50 minerals come at 2, 3 and 6 seconds, mined at 21.4,
        17.1 and 8.6 a second."""
        state = game_start(
            minerals=0.0,
            supply_used=24.0,
            supply_cap=30.0,
            units={UnitTypeId.SCV: 24, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = best_plan(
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
        state = game_start(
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
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(vespene_per_collector_second=rates),
        )
        assert start_seconds(plan, UnitTypeId.MARAUDER) == [marauder_start]

    @pytest.mark.parametrize(
        ("reassignment_seconds", "marauder_start"), [(3.0, 12.0), (2.0, 11.0), (0.0, 9.0)], ids=["3 s", "2 s", "none"]
    )
    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_a_worker_moved_to_a_refinery_collects_nothing_for_the_initial_harvest_delay(
        self, reassignment_seconds: float, marauder_start: float, solver: Solver
    ) -> None:
        """No vespene and one refinery with no SCV at it, on 1-second intervals: the marauder's 25 vespene, 9 seconds'
        collecting of three SCVs, come that long after they got there."""
        state = game_start(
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
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=reassignment_seconds)),
            solver=solver,
        )
        assert start_seconds(plan, UnitTypeId.MARAUDER) == [marauder_start]

    @pytest.mark.parametrize(("reassignment_seconds", "marine_start"), [(3.0, 19.0), (0.0, 16.0)], ids=["3 s", "none"])
    def test_a_worker_moved_from_a_refinery_mines_nothing_for_the_initial_harvest_delay(
        self, reassignment_seconds: float, marine_start: float
    ) -> None:
        """No minerals and the only three SCVs at a refinery, on 1-second intervals: the marine's 50 minerals, 16
        seconds' mining of the three, come that long after they left it."""
        state = game_start(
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
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=reassignment_seconds)),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [marine_start]

    @pytest.mark.parametrize(("reassignment_seconds", "marine_start"), [(3.0, 55.0), (0.0, 52.0)], ids=["3 s", "none"])
    def test_a_new_scv_mines_nothing_for_the_initial_harvest_delay(
        self, reassignment_seconds: float, marine_start: float
    ) -> None:
        """No minerals and no SCV but one done in 5 seconds, on 1-second intervals: the marine's 50 minerals, 47
        seconds' mining of one, come that long after it is done."""
        state = game_start(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.SCV, time_left=GameTime(seconds=5)),),
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=EconomyModel(initial_harvest_delay=GameTime(seconds=reassignment_seconds)),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [marine_start]

    def test_a_new_scv_mines_nothing_for_the_initial_harvest_delay_where_no_worker_collects(self) -> None:
        """As above, by an economy with no rate for a worker at a refinery: the marine starts at 55 seconds all the
        same."""
        state = game_start(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.SCV, time_left=GameTime(seconds=5)),),
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=EconomyModel(vespene_per_collector_second=()),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [55.0]

    @pytest.mark.parametrize("reassignment_seconds", [3.0, 0.0], ids=["3 s", "none"])
    def test_a_builder_back_from_its_structure_mines_from_the_end_of_its_walk_back(
        self, reassignment_seconds: float
    ) -> None:
        """No minerals and the only SCV building a supply depot for 5 seconds more, 6 seconds' walk from the fields, on
        1-second intervals: the marine's 50 minerals, 47 seconds' mining, come that long after its walk back, whatever a
        reassignment takes."""
        state = game_start(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=5), builder_walks_there=False
                ),
            ),
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=dataclasses.replace(
                WALKING_6_SECONDS_TO_EVERY_STRUCTURE, initial_harvest_delay=GameTime(seconds=reassignment_seconds)
            ),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [58.0]

    @pytest.mark.parametrize("reassignment_seconds", [3.0, 0.0], ids=["3 s", "none"])
    def test_a_builder_back_at_a_refinery_collects_from_the_end_of_its_walk_back(
        self, reassignment_seconds: float
    ) -> None:
        """No vespene, a refinery and the only SCV building a supply depot for 5 seconds more, 6 seconds' walk away, on
        1-second intervals: the first marauder's 25 vespene, 23 seconds' collecting, come that long after its walk back,
        whatever a reassignment takes, as a builder back at the minerals mines from the end of its walk."""
        state = game_start(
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
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=dataclasses.replace(
                WALKING_6_SECONDS_TO_EVERY_STRUCTURE, initial_harvest_delay=GameTime(seconds=reassignment_seconds)
            ),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARAUDER)[0] == 34.0

    @pytest.mark.parametrize(("reassignment_seconds", "marine_start"), [(3.0, 55.0), (0.0, 53.0)], ids=["3 s", "none"])
    def test_a_builder_whose_walk_back_is_shorter_than_the_reassignment_pays_the_reassignment(
        self, reassignment_seconds: float, marine_start: float
    ) -> None:
        """As a builder back at the minerals, with a walk of 1 second: it starts to mine as any worker does, so for the
        whole reassignment, longer than its walk."""
        state = game_start(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=5), builder_walks_there=False
                ),
            ),
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=80,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            fluid_after=whole_over_any_horizon,
            economy=EconomyModel(
                initial_harvest_delay=GameTime(seconds=reassignment_seconds),
                builder_walk_time=lambda _: GameTime(seconds=1),
            ),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [marine_start]

    @pytest.mark.parametrize(("walk_seconds", "first_more"), [(8.0, 13.0), (0.0, 5.0)], ids=["8 s", "none"])
    def test_a_new_base_s_fields_count_from_the_walk_there_after_it_is_done(
        self, walk_seconds: float, first_more: float
    ) -> None:
        """Twenty SCVs, a main of eight fields that takes sixteen, and a command center bringing eight more done in 5
        seconds, its builder there already, on 1-second intervals: more than sixteen mine only from the walk to the new
        base after it is done."""
        state = game_start(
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
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=30,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(new_base_walk_time=GameTime(seconds=walk_seconds)),
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0},
        )
        more_than_the_main_takes = [
            interval.start.time.seconds for interval in plan.intervals if interval.miners > 16 + 1e-6
        ]
        assert more_than_the_main_takes[0] == first_more

    def test_a_reassignment_costs_its_time_of_an_interval_however_long_the_interval(self) -> None:
        """No vespene and one refinery with no SCV at it, on 10-second intervals: each SCV sent there collects for 7 of
        the first 10 seconds, up to 19 vespene from three, which with half the next interval's pay for a marauder at 10
        seconds; nothing from the first interval would not."""
        state = game_start(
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
        plan = best_plan(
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
        """One refinery and nothing to start but marauders, on 1-second intervals, with no reassignment time: until the
        first marauder starts, each stock rises by what the plan's miners and collectors bring in."""
        economy = EconomyModel(initial_harvest_delay=GameTime.ZERO)
        state = game_start(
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
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=economy,
            start_limits={**NOTHING_BUT_UNITS, UnitTypeId.SCV: 0, UnitTypeId.BARRACKS: 0},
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
        plan = best_plan(
            game_start(), Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None), horizon_seconds=14
        )

        assert start_seconds(plan, UnitTypeId.SCV) == [0.0]
        mined_in_an_interval = 12 * 2 * EconomyModel().minerals_per_miner_second[0]
        assert [interval.miners for interval in plan.intervals] == pytest.approx([12.0] * 7)
        assert [interval.end.resources.minerals for interval in plan.intervals] == pytest.approx(
            [mined_in_an_interval * intervals for intervals in range(1, 8)]
        )

    def test_a_plan_is_found_where_fewer_scvs_are_left_than_the_state_has_collecting(self) -> None:
        """Six collecting by the state, of three SCVs, one of them building a supply depot, and no field to mine: the
        collectors fall as they must."""
        state = game_start(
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
        plan = best_plan(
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
        state = game_start(
            minerals=0.0,
            supply_used=0.0,
            units={UnitTypeId.ORBITAL_COMMAND: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=dataclasses.replace(
                WALKING_6_SECONDS_TO_EVERY_STRUCTURE, mule_energy_fraction=mule_energy_fraction
            ),
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == marine_starts

    @pytest.mark.parametrize("started_by_the_plan", [False, True], ids=["in production", "started by the plan"])
    @pytest.mark.parametrize(
        ("mule_energy_reserve", "mule_energy_fraction", "minerals_collected"),
        [
            (0.0, 1.0, [113.4, 226.8, 453.6, 680.4]),
            (50.0, 1.0, [0.0, 1.8, 228.6, 455.4]),
            (0.0, 0.5, [113.4, 225.0, 228.6, 450.0]),
            (50.0, 0.5, [0.0, 1.8, 225.0, 230.4]),
            (0.0, 0.0, [0.0, 0.0, 0.0, 0.0]),
        ],
        ids=["every MULE", "a reserve of 50", "every other MULE", "a reserve of 50, then every other MULE", "none"],
    )
    def test_an_orbital_command_done_within_the_plan_calls_its_mules_when_the_economy_says(
        self,
        mule_energy_reserve: float,
        mule_energy_fraction: float,
        minerals_collected: list[float],
        started_by_the_plan: bool,
    ) -> None:
        """An orbital command done 26 seconds into the plan, in production or morphed by the plan at once, which takes
        25 seconds on 2-second intervals, and nothing else that mines. Of the minerals collected by 58, 90, 154 and 218
        seconds: a MULE mines 225 minerals in 63.5 seconds, the first from 26 seconds, or from 89.5 with a reserve of
        50 energy, and with half the energy spent on MULEs the next comes 127 seconds after it."""
        limits = NOTHING_BUT_UNITS | {UnitTypeId.SCV: 0}
        if started_by_the_plan:
            state = game_start(minerals=150.0, units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1})
            limits = limits | {UnitTypeId.ORBITAL_COMMAND: 1}
        else:
            morphing = UnitCompletion(unit_type=UnitTypeId.ORBITAL_COMMAND, time_left=GameTime(seconds=26))
            state = game_start(
                minerals=0.0,
                units={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
                unit_completions=(morphing,),
            )
        economy = dataclasses.replace(
            WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
            mule_energy_reserve=mule_energy_reserve,
            mule_energy_fraction=mule_energy_fraction,
        )

        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.ORBITAL_COMMAND: 1.0}, half_life=None),
            horizon_seconds=220,
            fluid_after=whole_over_any_horizon,
            economy=economy,
            start_limits=limits,
        )

        collected_by = {
            round((interval.end.time - plan.time).seconds): interval.end.collected_resources.minerals
            for interval in plan.intervals
        }
        assert [collected_by[seconds] for seconds in (58, 90, 154, 218)] == pytest.approx(minerals_collected, abs=0.05)

    def test_with_a_limit_of_no_new_command_center_none_starts(self) -> None:
        """The known plan that starts one at 48 seconds."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 2.0, UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None)
        plan = best_plan(
            game_start(),
            reward,
            horizon_seconds=150,
            grid=TimeGrid.doubling(),
            fluid_after=whole_over_any_horizon,
            start_limits={UnitTypeId.COMMAND_CENTER: 0},
        )
        assert start_seconds(plan, UnitTypeId.COMMAND_CENTER) == []
