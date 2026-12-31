"""The build planner's latest starts: the game time after which a plan starts none of a type."""

from collections.abc import Callable

import pytest

from planner_support import (
    GAME_DATA,
    make_best_plan,
    make_game_start_state,
    start_seconds,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import (
    EconomyModel,
    ProducerActivity,
    Reward,
    Solver,
    StatePlanner,
    TimeGrid,
    UnitCompletion,
)
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.ids import UnitTypeId, UpgradeId

_SCV_REWARD = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)


class TestLatestStarts:
    @pytest.mark.parametrize(
        "fluid_after", [whole_over_any_horizon, lambda _: GameTime.ZERO], ids=["whole starts", "fluid starts"]
    )
    def test_an_item_starts_no_later_than_its_latest_start(
        self, fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None]
    ) -> None:
        """A command center trains an SCV every 12 seconds: at 0, at 12 and at 24."""
        without = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=60, fluid_after=fluid_after)
        held = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=60,
            fluid_after=fluid_after,
            latest_starts={UnitTypeId.SCV: GameTime(seconds=20)},
        )

        assert max(start_seconds(without, UnitTypeId.SCV)) > 20.0
        assert max(start_seconds(held, UnitTypeId.SCV)) == 12.0
        assert held.reward < without.reward

    def test_a_time_between_two_edges_leaves_the_interval_it_lies_in(self) -> None:
        """On a grid of 2 seconds the third SCV starts at 24: a latest start of 25 leaves the interval from 24, and
        one of 23 does not."""
        until_25_seconds = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=60,
            latest_starts={UnitTypeId.SCV: GameTime(seconds=25)},
        )
        until_23_seconds = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=60,
            latest_starts={UnitTypeId.SCV: GameTime(seconds=23)},
        )

        assert max(start_seconds(until_25_seconds, UnitTypeId.SCV)) == 24.0
        assert max(start_seconds(until_23_seconds, UnitTypeId.SCV)) == 12.0

    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_an_upgrade_starts_between_its_earliest_and_its_latest_start_or_not_at_all(self, solver: Solver) -> None:
        state = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
        )
        reward = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)
        from_30_seconds: dict[UnitTypeId | UpgradeId, GameTime] = {UpgradeId.STIMPACK: GameTime(seconds=30)}

        at_30_seconds = make_best_plan(
            state,
            reward,
            horizon_seconds=180,
            earliest_starts=from_30_seconds,
            latest_starts={UpgradeId.STIMPACK: GameTime(seconds=30)},
            solver=solver,
        )
        latest_before_earliest = make_best_plan(
            state,
            reward,
            horizon_seconds=180,
            earliest_starts=from_30_seconds,
            latest_starts={UpgradeId.STIMPACK: GameTime(seconds=20)},
            solver=solver,
        )

        assert start_seconds(at_30_seconds, UpgradeId.STIMPACK) == [30.0]
        assert start_seconds(latest_before_earliest, UpgradeId.STIMPACK) == []

    def test_the_time_is_the_games_and_not_from_the_plans_start(self) -> None:
        """A plan made at 1:00 that may train no SCV after 1:20 trains its last 12 seconds in, the next being due 24
        seconds in, and one that may train none after 0:30, which the game is past, trains none."""
        state = make_game_start_state(time=GameTime(minutes=1))

        held = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=60, latest_starts={UnitTypeId.SCV: GameTime(seconds=80)}
        )
        past = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=60, latest_starts={UnitTypeId.SCV: GameTime(seconds=30)}
        )

        assert max(start_seconds(held, UnitTypeId.SCV)) == 12.0
        assert start_seconds(past, UnitTypeId.SCV) == []

    def test_a_unit_types_time_is_that_of_the_type_it_counts_as_and_the_earliest_of_them(self) -> None:
        """Twelve SCVs of 15 supply: a plan for SCVs builds a supply depot to train more than three, and none where a
        worker is still walking there at the latest start of a lowered one."""
        without = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=90)
        held = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=90,
            latest_starts={
                UnitTypeId.SUPPLY_DEPOT: GameTime(seconds=80),
                UnitTypeId.SUPPLY_DEPOT_LOWERED: GameTime(seconds=2),
            },
        )

        assert start_seconds(without, UnitTypeId.SUPPLY_DEPOT) != []
        assert start_seconds(held, UnitTypeId.SUPPLY_DEPOT) == []
        assert len(start_seconds(held, UnitTypeId.SCV)) == 3

    def test_a_time_for_what_the_plan_would_not_make_does_nothing(self) -> None:
        latest_starts: dict[UnitTypeId | UpgradeId, GameTime] = {
            UnitTypeId.BATTLECRUISER: GameTime.ZERO,
            UnitTypeId.ZERGLING: GameTime.ZERO,
            UpgradeId.STIMPACK: GameTime.ZERO,
        }

        without = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=60)
        held = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=60, latest_starts=latest_starts)

        assert held.items == without.items

    def test_what_is_in_production_stays(self) -> None:
        """An SCV half trained at 1:00 is done on time, though no SCV starts after 0:30."""
        scv_in_training = UnitCompletion(unit_type=UnitTypeId.SCV, time_left=GameTime(seconds=6))
        command_center_training_it = ProducerActivity(
            producer_type=UnitTypeId.COMMAND_CENTER,
            time_until_start=GameTime.ZERO,
            time_left=GameTime(seconds=6),
            needs_tech_lab=False,
            producer_has_add_on=False,
        )
        state = make_game_start_state(
            time=GameTime(minutes=1),
            supply_used=13.0,
            unit_completions=(scv_in_training,),
            producer_activities=(command_center_training_it,),
        )

        held = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=60, latest_starts={UnitTypeId.SCV: GameTime(seconds=30)}
        )

        moment = held.moment_at(GameTime(seconds=66))
        assert moment is not None
        assert moment.units[UnitTypeId.SCV] == 13
        assert start_seconds(held, UnitTypeId.SCV) == []

    def test_latest_starts_add_no_variable_and_no_row(self) -> None:
        def program_size(latest_starts: dict[UnitTypeId | UpgradeId, GameTime]) -> tuple[int, int, int]:
            program = PlanProgram(
                StatePlanner(GAME_DATA)._make_plan_inputs(
                    _SCV_REWARD,
                    make_game_start_state(),
                    horizon=GameTime(seconds=60),
                    economy=EconomyModel(),
                    expected_losses={},
                    start_limits={},
                    earliest_starts={},
                    latest_starts=latest_starts,
                    cancellable_types=(),
                    cancel_penalties=0.0,
                    cancel_restart_delay=GameTime.ZERO,
                    planned_expansions=(),
                    grid=TimeGrid.uniform(GameTime(seconds=2)),
                    fluid_after=None,
                    add_on_hosts_apart_for=GameTime.INFINITE,
                    max_ignored_overrun_fraction=0.25,
                    unlock_fraction=1.0,
                    spendable_income_fraction=0.5,
                )
            )
            size = program.linear_program.size
            return size.variable_count, size.integral_variable_count, size.constraint_count

        assert program_size({UnitTypeId.SCV: GameTime(seconds=20)}) == program_size({})
