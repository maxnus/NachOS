"""The build planner without an api: planning from a state handed to it, by the game's data alone."""

import pytest

from planner_support import (
    FULL_BASE_PLANNED_EXPANSION,
    GAME_DATA,
    NODE_LIMIT,
    make_game_start_state,
    make_main_base_game,
)
from sc2nachos import Api, GameTime
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import BuildPlan, Planner, PlannerState, Reward, StatePlanner, TimeGrid
from sc2nachos.ids import UnitTypeId

_ONE_FOR_EACH_MARINE = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)


class TestStatePlanner:
    def test_it_plans_from_a_state_with_no_game_over_5_minutes_on_the_doubling_grid(self) -> None:
        plan = StatePlanner(GAME_DATA).plan(Reward(half_life=None), make_game_start_state())

        assert plan is not None
        starts = [interval.start.time.seconds for interval in plan.intervals]
        assert starts == pytest.approx(TimeGrid.doubling().edge_seconds(GameTime(minutes=5))[:-1])
        assert plan.time == GameTime.ZERO
        assert plan.intervals[-1].end.time == GameTime(minutes=5)

    def test_it_finds_the_plan_an_apis_planner_does_from_the_state_that_one_reads(self) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        read: list[tuple[PlannerState, BuildPlan | None]] = []

        @api.on(TurnEvent)
        def plan_marines(_: TurnEvent) -> None:
            plan = api.extensions.plan_now(
                _ONE_FOR_EACH_MARINE, horizon=GameTime(seconds=60), time_limit=None, node_limit=NODE_LIMIT
            )
            read.append((api.extensions.read_state(), plan))

        api.play(game.joined())
        state, by_the_apis_planner = read[0]

        plan = StatePlanner(GAME_DATA).plan(
            _ONE_FOR_EACH_MARINE, state, horizon=GameTime(seconds=60), time_limit=None, node_limit=NODE_LIMIT
        )

        assert plan is not None
        assert by_the_apis_planner is not None
        assert plan.items == by_the_apis_planner.items
        assert plan.reward == pytest.approx(by_the_apis_planner.reward)

    def test_it_starts_a_command_center_only_for_a_planned_expansion(self) -> None:
        """A command center worth something once done, and the minerals for two: a plan starts as many as it is handed
        planned expansions, and none by default."""
        reward = Reward.from_unit_weights({UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None)
        state = make_game_start_state(minerals=800.0)
        planner = StatePlanner(GAME_DATA)

        def count_command_centers_started(planned_expansion_count: int) -> int:
            plan = planner.plan(
                reward,
                state,
                horizon=GameTime(minutes=2),
                planned_expansions=[FULL_BASE_PLANNED_EXPANSION] * planned_expansion_count,
                time_limit=None,
                node_limit=NODE_LIMIT,
            )
            assert plan is not None
            return sum(item.product is UnitTypeId.COMMAND_CENTER for item in plan.items)

        assert [count_command_centers_started(count) for count in (0, 1, 2)] == [0, 1, 2]

    def test_gurobi_on_no_thread_raises(self) -> None:
        with pytest.raises(ValueError, match="thread"):
            StatePlanner(GAME_DATA, gurobi_threads=0)
