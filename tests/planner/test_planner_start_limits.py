"""The build planner's start limits: the most a plan may start of a type."""

from collections.abc import Callable

import pytest

from planner_support import best_plan, game_start, start_seconds, whole_over_any_horizon
from sc2nachos import GameTime
from sc2nachos.extensions.planner import Reward, Solver
from sc2nachos.ids import UnitTypeId, UpgradeId


class TestStartLimits:
    @pytest.mark.parametrize(
        "fluid_after", [whole_over_any_horizon, lambda _: GameTime.ZERO], ids=["whole starts", "fluid starts"]
    )
    def test_an_item_starts_at_most_its_limit_over_the_plan(
        self, fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None]
    ) -> None:
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)

        without = best_plan(game_start(), reward, horizon_seconds=60, fluid_after=fluid_after)
        limited = best_plan(
            game_start(), reward, horizon_seconds=60, fluid_after=fluid_after, start_limits={UnitTypeId.SCV: 2}
        )

        assert len(start_seconds(without, UnitTypeId.SCV)) > 2
        assert len(start_seconds(limited, UnitTypeId.SCV)) == 2

    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_an_upgrade_with_a_limit_of_none_is_not_researched(self, solver: Solver) -> None:
        state = game_start(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
        )
        reward = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)

        without = best_plan(state, reward, horizon_seconds=120, solver=solver)
        limited = best_plan(state, reward, horizon_seconds=120, start_limits={UpgradeId.STIMPACK: 0}, solver=solver)

        assert start_seconds(without, UpgradeId.STIMPACK) == [0.0]
        assert start_seconds(limited, UpgradeId.STIMPACK) == []

    def test_a_unit_types_limit_is_that_of_the_type_it_counts_as_and_the_lowest_of_them(self) -> None:
        """Twelve SCVs of 15 supply: a supply depot lets a plan for SCVs train more than three."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)

        without = best_plan(game_start(), reward, horizon_seconds=90)
        limited = best_plan(
            game_start(),
            reward,
            horizon_seconds=90,
            start_limits={UnitTypeId.SUPPLY_DEPOT: 5, UnitTypeId.SUPPLY_DEPOT_LOWERED: 0},
        )

        assert start_seconds(without, UnitTypeId.SUPPLY_DEPOT) != []
        assert start_seconds(limited, UnitTypeId.SUPPLY_DEPOT) == []
        assert len(start_seconds(limited, UnitTypeId.SCV)) == 3

    def test_a_limit_on_what_the_plan_would_not_make_does_nothing(self) -> None:
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)
        limits: dict[UnitTypeId | UpgradeId, int] = {
            UnitTypeId.BATTLECRUISER: 0,
            UnitTypeId.ZERGLING: 0,
            UpgradeId.STIMPACK: 0,
        }

        without = best_plan(game_start(), reward, horizon_seconds=60)
        limited = best_plan(game_start(), reward, horizon_seconds=60, start_limits=limits)

        assert limited.items == without.items
        assert limited.reward == without.reward

    def test_a_unit_types_limit_does_not_limit_the_upgrade_whose_id_is_the_same_number(self) -> None:
        """The game's id of a supply depot and of Infernal Pre-Igniter are both 19, and the two are still two keys of
        the limits."""
        assert UnitTypeId.SUPPLY_DEPOT.game_id == UpgradeId.BLUE_FLAME.game_id
        state = game_start(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.FACTORY: 1, UnitTypeId.TECH_LAB_FACTORY: 1},
        )
        reward = Reward(upgrade_weights={UpgradeId.BLUE_FLAME: 1.0}, half_life=None)

        start_limits = {UnitTypeId.SUPPLY_DEPOT: 0, UpgradeId.BLUE_FLAME: 1}
        plan = best_plan(state, reward, horizon_seconds=120, start_limits=start_limits)

        assert [planned.product for planned in plan.items if isinstance(planned.product, UpgradeId)] == [
            UpgradeId.BLUE_FLAME
        ]
