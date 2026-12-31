"""What a reward's terms buy in a plan: curves, times, factors, requirements and combinations."""

import dataclasses
import math
from collections.abc import Callable

import pytest

from planner_support import (
    FULL_BASE_PLANNED_EXPANSION,
    START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
    TERRAN_MODEL,
    make_best_plan,
    make_game_start_state,
    start_seconds,
    start_seconds_of_units_done_in_time,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import (
    EconomyModel,
    PlanItem,
    ProductionKind,
    Reward,
    RewardTerm,
    TimeGrid,
    WeightCurve,
    WeightSegment,
    WorkerBuild,
)
from sc2nachos.gametime import TimeCurve
from sc2nachos.ids import UnitTypeId, UpgradeId


def _a_tenth_of_the_seconds_since_100(time: GameTime) -> float:
    """A time factor that rises by a tenth a second from 0 at 100 seconds of game time."""
    return (time.seconds - 100) / 10


class TestRewardTermsInAPlan:
    def test_a_weight_on_types_counted_together_buys_those_that_count(self) -> None:
        """Ten wanted against air, where a marine counts for one and a marauder, which cannot shoot up, for none. Two
        barracks with tech labs make two at a time, and over 40 seconds those started at 36 would not be done."""
        state = make_game_start_state(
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
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARAUDER: 0.01}, terms=[air], half_life=None),
            horizon_seconds=40,
        )
        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0, 0.0, 18.0, 18.0]
        assert start_seconds(plan, UnitTypeId.MARAUDER) == []

    def test_a_weight_up_to_a_count_from_a_time_buys_the_count_by_that_time(self) -> None:
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        floor = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(10.0, end_count=2.0), start=GameTime(seconds=36)
        )

        without = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.SUPPLY_DEPOT: 1.0}, half_life=None), horizon_seconds=40
        )
        held = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.SUPPLY_DEPOT: 1.0}, terms=[floor], half_life=None),
            horizon_seconds=40,
        )

        assert start_seconds(without, UnitTypeId.MARINE) == []
        assert start_seconds(held, UnitTypeId.MARINE) == [0.0, 18.0]

    def test_a_concave_curve_buys_up_to_where_its_weight_falls_below_nothing(self) -> None:
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1},
            mineral_fields=0,
        )
        curve = WeightCurve((WeightSegment(weight=1.0, end_count=3), WeightSegment(weight=-0.1)))
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: curve}, half_life=None), horizon_seconds=40
        )
        assert len(start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE)) == 3

    def test_a_curve_whose_last_segment_ends_at_a_count_is_worth_nothing_past_it(self) -> None:
        """Three marines worth 1 a second each and any more nothing: its plan is worth what the plan of a curve with a
        further segment of no weight is, less than the plan of the weight alone."""
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1},
            mineral_fields=0,
        )
        first_three = WeightSegment(weight=1.0, end_count=3)
        weighted, ended, spelled_out = (
            make_best_plan(
                state, Reward.from_unit_weights({UnitTypeId.MARINE: weights}, half_life=None), horizon_seconds=40
            )
            for weights in (1.0, WeightCurve((first_three,)), WeightCurve((first_three, WeightSegment(weight=0.0))))
        )

        assert ended.reward == pytest.approx(spelled_out.reward)
        assert ended.reward < weighted.reward
        assert len(start_seconds_of_units_done_in_time(weighted, UnitTypeId.MARINE)) > 3

    @pytest.mark.parametrize(("end_steps", "worth_steps"), [(238, 204), (272, 238), (290, 272)])
    def test_on_the_default_grid_a_term_that_ends_on_an_edge_is_worth_nothing_in_the_interval_ending_there(
        self, end_steps: int, worth_steps: int
    ) -> None:
        """Ten marines worth 1 a second until a game step, on intervals of 34 steps: each interval counts what its end
        holds, so one that ends as the term does counts nothing, as on a grid of whole seconds. The edges, summed in
        seconds, fall a hair short of their steps, which must not let that interval in."""
        state = make_game_start_state(minerals=0.0, units={UnitTypeId.MARINE: 10}, mineral_fields=0, supply_used=10.0)
        reward = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 1.0, end=GameTime(steps=end_steps))],
            half_life=None,
            resource_weight=0.0,
        )
        plan = make_best_plan(state, reward, horizon_seconds=30, grid=TimeGrid.doubling())

        assert plan.reward == pytest.approx(10 * GameTime(steps=worth_steps).seconds)

    def test_a_term_that_ends_where_another_starts_buys_for_that_time(self) -> None:
        """One marine to afford, which costs while it is alive before 20 seconds and is worth having from then: it
        starts at 2, to be done at 20, where one worth the same throughout starts at once."""
        state = make_game_start_state(
            minerals=50.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        from_20_seconds = [
            RewardTerm.from_units(UnitTypeId.MARINE, -1.0, end=GameTime(seconds=20)),
            RewardTerm.from_units(UnitTypeId.MARINE, 1.0, start=GameTime(seconds=20)),
        ]
        throughout = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=40
        )
        late = make_best_plan(state, Reward(terms=from_20_seconds, half_life=None), horizon_seconds=40)

        assert start_seconds(throughout, UnitTypeId.MARINE) == [0.0]
        assert start_seconds(late, UnitTypeId.MARINE) == [2.0]

    def test_a_term_is_worth_nothing_from_its_end(self) -> None:
        """One marine to afford, done at 18 and worth 1 a second up to 40: counted at the ends of the intervals of 2
        seconds from 18 to 38, eleven of them, and not at 40."""
        state = make_game_start_state(
            minerals=50.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        up_to_40_seconds = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, end=GameTime(seconds=40))
        plan = make_best_plan(state, Reward(terms=[up_to_40_seconds], half_life=None), horizon_seconds=80)

        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0]
        assert plan.reward == pytest.approx(11 * 2)

    def test_a_curve_between_two_times_is_worth_what_it_gives_between_them(self) -> None:
        """A reactor could make two marines at once and the curve counts one, so one is made, done by 20: worth 1 a
        second from 20 up to 30, at the ends of the five intervals from 20 to 28. The 450 minerals left are worth
        0.0001 each."""
        state = make_game_start_state(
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
        plan = make_best_plan(state, Reward(terms=[one_marine], half_life=None), horizon_seconds=40)

        assert len(start_seconds(plan, UnitTypeId.MARINE)) == 1
        assert plan.reward == pytest.approx(5 * 2 + 450 * 1e-4)

    def test_a_term_that_starts_past_the_horizon_is_worth_nothing(self) -> None:
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        too_late = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), start=GameTime(seconds=60)
        )
        plan = make_best_plan(state, Reward(terms=[too_late], half_life=None), horizon_seconds=40)

        assert plan.items == ()
        assert plan.reward == pytest.approx(500 * 1e-4)

    @pytest.mark.parametrize(
        "a_tenth_of_the_seconds_since_100",
        [
            _a_tenth_of_the_seconds_since_100,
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
        state = make_game_start_state(
            time=GameTime(seconds=100),
            minerals=50.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
        )
        rising = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, time_factor=a_tenth_of_the_seconds_since_100)
        plan = make_best_plan(state, Reward(terms=[rising], half_life=None), horizon_seconds=40)

        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0]
        assert plan.reward == pytest.approx(348 / 10 * 2)

    def test_a_rewards_time_factor_multiplies_what_every_second_is_worth(self) -> None:
        """The marine of the test above, the factor the reward's: worth the same 348 tenths over 2 seconds each. On top
        of a half-life of 20 seconds, each interval's seconds are discounted first."""
        state = make_game_start_state(
            time=GameTime(seconds=100),
            minerals=50.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
        )

        rising = Reward.from_unit_weights(
            {UnitTypeId.MARINE: 1.0}, half_life=None, time_factor=_a_tenth_of_the_seconds_since_100
        )
        plan = make_best_plan(state, rising, horizon_seconds=40)
        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0]
        assert plan.reward == pytest.approx(348 / 10 * 2)

        halving = dataclasses.replace(rising, half_life=GameTime(seconds=20))
        decay = math.log(2) / 20
        discounted = sum(
            end / 10 * (math.exp(-decay * (end - 2)) - math.exp(-decay * end)) / decay for end in range(18, 42, 2)
        )
        assert make_best_plan(state, halving, horizon_seconds=40).reward == pytest.approx(discounted)

    def test_nothing_is_worth_anything_while_a_rewards_time_factor_is_0(self) -> None:
        """A marine and combat shield count from 30 seconds on alone: the marine, done at 18, for the 10 seconds to the
        horizon, as with a term that starts at 30. With the factor 0 to the horizon, a plan makes nothing."""
        state = make_game_start_state(
            minerals=50.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1},
            mineral_fields=0,
        )

        def nothing_before_30_seconds(time: GameTime) -> float:
            return 0.0 if time <= GameTime(seconds=30) else 1.0

        counted_late = Reward.from_unit_weights(
            {UnitTypeId.MARINE: 1.0}, half_life=None, resource_weight=0.0, time_factor=nothing_before_30_seconds
        )
        starting_late = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 1.0, start=GameTime(seconds=31))],
            half_life=None,
            resource_weight=0.0,
        )
        assert make_best_plan(state, counted_late, horizon_seconds=40).reward == pytest.approx(10.0)
        assert make_best_plan(state, starting_late, horizon_seconds=40).reward == pytest.approx(10.0)

        never = Reward.from_unit_weights(
            {UnitTypeId.MARINE: 1.0}, upgrade_weights={UpgradeId.COMBAT_SHIELD: 5.0}, time_factor=lambda _: 0.0
        )
        plan = make_best_plan(state, never, horizon_seconds=40)
        assert plan.items == ()
        assert plan.reward == pytest.approx(50 * 1e-4)

    def test_a_time_factor_multiplies_a_curve_between_two_times(self) -> None:
        """The marine of the curve between 20 and 30 seconds, worth three times its 5 intervals of 2 seconds."""
        state = make_game_start_state(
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
        plan = make_best_plan(state, Reward(terms=[one_marine], half_life=None), horizon_seconds=40)

        assert len(start_seconds(plan, UnitTypeId.MARINE)) == 1
        assert plan.reward == pytest.approx(3 * 5 * 2 + 450 * 1e-4)

    def test_a_term_of_a_time_factor_of_0_is_worth_nothing(self) -> None:
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        never = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), time_factor=lambda _: 0.0
        )
        plan = make_best_plan(state, Reward(terms=[never], half_life=None), horizon_seconds=40)

        assert plan.items == ()
        assert plan.reward == pytest.approx(500 * 1e-4)

    def test_a_negative_time_factor_raises_where_the_plan_is_made(self) -> None:
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        falling = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, time_factor=lambda time: 1 - time.seconds / 20)
        with pytest.raises(ValueError, match="time factor"):
            make_best_plan(state, Reward(terms=[falling], half_life=None), horizon_seconds=40)

    def test_a_count_factor_multiplies_the_count_a_weight_runs_up_to(self) -> None:
        """Six marines and nothing to make more with, each worth 1 a second up to a fifth of the seconds gone: at the
        ends of the intervals of 2 seconds, that is 0.4, 0.8 and so on to 6 at 30 seconds, 48 in all, and all 6 at
        each of the five ends after, each over its 2 seconds."""
        state = make_game_start_state(minerals=0.0, supply_used=6.0, units={UnitTypeId.MARINE: 6}, mineral_fields=0)
        more_wanted = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=1.0), count_factor=lambda time: time.seconds / 5
        )
        plan = make_best_plan(state, Reward(terms=[more_wanted], half_life=None), horizon_seconds=40)

        assert plan.items == ()
        assert plan.reward == pytest.approx((48 + 5 * 6) * 2)

    def test_a_count_factor_buys_the_count_it_makes_wanted(self) -> None:
        """One marine is wanted, and two with a count factor of 2, which one barracks has done at 18 and 36."""
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        one, two = (
            make_best_plan(state, Reward(terms=[wanted], half_life=None), horizon_seconds=40)
            for wanted in (
                RewardTerm.from_units(UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=1.0)),
                RewardTerm.from_units(
                    UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=1.0), count_factor=lambda _: 2.0
                ),
            )
        )

        assert start_seconds(one, UnitTypeId.MARINE) == [0.0]
        assert start_seconds(two, UnitTypeId.MARINE) == [0.0, 18.0]

    def test_a_count_factor_changes_nothing_in_a_curve_of_one_segment(self) -> None:
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        with_one, without = (
            make_best_plan(state, Reward(terms=[each_worth_one], half_life=None), horizon_seconds=40)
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
        state = make_game_start_state(
            minerals=0.0,
            supply_used=6.0,
            units={UnitTypeId.MARINE: 6},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
        )
        required, without = (
            make_best_plan(state, Reward(terms=[wanted], half_life=None), horizon_seconds=40)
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
        state = make_game_start_state(
            minerals=500.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        fewer_wanted = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), count_factor=lambda time: 1 - time.seconds / 20
        )
        with pytest.raises(ValueError, match="count factor"):
            make_best_plan(state, Reward(terms=[fewer_wanted], half_life=None), horizon_seconds=40)

    def test_terms_that_count_the_same_units_add_up(self) -> None:
        """Two terms of half a weight each are worth what one of the whole weight is."""
        state = make_game_start_state(
            minerals=1000.0, supply_used=0.0, supply_cap=100.0, units={UnitTypeId.BARRACKS: 1}, mineral_fields=0
        )
        halves = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 0.5), RewardTerm.from_units(UnitTypeId.MARINE, 0.5)],
            half_life=None,
        )
        in_two, in_one = (
            make_best_plan(state, reward, horizon_seconds=40)
            for reward in (halves, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None))
        )

        assert in_two.reward == pytest.approx(in_one.reward)
        assert start_seconds(in_two, UnitTypeId.MARINE) == start_seconds(in_one, UnitTypeId.MARINE)

    def test_a_term_that_requires_an_upgrade_is_worth_nothing_until_it_is_done(self) -> None:
        """Marines worth something with combat shield alone, 300 minerals and 100 vespene with nothing coming in: the
        plan researches it at once, done 78.6 seconds on, and its four marines count from the edge at 80 to the horizon
        at 120, 21 intervals of 2 seconds."""
        state = make_game_start_state(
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
        plan = make_best_plan(state, with_the_shield, horizon_seconds=120, fluid_after=whole_over_any_horizon)

        assert start_seconds(plan, UpgradeId.COMBAT_SHIELD) == [0.0]
        assert len(start_seconds_of_units_done_in_time(plan, UnitTypeId.MARINE)) == 4
        assert plan.reward == pytest.approx(4 * 21 * 2)

    def test_an_upgrade_a_term_requires_starts_whole_where_every_start_is_fluid(self) -> None:
        """A share of the upgrade would unlock that share of all the term could be worth, far more than of its
        marines."""
        state = make_game_start_state(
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
        plan = make_best_plan(state, with_the_shield, horizon_seconds=120, fluid_after=lambda _: GameTime.ZERO)

        shield = PlanItem(
            product=UpgradeId.COMBAT_SHIELD,
            kind=ProductionKind.RESEARCH,
            start=GameTime.ZERO,
            duration=GameTime(steps=1760),
            is_fluid=False,
        )
        assert [planned for planned in plan.items if planned.product is UpgradeId.COMBAT_SHIELD] == [shield]
        assert all(planned.is_fluid for planned in plan.items if planned.product is UnitTypeId.MARINE)

    def test_a_term_that_requires_an_upgrade_the_state_has_is_worth_what_its_weight_is(self) -> None:
        state = make_game_start_state(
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
            make_best_plan(state, reward, horizon_seconds=60)
            for reward in (with_the_shield, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None))
        )

        assert required.reward == pytest.approx(weighted.reward)
        assert start_seconds(required, UnitTypeId.MARINE) == start_seconds(weighted, UnitTypeId.MARINE)

    def test_a_term_that_requires_a_unit_type_is_worth_nothing_until_one_is_alive(self) -> None:
        """An armory for 150 of the 450 minerals, started after the SCV's walk of 6 seconds and done by the edge at 54,
        and a hellion for each 100 left, done by 22, 44 and 66. Counted at the ends of the intervals of 2 seconds from
        54 to the horizon at 120: two hellions at 6 of them and three at 28."""
        state = make_game_start_state(
            minerals=450.0,
            vespene=100.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.FACTORY: 1},
            mineral_fields=0,
            free_geysers=0,
        )
        with_an_armory = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.HELLION, 1.0, requirements=[UnitTypeId.ARMORY])],
            half_life=None,
            resource_weight=0.0,
        )
        plan = make_best_plan(state, with_an_armory, horizon_seconds=120, fluid_after=whole_over_any_horizon)

        assert start_seconds(plan, UnitTypeId.ARMORY) == [6.0]
        assert len(start_seconds(plan, UnitTypeId.HELLION)) == 3
        assert plan.reward == pytest.approx((6 * 2 + 28 * 3) * 2)

    def test_a_fraction_of_a_unit_type_a_term_requires_unlocks_nothing(self) -> None:
        """Vespene for half an armory and no geyser for more, with every start fluid: half an armory is no armory, so
        the hellions are worth nothing."""
        state = make_game_start_state(
            minerals=450.0,
            vespene=TERRAN_MODEL.unit_items[UnitTypeId.ARMORY].cost.vespene / 2,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.FACTORY: 1},
            mineral_fields=0,
            free_geysers=0,
        )
        with_an_armory = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.HELLION, 1.0, requirements=[UnitTypeId.ARMORY])],
            half_life=None,
            resource_weight=0.0,
        )
        plan = make_best_plan(state, with_an_armory, horizon_seconds=120, fluid_after=lambda _: GameTime.ZERO)

        assert plan.reward == pytest.approx(0.0, abs=1e-6)

    def test_a_term_that_requires_a_unit_type_the_state_has_is_worth_what_its_weight_is(self) -> None:
        """A hellbat counts as a hellion, and a term that requires both requires one type."""
        state = make_game_start_state(
            minerals=450.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 1, UnitTypeId.FACTORY: 1, UnitTypeId.ARMORY: 1, UnitTypeId.HELLION: 1},
            mineral_fields=0,
        )
        requiring = RewardTerm.from_units(
            UnitTypeId.HELLION, 1.0, requirements=[UnitTypeId.ARMORY, UnitTypeId.HELLION, UnitTypeId.HELLBAT]
        )
        required, weighted = (
            make_best_plan(state, reward, horizon_seconds=60)
            for reward in (
                Reward(terms=[requiring], half_life=None),
                Reward.from_unit_weights({UnitTypeId.HELLION: 1.0}, half_life=None),
            )
        )

        assert required.reward == pytest.approx(weighted.reward)

    def test_a_term_that_requires_a_unit_type_terran_does_not_make_raises(self) -> None:
        requiring = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, requirements=[UnitTypeId.SPAWNING_POOL])
        with pytest.raises(ValueError, match="cannot make SPAWNING_POOL"):
            make_best_plan(make_game_start_state(), Reward(terms=[requiring], half_life=None), horizon_seconds=10)

    def test_a_combination_buys_no_more_of_a_group_than_its_scarcest_group_allows(self) -> None:
        """Two medivacs and no starport for more, each healing two marines: four marines are worth something and a
        fifth nothing, so one barracks makes four, done at 18, 36, 54 and 72. Counted at the ends of the intervals of 2
        seconds from then to the horizon at 80, that is 32, 23, 14 and 5 intervals, 74 of 2 seconds, and the 800
        minerals left are worth 0.0001 each."""
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.MEDIVAC: 2},
            mineral_fields=0,
        )
        healed = RewardTerm.from_units([{UnitTypeId.MEDIVAC: 2.0}, {UnitTypeId.MARINE: 1.0}], 1.0)
        plan = make_best_plan(
            state, Reward(terms=[healed], half_life=None), horizon_seconds=80, fluid_after=whole_over_any_horizon
        )

        assert start_seconds(plan, UnitTypeId.MARINE) == [0.0, 18.0, 36.0, 54.0]
        assert plan.reward == pytest.approx(74 * 2 + 800 * 1e-4)

    def test_a_combination_buys_the_group_it_is_short_of(self) -> None:
        """Sixteen marines, no barracks for more, and a medivac heals eight: the starport makes two and no third."""
        state = make_game_start_state(
            minerals=1000.0,
            vespene=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.STARPORT: 1, UnitTypeId.MARINE: 16},
            mineral_fields=0,
        )
        healed = RewardTerm.from_units([{UnitTypeId.MEDIVAC: 8.0}, {UnitTypeId.MARINE: 1.0}], 1.0)
        plan = make_best_plan(state, Reward(terms=[healed], half_life=None), horizon_seconds=80)

        assert start_seconds(plan, UnitTypeId.MEDIVAC) == [0.0, 30.0]

    def test_a_combination_up_to_a_count_buys_no_more_than_the_count(self) -> None:
        """Marines enough for three medivacs, of which the first two are worth something."""
        state = make_game_start_state(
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
        plan = make_best_plan(state, Reward(terms=[healed], half_life=None), horizon_seconds=100)

        assert start_seconds(plan, UnitTypeId.MEDIVAC) == [0.0, 30.0]

    def test_a_combination_that_requires_an_upgrade_the_state_has_is_worth_what_it_is_without(self) -> None:
        state = make_game_start_state(
            minerals=1000.0,
            supply_used=0.0,
            supply_cap=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.MEDIVAC: 2},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
        )
        groups = [{UnitTypeId.MEDIVAC: 2.0}, {UnitTypeId.MARINE: 1.0}]
        required, without = (
            make_best_plan(state, Reward(terms=[healed], half_life=None), horizon_seconds=80)
            for healed in (
                RewardTerm.from_units(groups, 1.0, requirements=[UpgradeId.COMBAT_SHIELD]),
                RewardTerm.from_units(groups, 1.0),
            )
        )

        assert required.reward == pytest.approx(without.reward)
        assert start_seconds(required, UnitTypeId.MARINE) == start_seconds(without, UnitTypeId.MARINE)

    def test_a_term_counts_each_mineral_field_until_it_runs_out(self) -> None:
        """Two fields for 100 seconds, of which one is mined out in 71 seconds: it is there at the ends of the first 35
        intervals of 2 seconds."""
        minerals_mined_in_71_seconds = 71 * EconomyModel().minerals_per_full_field_second
        state = make_game_start_state(
            mineral_fields=2, mineral_field_contents=(5000.0, minerals_mined_in_71_seconds), free_geysers=0
        )
        fields = RewardTerm.from_units(UnitTypeId.MINERAL_FIELD, 1.0)
        plan = make_best_plan(
            state,
            Reward(terms=[fields], half_life=None, resource_weight=0.0),
            horizon_seconds=100,
            start_limits=START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
        )

        assert plan.reward == pytest.approx(100 + 70)

    @pytest.mark.parametrize("requirements", [(), (UpgradeId.COMBAT_SHIELD,)], ids=["alone", "requiring an upgrade"])
    def test_a_term_counts_a_new_bases_mineral_fields_once_workers_have_walked_there(
        self, requirements: tuple[UpgradeId, ...]
    ) -> None:
        """Eight fields for 30 seconds, and eight more from 15: 5 until the command center is done and 10 to walk there.
        The interval that ends at 15 counts them too, as it counts a unit done by its end. It is worth as much where it
        requires an upgrade the state has."""
        state = make_game_start_state(
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.COMMAND_CENTER,
                    time_left=GameTime(seconds=5),
                    builder_walks_there=False,
                    mineral_fields_added=8,
                ),
            ),
        )
        fields = RewardTerm.from_units(UnitTypeId.MINERAL_FIELD, 1.0, requirements=requirements)
        plan = make_best_plan(
            state,
            Reward(terms=[fields], half_life=None, resource_weight=0.0),
            horizon_seconds=30,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            economy=EconomyModel(new_base_walk_time=GameTime(seconds=10)),
            start_limits=START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
        )

        assert plan.reward == pytest.approx(8 * 30 + 8 * 16)

    @pytest.mark.parametrize(
        ("room_for_scvs", "command_center_starts"),
        [({UnitTypeId.MINERAL_FIELD: 2.5}, [6.0]), ({UnitTypeId.COMMAND_CENTER: 20.0}, [])],
        ids=["by the mineral field", "by the command center"],
    )
    def test_scvs_worth_something_by_the_mineral_field_buy_a_new_base_once_theirs_is_mined_out(
        self, room_for_scvs: dict[UnitTypeId, float], command_center_starts: list[float]
    ) -> None:
        """Sixteen SCVs at a command center with no field left. A new base is done too late to mine what it costs, so
        that it is worth starting only for the SCVs, and then as soon as one has walked there, in 6 seconds."""
        state = make_game_start_state(
            minerals=400.0,
            supply_used=16.0,
            supply_cap=16.0,
            units={UnitTypeId.SCV: 16, UnitTypeId.COMMAND_CENTER: 1},
            mineral_fields=0,
            free_geysers=0,
        )
        scvs = RewardTerm.from_units([{UnitTypeId.SCV: 1.0}, room_for_scvs], 1.0)
        plan = make_best_plan(
            state,
            Reward(terms=[scvs], half_life=None),
            horizon_seconds=100,
            planned_expansions=[FULL_BASE_PLANNED_EXPANSION],
        )

        assert start_seconds(plan, UnitTypeId.COMMAND_CENTER) == command_center_starts

    @pytest.mark.parametrize("requirements", [(), (UpgradeId.COMBAT_SHIELD,)], ids=["alone", "requiring an upgrade"])
    @pytest.mark.parametrize("cancellable_types", [(), (UnitTypeId.REFINERY,)], ids=["kept", "cancellable"])
    def test_a_term_counts_geysers_with_a_refinery_and_without_and_a_new_bases_once_it_is_done(
        self, requirements: tuple[UpgradeId, ...], cancellable_types: tuple[UnitTypeId, ...]
    ) -> None:
        """Three geysers for 30 seconds, one free, one with a refinery and one with a refinery going up, and two more
        from the interval that ends at 5, when the command center is done. A second refinery, which has no vespene left,
        counts for none. It is worth as much where the plan may cancel the refinery going up, whose geyser would be
        free."""
        state = make_game_start_state(
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.REFINERY: 2},
            upgrades=frozenset({UpgradeId.COMBAT_SHIELD}),
            gas_buildings_with_vespene=1,
            free_geysers=1,
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.REFINERY, time_left=GameTime(seconds=9), builder_walks_there=False, unit_id=1
                ),
                WorkerBuild(
                    unit_type=UnitTypeId.COMMAND_CENTER,
                    time_left=GameTime(seconds=5),
                    builder_walks_there=False,
                    mineral_fields_added=8,
                    geysers_added=2,
                ),
            ),
        )
        geysers = RewardTerm.from_units(UnitTypeId.VESPENE_GEYSER, 1.0, requirements=requirements)
        plan = make_best_plan(
            state,
            Reward(terms=[geysers], half_life=None, resource_weight=0.0),
            horizon_seconds=30,
            grid=TimeGrid.uniform(GameTime(seconds=1)),
            cancellable_types=cancellable_types,
        )

        assert plan.reward == pytest.approx(3 * 30 + 2 * 26)

    def test_a_term_counts_mineral_fields_and_geysers_together(self) -> None:
        """Room for 22 SCVs at eight fields and two geysers, two a field and three a geyser, of 30."""
        state = make_game_start_state(supply_used=30.0, supply_cap=30.0, units={UnitTypeId.SCV: 30})
        scvs = RewardTerm.from_units(
            [{UnitTypeId.SCV: 1.0}, {UnitTypeId.MINERAL_FIELD: 2.0, UnitTypeId.VESPENE_GEYSER: 3.0}], 1.0
        )
        plan = make_best_plan(state, Reward(terms=[scvs], half_life=None, resource_weight=0.0), horizon_seconds=10)

        assert plan.reward == pytest.approx(22 * 10)

    @pytest.mark.parametrize(
        ("resource_type", "seconds_counted"),
        [(UnitTypeId.MINERAL_FIELD, 8 * 90 - 70 + 8 * 70), (UnitTypeId.VESPENE_GEYSER, 2 * 90 + 2 * 70)],
        ids=["mineral fields", "geysers"],
    )
    def test_a_term_counts_the_fields_and_geysers_there_are_at_the_horizon_for_the_terminal_time(
        self, resource_type: UnitTypeId, seconds_counted: float
    ) -> None:
        """Three intervals of 10 seconds, the last counting for 60 more. A command center done at 25, with no walk to
        its fields, brings eight fields and two geysers, which count for those 70 seconds, as the command center does.
        One of the eight fields the state has is mined out at 25, and counts for none of the 70."""
        seconds_left_by_field = (1000.0,) * 7 + (25.0,)
        minerals_per_second = EconomyModel().minerals_per_full_field_second
        state = make_game_start_state(
            mineral_field_contents=tuple(seconds * minerals_per_second for seconds in seconds_left_by_field),
            worker_builds=(
                WorkerBuild(
                    unit_type=UnitTypeId.COMMAND_CENTER,
                    time_left=GameTime(seconds=25),
                    builder_walks_there=False,
                    mineral_fields_added=8,
                    geysers_added=2,
                ),
            ),
        )
        counted = RewardTerm.from_units(resource_type, 1.0)
        plan = make_best_plan(
            state,
            Reward(terms=[counted], half_life=None, resource_weight=0.0, terminal_time=GameTime(seconds=60)),
            horizon_seconds=30,
            grid=TimeGrid.uniform(GameTime(seconds=10)),
            economy=EconomyModel(new_base_walk_time=GameTime.ZERO),
            start_limits=START_LIMITS_OF_NO_ECONOMY_STRUCTURES,
        )

        assert plan.reward == pytest.approx(seconds_counted)

    @pytest.mark.parametrize(
        ("other_type", "resource_type"),
        [
            (UnitTypeId.MINERAL_FIELD_RICH, UnitTypeId.MINERAL_FIELD),
            (UnitTypeId.VESPENE_GEYSER_RICH, UnitTypeId.VESPENE_GEYSER),
        ],
    )
    def test_a_term_that_counts_another_type_of_mineral_field_or_geyser_raises(
        self, other_type: UnitTypeId, resource_type: UnitTypeId
    ) -> None:
        with pytest.raises(
            ValueError, match=f"counts {resource_type.name} for every kind of it, not {other_type.name}"
        ):
            RewardTerm.from_units(other_type, 1.0)

    @pytest.mark.parametrize(
        "resource_type", [UnitTypeId.MINERAL_FIELD, UnitTypeId.MINERAL_FIELD_RICH, UnitTypeId.VESPENE_GEYSER]
    )
    def test_a_term_that_requires_a_mineral_field_or_a_geyser_raises(self, resource_type: UnitTypeId) -> None:
        with pytest.raises(ValueError, match=f"not require {resource_type.name}$"):
            RewardTerm.from_units(UnitTypeId.SCV, 1.0, requirements=[resource_type])
