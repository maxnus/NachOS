"""The build planner on tiny games whose best plan is known."""

import dataclasses
import math
from collections.abc import Callable

import numpy as np
import pytest

from planner_support import (
    A_FULL_BASE,
    NOTHING_BUT_UNITS,
    TERRAN_MODEL,
    TWO_SECOND_INTERVALS,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    best_plan,
    game_start,
    start_seconds,
    start_seconds_of_units_done_in_time,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import (
    PlanItem,
    ProducerActivity,
    Reward,
    RewardTerm,
    Solver,
    TimeGrid,
    UnitCompletion,
    WeightCurve,
    WeightSegment,
    WorkerBuild,
)
from sc2nachos.gametime import Interpolation, TimeCurve, TimeDependent, TimeFunction, TimeSeries
from sc2nachos.ids import UnitTypeId, UpgradeId


class TestKnownPlans:
    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_from_50_minerals_and_twelve_scvs_the_first_depot_starts_at_8_seconds(self, solver: Solver) -> None:
        """The first SCV takes the 50 minerals at once, and the depot's SCV, walking 6 seconds, leaves at 2; a depot
        worth a little gets built as soon as it can be paid."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0, UnitTypeId.SUPPLY_DEPOT: 0.01}, half_life=None)
        plan = best_plan(game_start(), reward, horizon_seconds=40, solver=solver)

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
        state = game_start(
            minerals=40.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = best_plan(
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
        ("max_ignored_overrun", "scv_starts"),
        [(0.0, [0.0, 14.0, 28.0, 42.0]), (0.05, [0.0, 14.0, 28.0, 42.0]), (0.25, [0.0, 12.0, 24.0, 36.0])],
        ids=["none ignored", "less than it runs over", "a quarter of an interval"],
    )
    def test_a_whole_build_running_into_an_interval_by_less_than_the_overrun_ignored_leaves_it_free(
        self, max_ignored_overrun: float, scv_starts: list[float]
    ) -> None:
        """An SCV's 12.14 seconds run 0.14 into a seventh interval of 2 seconds, 0.07 of it: the next SCV starts in that
        interval if that is ignored, and in the one after if not. Of the SCVs done by the plan's end."""
        plan = best_plan(
            game_start(minerals=1000.0, supply_cap=100.0),
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=60,
            fluid_after=lambda _: GameTime.INFINITE,
            start_limits=NOTHING_BUT_UNITS,
            max_ignored_overrun=max_ignored_overrun,
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.SCV) == scv_starts

    def test_every_overrun_is_ignored_with_an_overrun_ignored_of_1(self) -> None:
        """A marine's 17.86 seconds run 1.86 into a ninth interval of 2 seconds: the next starts in it."""
        state = game_start(
            minerals=1000.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=60,
            max_ignored_overrun=1.0,
        )
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == [0.0, 16.0, 32.0]

    def test_a_fluid_start_keeps_its_producer_busy_for_its_build_time_whatever_overrun_is_ignored(self) -> None:
        worths = [
            best_plan(
                game_start(minerals=1000.0, supply_cap=100.0),
                Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
                horizon_seconds=60,
                fluid_after=lambda _: GameTime.ZERO,
                start_limits=NOTHING_BUT_UNITS,
                max_ignored_overrun=max_ignored_overrun,
            ).reward
            for max_ignored_overrun in (0.0, 1.0)
        ]
        assert worths[0] == pytest.approx(worths[1])

    @pytest.mark.parametrize(
        ("max_ignored_overrun", "next_marine_start"), [(0.0, 6.0), (0.25, 4.0)], ids=["none ignored", "a quarter"]
    )
    def test_a_build_under_way_running_into_an_interval_by_less_than_the_overrun_ignored_leaves_it_free(
        self, max_ignored_overrun: float, next_marine_start: float
    ) -> None:
        """A marine 4.2 seconds from done runs 0.2 into the third interval of 2 seconds, a tenth of it."""
        time_left = GameTime(seconds=4.2)
        training = ProducerActivity(
            producer_type=UnitTypeId.BARRACKS,
            time_until_start=GameTime.ZERO,
            time_left=time_left,
            needs_tech_lab=False,
        )
        state = game_start(
            minerals=1000.0,
            supply_used=1.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
            unit_completions=(UnitCompletion(unit_type=UnitTypeId.MARINE, time_left=time_left),),
            producer_activities=(training,),
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=40,
            max_ignored_overrun=max_ignored_overrun,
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
        state = game_start(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: reactors},
            mineral_fields=0,
        )
        plan = best_plan(state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=60)
        assert start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE) == marine_starts

    @pytest.mark.parametrize(("tech_labs", "reactors_started"), [(0, 1), (1, 0)], ids=["free", "with a tech lab"])
    def test_a_barracks_with_a_tech_lab_takes_no_reactor_though_the_plan_makes_no_tech_lab(
        self, tech_labs: int, reactors_started: int
    ) -> None:
        """With no SCV to build more, over three minutes, in which a reactor pays: a reward on marines brings a reactor
        and no tech lab among the plan's items, and the tech lab standing takes the barracks all the same."""
        state = game_start(
            minerals=2000.0,
            vespene=100.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: tech_labs},
            mineral_fields=0,
        )
        plan = best_plan(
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
        state = game_start(minerals=1000.0, supply_used=supply_used, units=units)
        plan = best_plan(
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
        state = game_start(minerals=1000.0, supply_used=20.0, units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 2})
        plan = best_plan(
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
        state = game_start(
            minerals=0.0,
            supply_used=1.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
            unit_completions=(marine,),
        )
        plan = best_plan(state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=16)
        assert plan.items == ()
        assert [interval.end.units[UnitTypeId.MARINE] for interval in plan.intervals] == [0, 0, 0, 0, 1, 1, 1, 1]

    def test_a_reward_on_hellbats_plans_hellions(self) -> None:
        """A factory with no vespene for a reactor, over a minute: a hellion started at 44 seconds would not be done by
        its end."""
        state = game_start(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.FACTORY: 1},
            mineral_fields=0,
        )
        plan = best_plan(state, Reward.from_unit_weights({UnitTypeId.HELLBAT: 1.0}, half_life=None), horizon_seconds=60)
        assert start_seconds(plan, UnitTypeId.HELLION) == [0.0, 22.0]
        assert UnitTypeId.HELLBAT not in plan.intervals[0].end.units

    def test_a_command_center_starts_with_the_fifth_scv_after_uninterrupted_scv_production(self) -> None:
        """SCVs worth more than a command center, which is built as soon as it does not hold one up, on the doubling
        grid, every start whole, a new SCV mining at once. An SCV starts each 272 steps, as in the game: eight of the
        grid's first intervals."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 2.0, UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None)
        plan = best_plan(
            game_start(),
            reward,
            horizon_seconds=150,
            grid=TimeGrid.doubling(),
            fluid_after=whole_over_any_horizon,
            economy=dataclasses.replace(WALKING_6_SECONDS_TO_EVERY_STRUCTURE, initial_harvest_delay=GameTime.ZERO),
            planned_expansions=[A_FULL_BASE],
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
        state = game_start(
            minerals=0.0,
            supply_used=1.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1},
            worker_builds=(build,),
        )
        plan = best_plan(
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
        state = game_start(time=GameTime(seconds=30), mineral_fields=0)
        plan = best_plan(state, Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None), horizon_seconds=14)

        assert plan.time == GameTime(seconds=30)
        assert [interval.start.time for interval in plan.intervals] == [
            GameTime(seconds=seconds) for seconds in range(30, 44, 2)
        ]
        assert [interval.end.time for interval in plan.intervals] == [
            GameTime(seconds=seconds) for seconds in range(32, 46, 2)
        ]
        scv = PlanItem(product=UnitTypeId.SCV, start=GameTime(seconds=30), duration=GameTime(steps=272), is_fluid=False)
        assert plan.items == (scv,)
        assert scv.end == GameTime(seconds=30) + GameTime(steps=272)
        assert [interval.duration.seconds for interval in plan.intervals] == pytest.approx([2.0] * 7)
        assert [interval.end.resources.minerals for interval in plan.intervals] == pytest.approx([0.0] * 7, abs=1e-9)
        assert [interval.miners for interval in plan.intervals] == pytest.approx([0.0] * 7, abs=1e-9)
        assert [interval.end.units[UnitTypeId.SCV] for interval in plan.intervals] == [12, 12, 12, 12, 12, 12, 13]

    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_a_unit_counts_as_it_survives_its_loss_rate(self, solver: Solver) -> None:
        """No barracks, so no marine is made: a program HiGHS's presolve solves whole, so Gurobi gets none."""
        state = game_start(units={UnitTypeId.MARINE: 10})
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates={UnitTypeId.MARINE: 0.01},
            solver=solver,
        )
        marines = [interval.end.units[UnitTypeId.MARINE] for interval in plan.intervals]
        assert marines == pytest.approx([10 * math.exp(-0.01 * 2 * k) for k in range(1, 6)])

    @pytest.mark.parametrize(
        "loss_rates",
        [
            {UnitTypeId.SIEGE_TANK: 0.01, UnitTypeId.SIEGE_TANK_SIEGED: 0.002},
            {UnitTypeId.SIEGE_TANK_SIEGED: 0.002, UnitTypeId.SIEGE_TANK: 0.01},
            {UnitTypeId.SIEGE_TANK_SIEGED: 0.01, UnitTypeId.SIEGE_TANK: 0.002},
        ],
        ids=["the higher first", "the higher last", "the higher that of another form"],
    )
    def test_a_unit_types_loss_rate_is_that_of_the_type_it_counts_as_and_the_highest_of_them(
        self, loss_rates: dict[UnitTypeId, float]
    ) -> None:
        """No factory, so no siege tank is made."""
        state = game_start(units={UnitTypeId.SIEGE_TANK: 10})
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.SIEGE_TANK: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates=loss_rates,
        )
        tanks = [interval.end.units[UnitTypeId.SIEGE_TANK] for interval in plan.intervals]
        assert tanks == pytest.approx([10 * math.exp(-0.01 * 2 * k) for k in range(1, 6)])

    @pytest.mark.parametrize(
        "rate",
        [
            TimeFunction(lambda time: 0.01 if time >= GameTime(steps=112) else 0.0),
            TimeCurve([(GameTime.ZERO, 0.0), (GameTime(steps=112), 0.01)], interpolation=Interpolation.STEP),
            TimeSeries(np.where(np.arange(224) >= 112, 0.01, 0.0), GameTime.ZERO, 224),
        ],
        ids=["a function", "a curve", "a recorded series"],
    )
    def test_a_loss_rate_may_depend_on_the_game_time(self, rate: TimeDependent[float]) -> None:
        """No barracks, so no marine is made. None is lost before 5 seconds, 112 game steps, and 1% a second from
        then."""
        state = game_start(units={UnitTypeId.MARINE: 10})
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates={UnitTypeId.MARINE: rate},
        )
        marines = [interval.end.units[UnitTypeId.MARINE] for interval in plan.intervals]
        assert marines == pytest.approx([10, 10, 10 * math.exp(-0.01), 10 * math.exp(-0.03), 10 * math.exp(-0.05)])

    def test_a_loss_rate_that_rises_along_a_line_is_summed_a_game_step_at_a_time(self) -> None:
        """No barracks, so no marine is made. A rate from none to 2% a second over 10 seconds, 224 game steps, read at
        the start of each step."""
        state = game_start(units={UnitTypeId.MARINE: 10})
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates={UnitTypeId.MARINE: TimeCurve([(GameTime.ZERO, 0.0), (GameTime(steps=224), 0.02)])},
        )
        lost_by_the_end = sum(0.02 * step / 224 for step in range(224)) * GameTime(steps=1).seconds
        assert lost_by_the_end == pytest.approx(0.1, rel=0.005)
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == pytest.approx(10 * math.exp(-lost_by_the_end))

    def test_a_loss_rate_is_read_from_the_states_time_on(self) -> None:
        """No barracks, so no marine is made. A plan from 5 seconds, 112 game steps, loses 1% a second throughout by a
        rate of that from 5 seconds on."""
        state = game_start(time=GameTime(steps=112), units={UnitTypeId.MARINE: 10})
        rate = TimeCurve([(GameTime.ZERO, 0.0), (GameTime(steps=112), 0.01)], interpolation=Interpolation.STEP)
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates={UnitTypeId.MARINE: rate},
        )
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == pytest.approx(10 * math.exp(-0.1))

    @pytest.mark.parametrize(
        "grid",
        [TWO_SECOND_INTERVALS, TimeGrid.uniform(GameTime(seconds=10))],
        ids=["intervals shorter than the peak", "an interval holding the peak"],
    )
    def test_a_peak_in_a_loss_rate_is_a_loss_at_once_on_any_grid(self, grid: TimeGrid) -> None:
        """A rate over 28 game steps, 1.25 seconds, from 5 seconds, that loses 30% of the units then alive: of ten
        marines seven, of one done at 3 seconds 0.7, and nothing of one done at 7."""
        peak_start = GameTime(steps=112)
        peak_end = GameTime(steps=140)
        rate_in_the_peak = -math.log(0.7) / (peak_end - peak_start).seconds
        state = game_start(
            units={UnitTypeId.MARINE: 10},
            unit_completions=(
                UnitCompletion(unit_type=UnitTypeId.MARINE, time_left=GameTime(seconds=3)),
                UnitCompletion(unit_type=UnitTypeId.MARINE, time_left=GameTime(seconds=7)),
            ),
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=20,
            grid=grid,
            loss_rates={
                UnitTypeId.MARINE: TimeFunction(lambda time: rate_in_the_peak if peak_start <= time < peak_end else 0.0)
            },
        )
        assert plan.intervals[0].start.units[UnitTypeId.MARINE] == 10
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == pytest.approx(7 + 0.7 + 1)

    def test_a_unit_the_plan_makes_survives_a_loss_rate_of_the_game_time_from_when_it_is_done(self) -> None:
        """50 minerals and none mined: one marine, started at once and done 18 seconds in, lost at 1% a second from
        20 seconds, 448 game steps."""
        state = game_start(supply_used=0.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0)
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=30,
            loss_rates={UnitTypeId.MARINE: TimeFunction(lambda time: 0.01 if time >= GameTime(steps=448) else 0.0)},
        )
        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0]
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == pytest.approx(math.exp(-0.1))

    @pytest.mark.parametrize(
        ("loss_rates", "lost_by_10_seconds"),
        [
            ({UnitTypeId.SIEGE_TANK: TimeFunction(lambda _: 0.002), UnitTypeId.SIEGE_TANK_SIEGED: 0.01}, 0.1),
            ({UnitTypeId.SIEGE_TANK: 0.002, UnitTypeId.SIEGE_TANK_SIEGED: TimeFunction(lambda _: 0.01)}, 0.1),
            (
                {
                    UnitTypeId.SIEGE_TANK: 0.002,
                    UnitTypeId.SIEGE_TANK_SIEGED: TimeCurve(
                        [(GameTime.ZERO, 0.0), (GameTime(steps=112), 0.01)], interpolation=Interpolation.STEP
                    ),
                },
                0.002 * 5 + 0.01 * 5,
            ),
            (
                {
                    UnitTypeId.SIEGE_TANK: TimeFunction(lambda _: 0.002),
                    UnitTypeId.SIEGE_TANK_SIEGED: TimeCurve(
                        [(GameTime.ZERO, 0.0), (GameTime(steps=112), 0.01)], interpolation=Interpolation.STEP
                    ),
                },
                0.002 * 5 + 0.01 * 5,
            ),
        ],
        ids=[
            "a number above a function",
            "a function above a number",
            "a number and a curve, each the higher for a time",
            "a function and a curve, each the higher for a time",
        ],
    )
    def test_of_the_loss_rates_for_one_type_the_higher_at_each_time_is_taken(
        self, loss_rates: dict[UnitTypeId, float | TimeDependent[float]], lost_by_10_seconds: float
    ) -> None:
        state = game_start(units={UnitTypeId.SIEGE_TANK: 10})
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.SIEGE_TANK: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates=loss_rates,
        )
        assert plan.intervals[-1].end.units[UnitTypeId.SIEGE_TANK] == pytest.approx(10 * math.exp(-lost_by_10_seconds))

    @pytest.mark.parametrize("rate", [-0.01, math.inf, math.nan], ids=["negative", "infinite", "not a number"])
    def test_a_loss_rate_that_is_negative_or_not_finite_at_a_game_time_raises(self, rate: float) -> None:
        """From 5 seconds, 112 game steps, which is the time the error names."""
        refused_from = GameTime(steps=112)
        with pytest.raises(ValueError, match="a loss rate must be a number not below 0") as raised:
            best_plan(
                game_start(),
                Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                horizon_seconds=10,
                loss_rates={UnitTypeId.MARINE: TimeFunction(lambda time: rate if time >= refused_from else 0.0)},
            )
        assert f"for MARINE at {refused_from}" in str(raised.value)

    @pytest.mark.parametrize(
        "function_of_one_game_time",
        [lambda _: 0.01, lambda time: 0.01 if time >= GameTime(steps=112) else 0.0],
        ids=["that gives one number", "that compares its time"],
    )
    def test_a_loss_rate_that_is_a_function_not_in_a_time_function_raises(
        self, function_of_one_game_time: Callable[[GameTime], float]
    ) -> None:
        """Pyright refuses it too. A function that raises for the steps it is handed keeps its own error, with a note
        of what was asked of it."""
        with pytest.raises(TypeError) as raised:
            best_plan(
                game_start(),
                Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                horizon_seconds=10,
                loss_rates={UnitTypeId.MARINE: function_of_one_game_time},  # pyright: ignore[reportArgumentType]
            )
        said = "\n".join([str(raised.value), *getattr(raised.value, "__notes__", [])])
        assert "the loss rate of MARINE is asked for every game step of the plan by one call" in said
        assert "a function of one game time goes in a TimeFunction" in said

    def test_a_loss_rate_that_gives_no_numbers_raises(self) -> None:
        """Its function is in a `TimeFunction`, so the error does not say to put it in one."""
        with pytest.raises(TypeError, match="the loss rate of MARINE .* gave an array of object") as raised:
            best_plan(
                game_start(),
                Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                horizon_seconds=10,
                loss_rates={UnitTypeId.MARINE: TimeFunction(lambda _: "none")},  # pyright: ignore[reportArgumentType]
            )
        assert "goes in a TimeFunction" not in str(raised.value)

    def test_a_function_in_a_time_function_is_handed_whole_steps_from_a_state_at_a_whole_step(self) -> None:
        """As a function handed over as it is was, before a rate became a `TimeDependent`: one that indexes a list by
        its time's steps still does."""
        steps_handed: list[object] = []

        def rate_of(time: GameTime) -> float:
            steps_handed.append(time.steps)
            return 0.01

        state = game_start(time=GameTime(steps=224), units={UnitTypeId.MARINE: 10})
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=10,
            loss_rates={UnitTypeId.MARINE: TimeFunction(rate_of)},
        )
        assert steps_handed == list(range(224, 448))
        assert all(isinstance(steps, int | np.integer) for steps in steps_handed)
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == pytest.approx(10 * math.exp(-0.1))

    def test_a_recorded_series_that_covers_fewer_steps_than_the_plan_raises(self) -> None:
        """A plan over 10 seconds reads 224 game steps, and the series holds 200. The series's own error, with a note
        of the unit type it was read for."""
        with pytest.raises(IndexError, match="outside the recorded range") as raised:
            best_plan(
                game_start(),
                Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                horizon_seconds=10,
                loss_rates={UnitTypeId.MARINE: TimeSeries(np.zeros(200), GameTime.ZERO, 200)},
            )
        assert raised.value.__notes__ == [
            "the loss rate of MARINE is asked for every game step of the plan by one call"
        ]

    def test_a_weight_on_types_counted_together_buys_those_that_count(self) -> None:
        """Ten wanted against air, where a marine counts for one and a marauder, which cannot shoot up, for none. Two
        barracks with tech labs make two at a time, and over 40 seconds those started at 36 would not be done."""
        state = game_start(
            minerals=2000.0,
            vespene=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 2, UnitTypeId.TECH_LAB_BARRACKS: 2},
            mineral_fields=0,
        )
        air = RewardTerm.from_units(
            {UnitTypeId.MARINE: 1.0, UnitTypeId.MARAUDER: 0.0}, WeightCurve.constant(1.0, end_count=10.0)
        )
        plan = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 0.01}, terms=[air], half_life=None),
            horizon_seconds=40,
        )
        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0, 0.0, 18.0, 18.0]
        assert start_seconds(plan, UnitTypeId.MARAUDER) == []

    def test_a_weight_up_to_a_count_from_a_time_buys_the_count_by_that_time(self) -> None:
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        floor = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(10.0, end_count=2.0), start=GameTime(seconds=36)
        )

        without = best_plan(
            state, Reward.from_unit_weights({UnitTypeId.SUPPLY_DEPOT: 1.0}, half_life=None), horizon_seconds=40
        )
        held = best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.SUPPLY_DEPOT: 1.0}, terms=[floor], half_life=None),
            horizon_seconds=40,
        )

        assert start_seconds(without, UnitTypeId.MARINE) == []
        assert start_seconds(held, UnitTypeId.MARINE) == [0.0, 18.0]

    def test_a_concave_curve_buys_up_to_where_its_weight_falls_below_nothing(self) -> None:
        state = game_start(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1},
            mineral_fields=0,
        )
        curve = WeightCurve((WeightSegment(weight=1.0, end_count=3), WeightSegment(weight=-0.1)))
        plan = best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: curve}, half_life=None), horizon_seconds=40
        )
        assert len(start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE)) == 3

    def test_a_curve_of_one_piece_is_a_weight_whatever_count_it_runs_to(self) -> None:
        """The piece runs on past its count, so its plan is worth what the weight's is, more than three marines."""
        state = game_start(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1},
            mineral_fields=0,
        )
        by_weight = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)
        by_curve = Reward.from_unit_weights(
            {UnitTypeId.MARINE: WeightCurve((WeightSegment(weight=1.0, end_count=3),))}, half_life=None
        )
        weighted, curved = (best_plan(state, reward, horizon_seconds=40) for reward in (by_weight, by_curve))

        assert curved.reward == pytest.approx(weighted.reward)
        assert len(start_seconds_of_units_done_in_time(curved, UnitTypeId.MARINE)) > 3

    @pytest.mark.parametrize(("end_steps", "worth_steps"), [(238, 204), (272, 238), (290, 272)])
    def test_on_the_default_grid_a_term_that_ends_on_an_edge_is_worth_nothing_in_the_interval_ending_there(
        self, end_steps: int, worth_steps: int
    ) -> None:
        """Ten marines worth 1 a second until a game step, on intervals of 34 steps: each interval counts what its end
        holds, so one that ends as the term does counts nothing, as on a grid of whole seconds. The edges, summed in
        seconds, fall a hair short of their steps, which must not let that interval in."""
        state = game_start(minerals=0.0, units={UnitTypeId.MARINE: 10}, mineral_fields=0, supply_used=10.0)
        reward = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 1.0, end=GameTime(steps=end_steps))],
            half_life=None,
            resource_weight=0.0,
        )
        plan = best_plan(state, reward, horizon_seconds=30, grid=TimeGrid.doubling())

        assert plan.reward == pytest.approx(10 * GameTime(steps=worth_steps).seconds)

    def test_a_plan_items_duration_is_its_build_time_in_whole_game_steps(self) -> None:
        """A siege tank's 720 steps come back from the seconds the program counts in as 720.0000000000001."""
        state = game_start(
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
        plan = best_plan(
            state, Reward.from_unit_weights({UnitTypeId.SIEGE_TANK: 1.0}, half_life=None), horizon_seconds=40
        )

        tanks = [planned for planned in plan.items if planned.product == UnitTypeId.SIEGE_TANK]
        assert tanks
        assert {planned.duration for planned in tanks} == {GameTime(steps=720)}

    def test_on_the_default_grid_a_plans_times_are_whole_game_steps(self) -> None:
        plan = best_plan(
            game_start(),
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=60,
            grid=TimeGrid.doubling(),
        )

        assert all(interval.start.time.is_integer() for interval in plan.intervals)
        assert all(planned.start.is_integer() for planned in plan.items)
        assert plan.intervals[8].start.time == GameTime(steps=272)

    def test_a_term_that_ends_where_another_starts_buys_for_that_time(self) -> None:
        """One marine to afford, which costs while it is alive before 20 seconds and is worth having from then: it
        starts at 2, to be done at 20, where one worth the same throughout starts at once."""
        state = game_start(
            minerals=50.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        from_20_seconds = [
            RewardTerm.from_units(UnitTypeId.MARINE, -1.0, end=GameTime(seconds=20)),
            RewardTerm.from_units(UnitTypeId.MARINE, 1.0, start=GameTime(seconds=20)),
        ]
        throughout = best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=40
        )
        late = best_plan(state, Reward(terms=from_20_seconds, half_life=None), horizon_seconds=40)

        assert start_seconds(throughout, UnitTypeId.MARINE) == [0.0]
        assert start_seconds(late, UnitTypeId.MARINE) == [2.0]

    def test_a_term_is_worth_nothing_from_its_end(self) -> None:
        """One marine to afford, done at 18 and worth 1 a second up to 40: counted at the ends of the intervals of 2
        seconds from 18 to 38, eleven of them, and not at 40."""
        state = game_start(
            minerals=50.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        up_to_40_seconds = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, end=GameTime(seconds=40))
        plan = best_plan(state, Reward(terms=[up_to_40_seconds], half_life=None), horizon_seconds=80)

        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0]
        assert plan.reward == pytest.approx(11 * 2)

    def test_a_curve_between_two_times_is_worth_what_it_gives_between_them(self) -> None:
        """A reactor could make two marines at once and the curve counts one, so one is made, done by 20: worth 1 a
        second from 20 up to 30, at the ends of the five intervals from 20 to 28. The 450 minerals left are worth
        0.0001 each."""
        state = game_start(
            minerals=500.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1},
            mineral_fields=0,
        )
        one_marine = RewardTerm.from_units(
            UnitTypeId.MARINE,
            WeightCurve.constant(1.0, end_count=1.0),
            start=GameTime(seconds=20),
            end=GameTime(seconds=30),
        )
        plan = best_plan(state, Reward(terms=[one_marine], half_life=None), horizon_seconds=40)

        assert len(start_seconds(plan, UnitTypeId.MARINE)) == 1
        assert plan.reward == pytest.approx(5 * 2 + 450 * 1e-4)

    def test_a_term_that_starts_past_the_horizon_is_worth_nothing(self) -> None:
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        too_late = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), start=GameTime(seconds=60)
        )
        plan = best_plan(state, Reward(terms=[too_late], half_life=None), horizon_seconds=40)

        assert plan.items == ()
        assert plan.reward == pytest.approx(500 * 1e-4)

    @pytest.mark.parametrize(
        "a_tenth_of_the_seconds_since_100",
        [
            lambda time: (time.seconds - 100) / 10,
            TimeCurve([(GameTime(seconds=100), 0.0), (GameTime(seconds=140), 4.0)]),
        ],
        ids=["a function", "a curve"],
    )
    def test_a_time_factor_multiplies_what_a_term_is_worth_at_each_game_time(
        self, a_tenth_of_the_seconds_since_100: Callable[[GameTime], float]
    ) -> None:
        """One marine to afford in a state at 100 seconds, done 18 seconds on, each second worth a tenth of the seconds
        since the state: counted at the ends of the intervals of 2 seconds from 18 to 40, which sum to 348, a tenth of
        each over its 2 seconds."""
        state = game_start(
            time=GameTime(seconds=100),
            minerals=50.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
        )
        rising = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, time_factor=a_tenth_of_the_seconds_since_100)
        plan = best_plan(state, Reward(terms=[rising], half_life=None), horizon_seconds=40)

        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0]
        assert plan.reward == pytest.approx(348 / 10 * 2)

    def test_a_time_factor_multiplies_a_curve_between_two_times(self) -> None:
        """The marine of the curve between 20 and 30 seconds, worth three times its 5 intervals of 2 seconds."""
        state = game_start(
            minerals=500.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1},
            mineral_fields=0,
        )
        one_marine = RewardTerm.from_units(
            UnitTypeId.MARINE,
            WeightCurve.constant(1.0, end_count=1.0),
            start=GameTime(seconds=20),
            end=GameTime(seconds=30),
            time_factor=lambda _: 3.0,
        )
        plan = best_plan(state, Reward(terms=[one_marine], half_life=None), horizon_seconds=40)

        assert len(start_seconds(plan, UnitTypeId.MARINE)) == 1
        assert plan.reward == pytest.approx(3 * 5 * 2 + 450 * 1e-4)

    def test_a_term_of_a_time_factor_of_0_is_worth_nothing(self) -> None:
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        never = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), time_factor=lambda _: 0.0
        )
        plan = best_plan(state, Reward(terms=[never], half_life=None), horizon_seconds=40)

        assert plan.items == ()
        assert plan.reward == pytest.approx(500 * 1e-4)

    def test_a_negative_time_factor_raises_where_the_plan_is_made(self) -> None:
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        falling = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, time_factor=lambda time: 1 - time.seconds / 20)
        with pytest.raises(ValueError, match="time factor"):
            best_plan(state, Reward(terms=[falling], half_life=None), horizon_seconds=40)

    def test_a_count_factor_multiplies_the_count_a_weight_runs_up_to(self) -> None:
        """Six marines and nothing to make more with, each worth 1 a second up to a fifth of the seconds gone: at the
        ends of the intervals of 2 seconds, that is 0.4, 0.8 and so on to 6 at 30 seconds, 48 in all, and all 6 at
        each of the five ends after, each over its 2 seconds."""
        state = game_start(minerals=0.0, supply_used=6.0, units={UnitTypeId.MARINE: 6}, mineral_fields=0)
        more_wanted = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=1.0), count_factor=lambda time: time.seconds / 5
        )
        plan = best_plan(state, Reward(terms=[more_wanted], half_life=None), horizon_seconds=40)

        assert plan.items == ()
        assert plan.reward == pytest.approx((48 + 5 * 6) * 2)

    def test_a_count_factor_buys_the_count_it_makes_wanted(self) -> None:
        """One marine is wanted, and two with a count factor of 2, which one barracks has done at 18 and 36."""
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        one, two = (
            best_plan(state, Reward(terms=[wanted], half_life=None), horizon_seconds=40)
            for wanted in (
                RewardTerm.from_units(UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=1.0)),
                RewardTerm.from_units(
                    UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=1.0), count_factor=lambda _: 2.0
                ),
            )
        )

        assert start_seconds(one, UnitTypeId.MARINE) == [0.0]
        assert start_seconds(two, UnitTypeId.MARINE) == [0.0, 18.0]

    def test_a_count_factor_changes_nothing_in_a_curve_of_one_piece(self) -> None:
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        with_one, without = (
            best_plan(state, Reward(terms=[each_worth_one], half_life=None), horizon_seconds=40)
            for each_worth_one in (
                RewardTerm.from_units(UnitTypeId.MARINE, 1.0, count_factor=lambda _: 3.0),
                RewardTerm.from_units(UnitTypeId.MARINE, 1.0),
            )
        )

        assert with_one.reward == pytest.approx(without.reward)
        assert start_seconds(with_one, UnitTypeId.MARINE) == start_seconds(without, UnitTypeId.MARINE)

    def test_a_count_factor_counts_in_what_a_term_that_requires_an_upgrade_could_be_worth(self) -> None:
        """Six marines with combat shield, of which a count of 2 times 4 is wanted, more than there are: what the
        upgrade unlocks is what eight would be worth, so all six count as without the upgrade required."""
        state = game_start(
            minerals=0.0,
            supply_used=6.0,
            units={UnitTypeId.MARINE: 6},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
        )
        required, without = (
            best_plan(state, Reward(terms=[wanted], half_life=None), horizon_seconds=40)
            for wanted in (
                RewardTerm.from_units(
                    UnitTypeId.MARINE,
                    WeightCurve.constant(1.0, end_count=2.0),
                    count_factor=lambda _: 4.0,
                    requirements=[UpgradeId.COMBAT_SHIELD],
                ),
                RewardTerm.from_units(UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=8.0)),
            )
        )

        assert required.reward == pytest.approx(6 * 20 * 2)
        assert without.reward == pytest.approx(required.reward)

    def test_a_negative_count_factor_raises_where_the_plan_is_made(self) -> None:
        state = game_start(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        fewer_wanted = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), count_factor=lambda time: 1 - time.seconds / 20
        )
        with pytest.raises(ValueError, match="count factor"):
            best_plan(state, Reward(terms=[fewer_wanted], half_life=None), horizon_seconds=40)

    def test_terms_that_count_the_same_units_add_up(self) -> None:
        """Two terms of half a weight each are worth what one of the whole weight is."""
        state = game_start(
            minerals=1000.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        halves = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 0.5), RewardTerm.from_units(UnitTypeId.MARINE, 0.5)],
            half_life=None,
        )
        in_two, in_one = (
            best_plan(state, reward, horizon_seconds=40)
            for reward in (halves, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None))
        )

        assert in_two.reward == pytest.approx(in_one.reward)
        assert start_seconds(in_two, UnitTypeId.MARINE) == start_seconds(in_one, UnitTypeId.MARINE)

    def test_a_term_that_requires_an_upgrade_is_worth_nothing_until_it_is_done(self) -> None:
        """Marines worth something with combat shield alone, 300 minerals and 100 vespene with nothing coming in: the
        plan researches it at once, done 78.6 seconds on, and its four marines count from the edge at 80 to the horizon
        at 120, 21 intervals of 2 seconds."""
        state = game_start(
            minerals=300.0,
            vespene=100.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
            mineral_fields=0,
        )
        with_the_shield = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 1.0, requirements=[UpgradeId.COMBAT_SHIELD])],
            half_life=None,
        )
        plan = best_plan(state, with_the_shield, horizon_seconds=120, fluid_after=whole_over_any_horizon)

        assert start_seconds(plan, UpgradeId.COMBAT_SHIELD) == [0.0]
        assert len(start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE)) == 4
        assert plan.reward == pytest.approx(4 * 21 * 2)

    def test_an_upgrade_a_term_requires_starts_whole_where_every_start_is_fluid(self) -> None:
        """A share of the upgrade would unlock that share of all the term could be worth, far more than of its
        marines."""
        state = game_start(
            minerals=300.0,
            vespene=100.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
            mineral_fields=0,
        )
        with_the_shield = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 1.0, requirements=[UpgradeId.COMBAT_SHIELD])],
            half_life=None,
        )
        plan = best_plan(state, with_the_shield, horizon_seconds=120, fluid_after=lambda _: GameTime.ZERO)

        shield = PlanItem(
            product=UpgradeId.COMBAT_SHIELD, start=GameTime.ZERO, duration=GameTime(steps=1760), is_fluid=False
        )
        assert [planned for planned in plan.items if planned.product == UpgradeId.COMBAT_SHIELD] == [shield]
        assert all(planned.is_fluid for planned in plan.items if planned.product == UnitTypeId.MARINE)

    def test_a_term_that_requires_an_upgrade_the_state_has_is_worth_what_its_weight_is(self) -> None:
        state = game_start(
            minerals=300.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
        )
        with_the_shield = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 1.0, requirements=[UpgradeId.COMBAT_SHIELD])],
            half_life=None,
        )
        required, weighted = (
            best_plan(state, reward, horizon_seconds=60)
            for reward in (with_the_shield, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None))
        )

        assert required.reward == pytest.approx(weighted.reward)
        assert start_seconds(required, UnitTypeId.MARINE) == start_seconds(weighted, UnitTypeId.MARINE)

    def test_a_combination_buys_no_more_of_a_group_than_its_scarcest_group_allows(self) -> None:
        """Two medivacs and no starport for more, each healing two marines: four marines are worth something and a
        fifth nothing, so one barracks makes four, done at 18, 36, 54 and 72. Counted at the ends of the intervals of 2
        seconds from then to the horizon at 80, that is 32, 23, 14 and 5 intervals, 74 of 2 seconds, and the 800
        minerals left are worth 0.0001 each."""
        state = game_start(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.MEDIVAC: 2},
            mineral_fields=0,
        )
        healed = RewardTerm.from_units([{UnitTypeId.MEDIVAC: 2.0}, {UnitTypeId.MARINE: 1.0}], 1.0)
        plan = best_plan(
            state, Reward(terms=[healed], half_life=None), horizon_seconds=80, fluid_after=whole_over_any_horizon
        )

        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0, 18.0, 36.0, 54.0]
        assert plan.reward == pytest.approx(74 * 2 + 800 * 1e-4)

    def test_a_combination_buys_the_group_it_is_short_of(self) -> None:
        """Sixteen marines, no barracks for more, and a medivac heals eight: the starport makes two and no third."""
        state = game_start(
            minerals=1000.0,
            vespene=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.STARPORT: 1, UnitTypeId.MARINE: 16},
            mineral_fields=0,
        )
        healed = RewardTerm.from_units([{UnitTypeId.MEDIVAC: 8.0}, {UnitTypeId.MARINE: 1.0}], 1.0)
        plan = best_plan(state, Reward(terms=[healed], half_life=None), horizon_seconds=80)

        assert start_seconds(plan, UnitTypeId.MEDIVAC) == [0.0, 30.0]

    def test_a_combination_up_to_a_count_buys_no_more_than_the_count(self) -> None:
        """Marines enough for three medivacs, of which the first two are worth something."""
        state = game_start(
            minerals=1000.0,
            vespene=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.STARPORT: 1, UnitTypeId.MARINE: 24},
            mineral_fields=0,
        )
        healed = RewardTerm.from_units(
            [{UnitTypeId.MEDIVAC: 8.0}, {UnitTypeId.MARINE: 1.0}], WeightCurve.constant(1.0, end_count=16.0)
        )
        plan = best_plan(state, Reward(terms=[healed], half_life=None), horizon_seconds=100)

        assert start_seconds(plan, UnitTypeId.MEDIVAC) == [0.0, 30.0]

    def test_a_combination_that_requires_an_upgrade_the_state_has_is_worth_what_it_is_without(self) -> None:
        state = game_start(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.MEDIVAC: 2},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
        )
        groups = [{UnitTypeId.MEDIVAC: 2.0}, {UnitTypeId.MARINE: 1.0}]
        required, without = (
            best_plan(state, Reward(terms=[healed], half_life=None), horizon_seconds=80)
            for healed in (
                RewardTerm.from_units(groups, 1.0, requirements=[UpgradeId.COMBAT_SHIELD]),
                RewardTerm.from_units(groups, 1.0),
            )
        )

        assert required.reward == pytest.approx(without.reward)
        assert start_seconds(required, UnitTypeId.MARINE) == start_seconds(without, UnitTypeId.MARINE)
