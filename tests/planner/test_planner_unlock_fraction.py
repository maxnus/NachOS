"""The build planner's unlock fraction: how much of a requirement must be done before what needs it starts."""

import math

import pytest

from planner_support import (
    TERRAN_MODEL,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    make_best_plan,
    make_game_start_state,
    start_seconds,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import BuildPlan, Reward, TimeGrid
from sc2nachos.extensions.planner._plan_inputs import PlanInputs
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.ids import UnitTypeId, UpgradeId


class TestUnlockFraction:
    @staticmethod
    def _plan_for_medivacs(*, unlock_fraction: float) -> BuildPlan:
        """The best plan for medivacs from a barracks with the resources in hand, a factory's starts fluid throughout:
        a starport needs a factory."""
        state = make_game_start_state(
            minerals=2000.0,
            vespene=1000.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
        )
        return make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MEDIVAC: 1.0}, half_life=None),
            horizon_seconds=240,
            grid=TimeGrid.uniform(GameTime(seconds=10)),
            fluid_after=lambda item: GameTime.ZERO if item is UnitTypeId.FACTORY else None,
            unlock_fraction=unlock_fraction,
        )

    def test_nothing_starts_before_a_whole_structure_granting_its_tech_is_done(self) -> None:
        plan = self._plan_for_medivacs(unlock_fraction=1.0)

        factory_start = start_seconds(plan, UnitTypeId.FACTORY)[0]
        factory_seconds = TERRAN_MODEL.unit_items[UnitTypeId.FACTORY].build_seconds
        assert start_seconds(plan, UnitTypeId.STARPORT)[0] >= factory_start + factory_seconds
        assert start_seconds(plan, UnitTypeId.MEDIVAC) != []

    def test_with_an_unlock_fraction_of_0_any_fraction_of_a_structure_grants_its_tech(self) -> None:
        """The plan makes its medivacs at a starport, on a fraction of a factory too small to be an item of it."""
        plan = self._plan_for_medivacs(unlock_fraction=0.0)

        assert start_seconds(plan, UnitTypeId.FACTORY) == []
        assert start_seconds(plan, UnitTypeId.STARPORT) != []
        assert start_seconds(plan, UnitTypeId.MEDIVAC) != []

    @staticmethod
    def _plan_for_the_second_level(*, unlock_fraction: float) -> BuildPlan:
        """The best plan for the second level of infantry weapons, which needs the first, both fluid: with what the
        second costs and a quarter of the first's, and nothing coming in."""
        first = TERRAN_MODEL.upgrade_items[UpgradeId.TERRAN_INFANTRY_WEAPONS_1]
        second = TERRAN_MODEL.upgrade_items[UpgradeId.TERRAN_INFANTRY_WEAPONS_2]
        state = make_game_start_state(
            minerals=second.cost.minerals + first.cost.minerals / 4,
            vespene=second.cost.vespene + first.cost.vespene / 4,
            units={UnitTypeId.ENGINEERING_BAY: 1, UnitTypeId.ARMORY: 1},
            mineral_fields=0,
        )
        return make_best_plan(
            state,
            Reward(upgrade_weights={UpgradeId.TERRAN_INFANTRY_WEAPONS_2: 1.0}, half_life=None),
            horizon_seconds=400,
            grid=TimeGrid.uniform(GameTime(seconds=20)),
            fluid_after=lambda _: GameTime.ZERO,
            unlock_fraction=unlock_fraction,
        )

    @pytest.mark.parametrize("unlock_fraction", [1.0, 0.0], ids=["the whole of it", "any fraction"])
    def test_an_upgrade_needs_the_unlock_fraction_of_the_upgrade_before_it(self, unlock_fraction: float) -> None:
        """A quarter of the first level lets a quarter of the second start in each interval, too little of the first to
        be an item of the plan. Needing the whole of the first, the plan pays for it, and for what is left of the
        second."""
        plan = self._plan_for_the_second_level(unlock_fraction=unlock_fraction)

        assert (start_seconds(plan, UpgradeId.TERRAN_INFANTRY_WEAPONS_1) != []) == (unlock_fraction == 1.0)
        assert start_seconds(plan, UpgradeId.TERRAN_INFANTRY_WEAPONS_2) != []

    def test_a_higher_unlock_fraction_leaves_less_for_what_it_unlocks(self) -> None:
        """A quarter of the first level, then a half, then the whole of it has to be paid before the second starts."""
        worths = [
            self._plan_for_the_second_level(unlock_fraction=unlock_fraction).reward
            for unlock_fraction in (0.25, 0.5, 1.0)
        ]
        assert worths[0] > worths[1] > worths[2]

    def test_it_adds_whole_numbers_only_where_what_is_needed_may_be_done_in_fractions(self) -> None:
        """A starport needs a factory: whether one is done is a whole number in each interval a fluid factory can be
        done by, and none where every factory starts whole."""
        reward = Reward.from_unit_weights({UnitTypeId.MEDIVAC: 1.0}, half_life=None)
        items = TERRAN_MODEL.items_for(unit_types=reward.unit_types, upgrades=reward.upgrades)
        state = make_game_start_state(units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1})

        def whole_numbers(factory_fluid_after: GameTime, *, unlock_fraction: float) -> int:
            inputs = PlanInputs(
                items=items,
                model=TERRAN_MODEL,
                edge_seconds=TimeGrid.uniform(GameTime(seconds=10)).edge_seconds(GameTime(seconds=100)),
                state=state,
                reward=reward,
                economy=WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
                start_limits={},
                planned_expansions=(),
                fluid_after_seconds=[
                    factory_fluid_after.seconds if item.unit_type is UnitTypeId.FACTORY else math.inf for item in items
                ],
                max_ignored_overrun=0.25,
                unlock_fraction=unlock_fraction,
                spendable_income_fraction=0.5,
            )
            program = PlanProgram(inputs)
            return program.linear_program.integral_count

        every_start_whole = whole_numbers(GameTime.INFINITE, unlock_fraction=0.0)
        assert whole_numbers(GameTime.INFINITE, unlock_fraction=1.0) == every_start_whole
        # A factory fluid from 30 seconds on: three of its ten intervals whole, and one started at 30 is done at 80.
        assert whole_numbers(GameTime(seconds=30), unlock_fraction=0.0) == every_start_whole - 7
        assert whole_numbers(GameTime(seconds=30), unlock_fraction=0.5) == every_start_whole - 7 + 2
