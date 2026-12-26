"""The build planner's reward: weights, weight curves and terms."""

import math
from typing import Any

import numpy as np
import pytest

from sc2nachos import GameTime
from sc2nachos.extensions.planner import Reward, RewardTerm, WeightCurve, WeightSegment
from sc2nachos.gametime import TimeCurve, TimeSeries
from sc2nachos.ids import UnitTypeId, UpgradeId


class TestReward:
    @pytest.mark.parametrize(
        "segments",
        [
            [],
            [WeightSegment(weight=1.0, end_count=10), WeightSegment(weight=2.0)],
            [
                WeightSegment(weight=1.0, end_count=10),
                WeightSegment(weight=0.5, end_count=5),
                WeightSegment(weight=0.0),
            ],
            [WeightSegment(weight=1.0, end_count=10), WeightSegment(weight=0.5, end_count=10)],
            [WeightSegment(weight=1.0, end_count=10), WeightSegment(weight=-0.5, end_count=20)],
        ],
        ids=["no segments", "a weight rising", "a count falling", "the last count not rising", "nothing after less"],
    )
    def test_a_curve_that_is_not_concave_raises(self, segments: list[WeightSegment]) -> None:
        with pytest.raises(ValueError, match="weight curve"):
            WeightCurve(tuple(segments))

    def test_each_unit_past_the_count_the_last_segment_ends_at_is_worth_nothing(self) -> None:
        curve = WeightCurve((WeightSegment(weight=1.0, end_count=30), WeightSegment(weight=0.5, end_count=40)))

        assert curve.worth_per_second_of_count(35) == pytest.approx(30.0 + 0.5 * 5)
        assert curve.worth_per_second_of_count(50) == pytest.approx(30.0 + 0.5 * 10)
        assert curve.worth_per_second_of_count(50, count_factor=0.5) == pytest.approx(15.0 + 0.5 * 5)

    def test_two_curves_of_the_same_segments_are_equal_and_hash_alike(self) -> None:
        segments = (WeightSegment(weight=1.0, end_count=3), WeightSegment(weight=0.5))

        assert WeightCurve(segments) == WeightCurve(segments)
        assert hash(WeightCurve(segments)) == hash(WeightCurve(segments))

    def test_a_weight_that_is_neither_a_number_nor_a_curve_raises(self) -> None:
        segments = [WeightSegment(weight=1.0, end_count=3), WeightSegment(weight=0.5)]
        with pytest.raises(TypeError, match="a number or a WeightCurve"):
            Reward.from_unit_weights({UnitTypeId.MARINE: segments})  # pyright: ignore[reportArgumentType]

    def test_a_constant_curve_is_one_weight_and_one_up_to_a_count_nothing_past_it(self) -> None:
        assert WeightCurve.constant(2.0) == WeightCurve((WeightSegment(weight=2.0),))
        assert WeightCurve.constant(2.0, end_count=8) == WeightCurve((WeightSegment(weight=2.0, end_count=8),))
        assert WeightCurve.constant(2.0, end_count=math.inf) == WeightCurve.constant(2.0)

    def test_a_curve_makes_each_unit_of_a_count_worth_its_segments_weight(self) -> None:
        """Each of the first 30 units 1.0, each of the next 20 0.3, and each one after 0.1."""
        curve = WeightCurve(
            (
                WeightSegment(weight=1.0, end_count=30),
                WeightSegment(weight=0.3, end_count=50),
                WeightSegment(weight=0.1),
            )
        )
        assert curve.worth_per_second_of_count(0) == 0.0
        assert curve.worth_per_second_of_count(20) == pytest.approx(20.0)
        assert curve.worth_per_second_of_count(40) == pytest.approx(30.0 + 3.0)
        assert curve.worth_per_second_of_count(80) == pytest.approx(30.0 + 6.0 + 3.0)
        assert WeightCurve.constant(2.0).worth_per_second_of_count(7) == pytest.approx(14.0)
        assert WeightCurve.constant(2.0, end_count=8).worth_per_second_of_count(20) == pytest.approx(16.0)

    def test_a_count_factor_moves_the_counts_a_curves_segments_end_at(self) -> None:
        curve = WeightCurve((WeightSegment(weight=1.0, end_count=30), WeightSegment(weight=0.3)))
        assert curve.worth_per_second_of_count(40, count_factor=0.5) == pytest.approx(15.0 + 0.3 * 25)
        assert curve.worth_per_second_of_count(40, count_factor=2.0) == pytest.approx(40.0)

    @pytest.mark.parametrize("end_count", [math.inf, 0.0, -1.0, math.nan], ids=["none", "0", "below 0", "no number"])
    def test_a_segment_but_the_last_that_ends_at_no_count_above_0_raises(self, end_count: float) -> None:
        segments = (WeightSegment(weight=1.0, end_count=end_count), WeightSegment(weight=0.5))
        with pytest.raises(ValueError, match="must end at a count"):
            WeightCurve(segments)

    @pytest.mark.parametrize("end_count", [0.0, -1.0, math.nan], ids=["0", "below 0", "no number"])
    def test_a_last_segment_that_ends_at_a_count_not_above_0_raises(self, end_count: float) -> None:
        with pytest.raises(ValueError, match="must end at a count above 0"):
            WeightCurve((WeightSegment(weight=1.0, end_count=end_count),))

    @pytest.mark.parametrize(
        "weight", [np.float64(2.0), np.float32(2.0), np.int64(2)], ids=["float64", "float32", "int64"]
    )
    def test_a_weight_may_be_a_numpy_number(self, weight: float) -> None:
        reward = Reward.from_unit_weights({UnitTypeId.MARINE: weight}, half_life=None)
        assert reward.terms[0].weights == WeightCurve.constant(2.0)

    @pytest.mark.parametrize("end_seconds", [30, 60], ids=["before its start", "at its start"])
    def test_a_term_that_ends_no_later_than_it_starts_raises(self, end_seconds: int) -> None:
        with pytest.raises(ValueError, match="later than it starts"):
            RewardTerm.from_units(UnitTypeId.MARINE, 1.0, start=GameTime(seconds=60), end=GameTime(seconds=end_seconds))

    def test_a_terms_factor_is_1_from_its_start_and_0_from_its_end(self) -> None:
        term = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, start=GameTime(seconds=30), end=GameTime(seconds=60))
        factors = [term.time_factor_at(GameTime(seconds=seconds)) for seconds in (28, 30, 58, 60)]
        assert factors == [0.0, 1.0, 1.0, 0.0]
        assert RewardTerm.from_units(UnitTypeId.MARINE, 1.0).time_factor_at(GameTime(seconds=10_000)) == 1.0

    def test_a_terms_factor_is_what_its_time_factor_gives_between_its_start_and_end(self) -> None:
        """The function is not asked outside them, where it would give a negative factor here."""
        term = RewardTerm.from_units(
            UnitTypeId.MARINE,
            1.0,
            start=GameTime(seconds=30),
            end=GameTime(seconds=60),
            time_factor=lambda time: (time.seconds - 30) / 10,
        )
        factors = [term.time_factor_at(GameTime(seconds=seconds)) for seconds in (20, 30, 50, 60)]
        assert factors == pytest.approx([0.0, 0.0, 2.0, 0.0])

    def test_a_time_dependent_value_passes_as_a_time_factor_and_as_a_count_factor(self) -> None:
        """Pyright checks that it does. A curve from none at 30 seconds to 3 at 60, and a series of 2 a step."""
        rising = TimeCurve([(GameTime(seconds=30), 0.0), (GameTime(seconds=60), 3.0)])
        recorded = TimeSeries(np.full(2000, 2.0), GameTime.ZERO, 2000)
        term = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), time_factor=rising, count_factor=recorded
        )
        assert term.time_factor_at(GameTime(seconds=50)) == pytest.approx(2.0)
        assert term.count_factor_at(GameTime(seconds=50)) == 2.0

    @pytest.mark.parametrize("factor", [-0.5, math.inf, math.nan], ids=["negative", "infinite", "not a number"])
    def test_a_time_factor_that_is_negative_or_not_finite_raises(self, factor: float) -> None:
        term = RewardTerm.from_units(UnitTypeId.MARINE, 1.0, time_factor=lambda _: factor)
        with pytest.raises(ValueError, match="time factor"):
            term.time_factor_at(GameTime(seconds=10))

    def test_a_terms_count_factor_is_what_its_function_gives_and_1_without_one(self) -> None:
        term = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), count_factor=lambda time: time.seconds / 60
        )
        assert term.count_factor_at(GameTime(seconds=90)) == pytest.approx(1.5)
        assert term.count_factor_at(GameTime.ZERO) == 0.0
        assert (
            RewardTerm.from_units(UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0)).count_factor_at(
                GameTime(seconds=90)
            )
            == 1.0
        )

    def test_a_rewards_time_factor_is_what_its_function_gives_and_1_without_one(self) -> None:
        rising = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, time_factor=lambda time: time.seconds / 60)
        assert rising.time_factor_at(GameTime(seconds=90)) == pytest.approx(1.5)
        assert rising.time_factor_at(GameTime.ZERO) == 0.0
        assert Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}).time_factor_at(GameTime(seconds=90)) == 1.0
        a_curve = TimeCurve([(GameTime(seconds=30), 0.0), (GameTime(seconds=60), 3.0)])
        assert Reward(time_factor=a_curve).time_factor_at(GameTime(seconds=50)) == pytest.approx(2.0)

    @pytest.mark.parametrize("factor", [-0.5, math.inf, math.nan], ids=["negative", "infinite", "not a number"])
    def test_a_rewards_time_factor_that_is_negative_or_not_finite_raises(self, factor: float) -> None:
        reward = Reward(time_factor=lambda _: factor)
        with pytest.raises(ValueError, match="a reward's time factor"):
            reward.time_factor_at(GameTime(seconds=10))

    @pytest.mark.parametrize("factor", [-0.5, math.inf, math.nan], ids=["negative", "infinite", "not a number"])
    def test_a_count_factor_that_is_negative_or_not_finite_raises(self, factor: float) -> None:
        term = RewardTerm.from_units(
            UnitTypeId.MARINE, WeightCurve.constant(1.0, end_count=4.0), count_factor=lambda _: factor
        )
        with pytest.raises(ValueError, match="count factor"):
            term.count_factor_at(GameTime(seconds=10))

    @pytest.mark.parametrize(
        "arguments",
        [{"half_life": GameTime.ZERO}, {"terminal_time": GameTime(seconds=-1)}, {"resource_weight": -1e-4}],
        ids=["a half-life of 0", "a negative terminal time", "a negative weight on the stock"],
    )
    def test_a_bad_discount_tail_or_resource_weight_raises(self, arguments: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            Reward(**arguments)

    def test_by_default_a_seconds_worth_halves_over_three_minutes(self) -> None:
        assert Reward().half_life == GameTime(minutes=3)
        assert Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}).half_life == GameTime(minutes=3)

    def test_the_unit_types_it_values_are_those_its_terms_count(self) -> None:
        reward = Reward.from_unit_weights(
            {UnitTypeId.MARINE: 1.0, UnitTypeId.MEDIVAC: WeightCurve.constant(1.0)},
            terms=[
                RewardTerm.from_units(
                    {UnitTypeId.VIKING: 1.0, UnitTypeId.THOR: 2.0}, WeightCurve.constant(1.0, end_count=8.0)
                ),
                RewardTerm.from_units(UnitTypeId.BUNKER, WeightCurve.constant(1.0, end_count=2.0)),
            ],
            half_life=None,
        )
        assert reward.unit_types == {
            UnitTypeId.MARINE,
            UnitTypeId.MEDIVAC,
            UnitTypeId.VIKING,
            UnitTypeId.THOR,
            UnitTypeId.BUNKER,
        }

    def test_the_upgrades_it_values_are_those_weighted_and_those_its_terms_require(self) -> None:
        reward = Reward(
            terms=[RewardTerm.from_units(UnitTypeId.MARINE, 0.3, requirements=[UpgradeId.COMBAT_SHIELD])],
            upgrade_weights={UpgradeId.STIMPACK: 1.0},
            half_life=None,
        )
        assert reward.upgrades == {UpgradeId.COMBAT_SHIELD, UpgradeId.STIMPACK}

    def test_the_unit_types_it_involves_are_those_its_terms_count_and_those_they_require(self) -> None:
        with_an_armory = RewardTerm.from_units(UnitTypeId.HELLION, 0.3, requirements=[UnitTypeId.ARMORY])
        assert with_an_armory.required_unit_types == {UnitTypeId.ARMORY}
        assert with_an_armory.unit_types == {UnitTypeId.HELLION}
        assert Reward(terms=[with_an_armory], half_life=None).unit_types == {UnitTypeId.HELLION, UnitTypeId.ARMORY}

    def test_a_terms_requirements_are_upgrades_and_unit_types_in_one_set(self) -> None:
        requiring = RewardTerm.from_units(
            UnitTypeId.HELLION, 0.3, requirements=[UpgradeId.COMBAT_SHIELD, UnitTypeId.ARMORY, UpgradeId.STIMPACK]
        )
        assert requiring.requirements == {UpgradeId.COMBAT_SHIELD, UnitTypeId.ARMORY, UpgradeId.STIMPACK}
        assert requiring.required_upgrades == {UpgradeId.COMBAT_SHIELD, UpgradeId.STIMPACK}
        assert requiring.required_unit_types == {UnitTypeId.ARMORY}
        reward = Reward(terms=[requiring], half_life=None)
        assert reward.upgrades == {UpgradeId.COMBAT_SHIELD, UpgradeId.STIMPACK}
        assert reward.unit_types == {UnitTypeId.HELLION, UnitTypeId.ARMORY}
        assert RewardTerm.from_units(UnitTypeId.HELLION, 0.3).requirements == frozenset()

    @pytest.mark.parametrize(
        "requirements",
        [{"requirements": [UpgradeId.COMBAT_SHIELD]}, {"requirements": [UnitTypeId.ARMORY]}],
        ids=["an upgrade", "a unit type"],
    )
    def test_a_negative_weight_in_a_term_with_requirements_raises(self, requirements: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="negative"):
            RewardTerm.from_units(UnitTypeId.MARINE, -1.0, **requirements)

    def test_a_term_from_units_takes_one_type_types_counted_together_or_groups_of_them(self) -> None:
        together = {UnitTypeId.MARINE: 1.0, UnitTypeId.MARAUDER: 2.0}
        groups = [{UnitTypeId.MEDIVAC: 8.0}, together]

        assert RewardTerm.from_units(UnitTypeId.MARINE, 1.0).groups == [{UnitTypeId.MARINE: 1.0}]
        assert RewardTerm.from_units(together, 1.0).groups == [together]
        assert RewardTerm.from_units(groups, 1.0).groups == groups
        assert RewardTerm.from_units(UnitTypeId.MARINE, 1.0).weights == WeightCurve.constant(1.0)

    def test_the_unit_types_a_combination_counts_are_those_of_all_its_groups(self) -> None:
        healed = RewardTerm.from_units(
            [{UnitTypeId.MEDIVAC: 8.0}, {UnitTypeId.MARINE: 1.0, UnitTypeId.MARAUDER: 2.0}], 0.3
        )
        assert healed.unit_types == {UnitTypeId.MEDIVAC, UnitTypeId.MARINE, UnitTypeId.MARAUDER}
        assert Reward(terms=[healed], half_life=None).unit_types == healed.unit_types

    def test_a_negative_weight_on_a_combination_raises(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            RewardTerm.from_units([{UnitTypeId.MEDIVAC: 8.0}, {UnitTypeId.MARINE: 1.0}], -0.3)

    def test_a_term_of_no_group_raises(self) -> None:
        with pytest.raises(ValueError, match="group"):
            RewardTerm.from_units([], 0.3)
