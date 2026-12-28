"""The build planner on tiny games whose best plan is known."""

import dataclasses
from collections.abc import Callable

import pytest

from planner_support import (
    FULL_BASE_PLANNED_EXPANSION,
    START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
    TERRAN_MODEL,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    make_best_plan,
    make_game_start_state,
    start_seconds,
    start_seconds_of_units_done_in_time,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import (
    PlanItem,
    ProducerActivity,
    ProductionKind,
    Reward,
    Solver,
    TimeGrid,
    UnitCompletion,
    WorkerBuild,
)
from sc2nachos.ids import UnitTypeId, UpgradeId


class TestKnownPlans:
    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_from_50_minerals_and_twelve_scvs_the_first_depot_starts_at_8_seconds(self, solver: Solver) -> None:
        """The first SCV takes the 50 minerals at once, and the depot's SCV, walking 6 seconds, leaves at 2; a depot
        worth a little gets built as soon as it can be paid."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0, UnitTypeId.SUPPLY_DEPOT: 0.01}, half_life=None)
        plan = make_best_plan(make_game_start_state(), reward, horizon_seconds=40, solver=solver)

        assert start_seconds(plan, UnitTypeId.SCV)[:2] == [0.0, 12.0]
        assert start_seconds(plan, UnitTypeId.SUPPLY_DEPOT)[0] == 8.0

    @pytest.mark.parametrize(
        ("spendable_income_fraction", "first_marine_start"),
        [(0.0, 2.0), (0.25, 2.0), (0.5, 0.0), (1.0, 0.0)],
        ids=["none of the income", "a quarter, short of it", "a half", "all of it"],
    )
    def test_a_start_is_paid_from_the_stock_and_the_spendable_fraction_of_its_intervals_income(
        self, spendable_income_fraction: float, first_marine_start: float
    ) -> None:
        """A marine 10 minerals short at the plan's start, and twelve SCVs that bring in 25.7 in the first interval of
        2 seconds: it starts at once where a fraction of that covers the 10, and waits for the stock at 2 seconds
        where it does not."""
        state = make_game_start_state(
            minerals=40.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            spendable_income_fraction=spendable_income_fraction,
        )

        first = plan.intervals[0]
        assert first.end.collected_resources.minerals - first.start.collected_resources.minerals == pytest.approx(
            25.7, abs=0.05
        )
        assert start_seconds(plan, UnitTypeId.MARINE)[0] == first_marine_start

    @pytest.mark.parametrize(
        ("max_ignored_overrun_fraction", "scv_starts"),
        [(0.0, [0.0, 14.0, 28.0, 42.0]), (0.05, [0.0, 14.0, 28.0, 42.0]), (0.25, [0.0, 12.0, 24.0, 36.0])],
        ids=["none ignored", "less than it runs over", "a quarter of an interval"],
    )
    def test_a_whole_build_running_into_an_interval_by_less_than_the_overrun_ignored_leaves_it_free(
        self, max_ignored_overrun_fraction: float, scv_starts: list[float]
    ) -> None:
        """An SCV's 12.14 seconds run 0.14 into a seventh interval of 2 seconds, 0.07 of it: the next SCV starts in that
        interval if that is ignored, and in the one after if not. Of the SCVs done by the plan's end."""
        plan = make_best_plan(
            make_game_start_state(minerals=1000.0, supply_cap=100.0),
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=60,
            fluid_after=whole_over_any_horizon,
            start_limits=START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
            max_ignored_overrun_fraction=max_ignored_overrun_fraction,
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.SCV) == scv_starts

    def test_every_overrun_is_ignored_with_an_overrun_ignored_of_1(self) -> None:
        """A marine's 17.86 seconds run 1.86 into a ninth interval of 2 seconds: the next starts in it."""
        state = make_game_start_state(
            minerals=1000.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=60,
            max_ignored_overrun_fraction=1.0,
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [0.0, 16.0, 32.0]

    def test_a_fluid_start_keeps_its_producer_busy_for_its_build_time_whatever_overrun_is_ignored(self) -> None:
        worths = [
            make_best_plan(
                make_game_start_state(minerals=1000.0, supply_cap=100.0),
                Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
                horizon_seconds=60,
                fluid_after=lambda _: GameTime.ZERO,
                start_limits=START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
                max_ignored_overrun_fraction=max_ignored_overrun_fraction,
            ).reward
            for max_ignored_overrun_fraction in (0.0, 1.0)
        ]
        assert worths[0] == pytest.approx(worths[1])

    @pytest.mark.parametrize(
        ("max_ignored_overrun_fraction", "next_marine_start"),
        [(0.0, 6.0), (0.25, 4.0)],
        ids=["none ignored", "a quarter"],
    )
    def test_a_build_under_way_running_into_an_interval_by_less_than_the_overrun_ignored_leaves_it_free(
        self, max_ignored_overrun_fraction: float, next_marine_start: float
    ) -> None:
        """A marine 4.2 seconds from done runs 0.2 into the third interval of 2 seconds, a tenth of it."""
        time_left = GameTime(seconds=4.2)
        training = ProducerActivity(
            producer_type=UnitTypeId.BARRACKS,
            time_until_start=GameTime.ZERO,
            time_left=time_left,
            needs_tech_lab=False,
            producer_has_add_on=False,
        )
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=1.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.MARINE, time_left=time_left),),
            producer_activities=(training,),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            max_ignored_overrun_fraction=max_ignored_overrun_fraction,
        )
        assert start_seconds(plan, UnitTypeId.MARINE)[0] == next_marine_start

    @pytest.mark.parametrize(
        ("reactors", "marine_starts"),
        [(0, [0.0, 18.0, 36.0]), (1, [0.0, 0.0, 18.0, 18.0, 36.0, 36.0])],
        ids=["one at a time", "two with a reactor"],
    )
    def test_one_barracks_trains_one_marine_at_a_time_and_two_with_a_reactor(
        self, reactors: int, marine_starts: list[float]
    ) -> None:
        """With no SCV to build more, and too little time for a reactor to pay, over a minute, of the marines done by
        its end: one started later is worth nothing."""
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: reactors},
            mineral_fields=0,
        )
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=60
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == marine_starts

    @pytest.mark.parametrize(("tech_labs", "reactors_started"), [(0, 1), (1, 0)], ids=["free", "with a tech lab"])
    def test_a_barracks_with_a_tech_lab_takes_no_reactor_though_the_plan_makes_no_tech_lab(
        self, tech_labs: int, reactors_started: int
    ) -> None:
        """With no SCV to build more, over three minutes, in which a reactor pays: a reward on marines brings a reactor
        and no tech lab among the plan's items, and the tech lab standing takes the barracks all the same."""
        state = make_game_start_state(
            minerals=2000.0,
            vespene=100.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: tech_labs},
            mineral_fields=0,
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=180,
            fluid_after=whole_over_any_horizon,
        )
        assert [planned.product for planned in plan.items].count(UnitTypeId.REACTOR_BARRACKS) == reactors_started

    @pytest.mark.parametrize(("supply_used", "depots_started"), [(15.0, 1), (20.0, 2)], ids=["at the cap", "over it"])
    def test_supply_over_the_cap_is_made_up_before_a_unit_starts(self, supply_used: float, depots_started: int) -> None:
        """Two barracks make six marines in 90 seconds, which one supply depot's 8 supply takes from 15 of 15, and from
        20 of 15 two: the first leaves 20 of 23."""
        units = {UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 2}
        state = make_game_start_state(minerals=1000.0, supply_used=supply_used, units=units)
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=90,
            fluid_after=whole_over_any_horizon,
        )
        assert len(start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE)) == 6
        assert len(start_seconds(plan, UnitTypeId.SUPPLY_DEPOT)) == depots_started

    @pytest.mark.parametrize(
        "fluid_after", [whole_over_any_horizon, lambda _: GameTime.ZERO], ids=["whole starts", "fluid starts"]
    )
    def test_a_supply_depot_frees_only_what_it_adds_over_the_supply_used(
        self, fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None]
    ) -> None:
        """From 20 of 15 supply, the one supply depot allowed, and no command center, makes it 20 of 23: three marines,
        of the six two barracks make in 90 seconds, and not the eight its supply alone would take."""
        state = make_game_start_state(
            minerals=1000.0, supply_used=20.0, units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 2}
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=90,
            fluid_after=fluid_after,
            start_limits={UnitTypeId.SUPPLY_DEPOT: 1, UnitTypeId.COMMAND_CENTER: 0},
        )
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == pytest.approx(3.0)

    def test_a_unit_in_production_counts_from_the_first_edge_after_it_is_done(self) -> None:
        """With nothing to spend, a marine 9 seconds from done is the plan's only one, alive from the edge at 10, the
        fifth interval's end."""
        marine = UnitCompletion(unit_type=UnitTypeId.MARINE, time_left=GameTime(seconds=9))
        state = make_game_start_state(
            minerals=0.0,
            supply_used=1.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
            unit_completions=(marine,),
        )
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=16
        )
        assert plan.items == ()
        assert [interval.end.units[UnitTypeId.MARINE] for interval in plan.intervals] == [0, 0, 0, 0, 1, 1, 1, 1]

    def test_a_reward_on_hellbats_plans_hellions(self) -> None:
        """A factory with no vespene for a reactor, over a minute: a hellion started at 44 seconds would not be done by
        its end."""
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.FACTORY: 1},
            mineral_fields=0,
        )
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.HELLBAT: 1.0}, half_life=None), horizon_seconds=60
        )
        assert start_seconds(plan, UnitTypeId.HELLION) == [0.0, 22.0]
        assert UnitTypeId.HELLBAT not in plan.intervals[0].end.units

    def test_a_command_center_starts_with_the_fifth_scv_after_uninterrupted_scv_production(self) -> None:
        """SCVs worth more than a command center, which is built as soon as it does not hold one up, on the doubling
        grid, every start whole, a new SCV mining at once. An SCV starts each 272 steps, as in the game: eight of the
        grid's first intervals."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 2.0, UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None)
        plan = make_best_plan(
            make_game_start_state(),
            reward,
            horizon_seconds=150,
            grid=TimeGrid.doubling(),
            fluid_after=whole_over_any_horizon,
            economy=dataclasses.replace(WALKING_6_SECONDS_TO_EVERY_STRUCTURE, initial_harvest_delay=GameTime.ZERO),
            planned_expansions=[FULL_BASE_PLANNED_EXPANSION],
        )

        scv_seconds = GameTime(steps=272).seconds
        assert start_seconds(plan, UnitTypeId.COMMAND_CENTER)[0] == pytest.approx(4 * scv_seconds)
        assert start_seconds(plan, UnitTypeId.SCV)[:5] == pytest.approx([scv_seconds * count for count in range(5)])

    @pytest.mark.parametrize(
        ("walks_there", "depot_done", "scv_start"),
        [(False, 22.0, 74.0), (True, 28.0, 80.0)],
        ids=["its SCV building it", "its SCV walking there first"],
    )
    def test_a_structure_an_scv_builds_is_done_after_any_walk_there_and_keeps_it_until_its_walk_back(
        self, walks_there: bool, depot_done: float, scv_start: float
    ) -> None:
        """The one SCV, with 21.43 seconds of a depot to build and 6 to walk each way, mines from 27.43 seconds, or
        33.43 if it walks there first, and the next SCV's 50 minerals take it 45.65 seconds more, less half its
        interval's."""
        depot = TERRAN_MODEL.unit_items[UnitTypeId.SUPPLY_DEPOT].build_seconds
        build = WorkerBuild(
            unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=depot), builder_walks_there=walks_there
        )
        state = make_game_start_state(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1},
            worker_builds=(build,),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=100,
            fluid_after=whole_over_any_horizon,
        )

        first_with_the_depot = next(
            interval for interval in plan.intervals if interval.end.units[UnitTypeId.SUPPLY_DEPOT] >= 1
        )
        assert first_with_the_depot.end.time == GameTime(seconds=depot_done)
        assert start_seconds(plan, UnitTypeId.SCV) == [scv_start]

    def test_the_plans_intervals_are_its_grids_from_the_state_on(self) -> None:
        """With no field to mine, the state's 50 minerals pay the SCV that starts at once, done 12.1 seconds on: nothing
        is in stock at the first interval's end, and the SCV is alive at the last one's."""
        state = make_game_start_state(time=GameTime(seconds=30), mineral_fields=0)
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None), horizon_seconds=14
        )

        assert plan.time == GameTime(seconds=30)
        assert [interval.start.time for interval in plan.intervals] == [
            GameTime(seconds=seconds) for seconds in range(30, 44, 2)
        ]
        assert [interval.end.time for interval in plan.intervals] == [
            GameTime(seconds=seconds) for seconds in range(32, 46, 2)
        ]
        scv = PlanItem(
            product=UnitTypeId.SCV,
            kind=ProductionKind.TRAIN,
            start=GameTime(seconds=30),
            duration=GameTime(steps=272),
            is_fluid=False,
        )
        assert plan.items == (scv,)
        assert scv.end == GameTime(seconds=30) + GameTime(steps=272)
        assert [interval.duration.seconds for interval in plan.intervals] == pytest.approx([2.0] * 7)
        assert [interval.end.resources.minerals for interval in plan.intervals] == pytest.approx([0.0] * 7, abs=1e-9)
        assert [interval.miners for interval in plan.intervals] == pytest.approx([0.0] * 7, abs=1e-9)
        assert [interval.end.units[UnitTypeId.SCV] for interval in plan.intervals] == [12, 12, 12, 12, 12, 12, 13]

    def test_a_plan_items_duration_is_its_build_time_in_whole_game_steps(self) -> None:
        """A siege tank's 720 steps: the item holds its cost's time, not the seconds the program counts in, which come
        back as 720.0000000000001 steps."""
        state = make_game_start_state(
            minerals=1000.0,
            vespene=1000.0,
            supply_cap=50.0,
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.FACTORY: 1,
                UnitTypeId.TECH_LAB_FACTORY: 1,
            },
        )
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.SIEGE_TANK: 1.0}, half_life=None), horizon_seconds=40
        )

        tanks = [planned for planned in plan.items if planned.product is UnitTypeId.SIEGE_TANK]
        assert tanks
        assert {planned.duration for planned in tanks} == {GameTime(steps=720)}

    def test_on_the_default_grid_a_plans_times_are_whole_game_steps(self) -> None:
        plan = make_best_plan(
            make_game_start_state(),
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=60,
            grid=TimeGrid.doubling(),
        )

        assert all(interval.start.time.is_integer() for interval in plan.intervals)
        assert all(planned.start.is_integer() for planned in plan.items)
        assert plan.intervals[8].start.time == GameTime(steps=272)
