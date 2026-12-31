"""The build planner's earliest starts: the game time before which a plan starts none of a type."""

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


class TestEarliestStarts:
    @pytest.mark.parametrize(
        "fluid_after", [whole_over_any_horizon, lambda _: GameTime.ZERO], ids=["whole starts", "fluid starts"]
    )
    def test_an_item_starts_no_sooner_than_its_earliest_start(
        self, fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None]
    ) -> None:
        without = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=60, fluid_after=fluid_after)
        held = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=60,
            fluid_after=fluid_after,
            earliest_starts={UnitTypeId.SCV: GameTime(seconds=20)},
        )

        assert min(start_seconds(without, UnitTypeId.SCV)) == 0.0
        assert min(start_seconds(held, UnitTypeId.SCV)) == 20.0
        assert held.reward < without.reward

    def test_a_time_between_two_edges_holds_the_item_until_the_edge_after_it(self) -> None:
        """On a grid of 2 seconds a start is at 20 or at 22, and 21 rules out the first."""
        held = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=60,
            earliest_starts={UnitTypeId.SCV: GameTime(seconds=21)},
        )

        assert min(start_seconds(held, UnitTypeId.SCV)) == 22.0

    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_an_upgrade_is_researched_no_sooner_than_its_earliest_start(self, solver: Solver) -> None:
        state = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
        )
        reward = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)

        without = make_best_plan(state, reward, horizon_seconds=180, solver=solver)
        held = make_best_plan(
            state,
            reward,
            horizon_seconds=180,
            earliest_starts={UpgradeId.STIMPACK: GameTime(seconds=30)},
            solver=solver,
        )

        assert start_seconds(without, UpgradeId.STIMPACK) == [0.0]
        assert start_seconds(held, UpgradeId.STIMPACK) == [30.0]

    def test_the_time_is_the_games_and_not_from_the_plans_start(self) -> None:
        """A plan made at 1:00 that may train no SCV before 1:20 trains its first 20 seconds in, and one that may
        train none before 0:30, which the game is past, trains as one with no earliest start."""
        state = make_game_start_state(time=GameTime(minutes=1))

        without = make_best_plan(state, _SCV_REWARD, horizon_seconds=60)
        held = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=60, earliest_starts={UnitTypeId.SCV: GameTime(seconds=80)}
        )
        past = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=60, earliest_starts={UnitTypeId.SCV: GameTime(seconds=30)}
        )

        assert min(start_seconds(held, UnitTypeId.SCV)) == 20.0
        assert past.items == without.items

    def test_a_unit_types_time_is_that_of_the_type_it_counts_as_and_the_latest_of_them(self) -> None:
        """Twelve SCVs of 15 supply: a plan for SCVs builds a supply depot, lowered or not, to train more than
        three."""
        without = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=90)
        held = make_best_plan(
            make_game_start_state(),
            _SCV_REWARD,
            horizon_seconds=90,
            earliest_starts={
                UnitTypeId.SUPPLY_DEPOT: GameTime(seconds=10),
                UnitTypeId.SUPPLY_DEPOT_LOWERED: GameTime(seconds=40),
            },
        )

        assert min(start_seconds(without, UnitTypeId.SUPPLY_DEPOT)) < 40.0
        assert min(start_seconds(held, UnitTypeId.SUPPLY_DEPOT)) == 40.0

    def test_a_time_for_what_the_plan_would_not_make_does_nothing(self) -> None:
        earliest_starts: dict[UnitTypeId | UpgradeId, GameTime] = {
            UnitTypeId.BATTLECRUISER: GameTime(minutes=4),
            UnitTypeId.ZERGLING: GameTime(minutes=4),
            UpgradeId.STIMPACK: GameTime(minutes=4),
        }

        without = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=60)
        held = make_best_plan(make_game_start_state(), _SCV_REWARD, horizon_seconds=60, earliest_starts=earliest_starts)

        assert held.items == without.items

    def test_what_is_in_production_stays(self) -> None:
        """An SCV half trained is done on time, whatever the earliest start of SCVs."""
        scv_in_training = UnitCompletion(unit_type=UnitTypeId.SCV, time_left=GameTime(seconds=6))
        command_center_training_it = ProducerActivity(
            producer_type=UnitTypeId.COMMAND_CENTER,
            time_until_start=GameTime.ZERO,
            time_left=GameTime(seconds=6),
            needs_tech_lab=False,
            producer_has_add_on=False,
        )
        state = make_game_start_state(
            supply_used=13.0,
            unit_completions=(scv_in_training,),
            producer_activities=(command_center_training_it,),
        )

        held = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=60, earliest_starts={UnitTypeId.SCV: GameTime(seconds=20)}
        )

        moment = held.moment_at(GameTime(seconds=6))
        assert moment is not None
        assert moment.units[UnitTypeId.SCV] == 13
        assert min(start_seconds(held, UnitTypeId.SCV)) == 20.0

    def test_earliest_starts_add_no_variable_and_no_row(self) -> None:
        def program_size(earliest_starts: dict[UnitTypeId | UpgradeId, GameTime]) -> tuple[int, int, int]:
            program = PlanProgram(
                StatePlanner(GAME_DATA)._make_plan_inputs(
                    _SCV_REWARD,
                    make_game_start_state(),
                    horizon=GameTime(seconds=60),
                    economy=EconomyModel(),
                    expected_losses={},
                    start_limits={},
                    earliest_starts=earliest_starts,
                    latest_starts={},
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
