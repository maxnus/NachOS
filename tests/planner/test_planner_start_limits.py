"""The build planner's start limits: the most a plan may start of a type."""

from collections.abc import Callable

import pytest

from planner_support import (
    FULL_BASE_PLANNED_EXPANSION,
    make_best_plan,
    make_game_start_state,
    start_seconds,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import Reward, Solver, TimeGrid
from sc2nachos.ids import UnitTypeId, UpgradeId


class TestStartLimits:
    @pytest.mark.parametrize(
        "fluid_after", [whole_over_any_horizon, lambda _: GameTime.ZERO], ids=["whole starts", "fluid starts"]
    )
    def test_an_item_starts_at_most_its_limit_over_the_plan(
        self, fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None]
    ) -> None:
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)

        without = make_best_plan(make_game_start_state(), reward, horizon_seconds=60, fluid_after=fluid_after)
        limited = make_best_plan(
            make_game_start_state(),
            reward,
            horizon_seconds=60,
            fluid_after=fluid_after,
            start_limits={UnitTypeId.SCV: 2},
        )

        assert len(start_seconds(without, UnitTypeId.SCV)) > 2
        assert len(start_seconds(limited, UnitTypeId.SCV)) == 2

    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_an_upgrade_with_a_limit_of_none_is_not_researched(self, solver: Solver) -> None:
        state = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
        )
        reward = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)

        without = make_best_plan(state, reward, horizon_seconds=120, solver=solver)
        limited = make_best_plan(
            state, reward, horizon_seconds=120, start_limits={UpgradeId.STIMPACK: 0}, solver=solver
        )

        assert start_seconds(without, UpgradeId.STIMPACK) == [0.0]
        assert start_seconds(limited, UpgradeId.STIMPACK) == []

    def test_a_unit_types_limit_is_that_of_the_type_it_counts_as_and_the_lowest_of_them(self) -> None:
        """Twelve SCVs of 15 supply: a supply depot lets a plan for SCVs train more than three."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)

        without = make_best_plan(make_game_start_state(), reward, horizon_seconds=90)
        limited = make_best_plan(
            make_game_start_state(),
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

        without = make_best_plan(make_game_start_state(), reward, horizon_seconds=60)
        limited = make_best_plan(make_game_start_state(), reward, horizon_seconds=60, start_limits=limits)

        assert limited.items == without.items
        assert limited.reward == without.reward

    def test_a_unit_types_limit_does_not_limit_the_upgrade_whose_id_is_the_same_number(self) -> None:
        """The game's id of a supply depot and of Infernal Pre-Igniter are both 19, and the two are still two keys of
        the limits."""
        assert UnitTypeId.SUPPLY_DEPOT.game_id == UpgradeId.BLUE_FLAME.game_id
        state = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.FACTORY: 1, UnitTypeId.TECH_LAB_FACTORY: 1},
        )
        reward = Reward(upgrade_weights={UpgradeId.BLUE_FLAME: 1.0}, half_life=None)

        start_limits = {UnitTypeId.SUPPLY_DEPOT: 0, UpgradeId.BLUE_FLAME: 1}
        plan = make_best_plan(state, reward, horizon_seconds=120, start_limits=start_limits)

        assert [planned.product for planned in plan.items if isinstance(planned.product, UpgradeId)] == [
            UpgradeId.BLUE_FLAME
        ]

    def test_with_a_limit_of_no_new_command_center_none_starts(self) -> None:
        """Handed an expansion, the plan starts a command center, and with a limit of none it does not."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 2.0, UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None)
        start_limits_of_each_plan: list[dict[UnitTypeId | UpgradeId, int]] = [{}, {UnitTypeId.COMMAND_CENTER: 0}]
        plans = [
            make_best_plan(
                make_game_start_state(),
                reward,
                horizon_seconds=150,
                grid=TimeGrid.doubling(),
                fluid_after=whole_over_any_horizon,
                planned_expansions=[FULL_BASE_PLANNED_EXPANSION],
                start_limits=start_limits,
            )
            for start_limits in start_limits_of_each_plan
        ]
        unlimited, limited_to_none = plans

        assert len(start_seconds(unlimited, UnitTypeId.COMMAND_CENTER)) == 1
        assert start_seconds(limited_to_none, UnitTypeId.COMMAND_CENTER) == []
