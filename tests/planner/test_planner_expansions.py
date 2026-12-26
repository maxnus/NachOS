"""The build planner's planned expansions: the bases a plan may take, in order."""

import pytest

from planner_support import (
    FULL_BASE_PLANNED_EXPANSION,
    make_best_plan,
    make_game_start_state,
    start_seconds,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import Reward, Solver, WorkerBuild
from sc2nachos.extensions.planner._plan_inputs import PlannedExpansion
from sc2nachos.ids import UnitTypeId


class TestPlannedExpansions:
    @pytest.mark.parametrize("base_count", [0, 1, 2])
    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_a_plan_starts_at_most_a_command_center_for_each_new_base(self, base_count: int, solver: Solver) -> None:
        """Minerals for three command centers, each worth something once done, and time for all of them."""
        plan = make_best_plan(
            make_game_start_state(minerals=1500.0),
            Reward.from_unit_weights({UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None),
            horizon_seconds=100,
            fluid_after=whole_over_any_horizon,
            planned_expansions=[FULL_BASE_PLANNED_EXPANSION] * base_count,
            solver=solver,
        )
        assert len(start_seconds(plan, UnitTypeId.COMMAND_CENTER)) == base_count

    @pytest.mark.parametrize(("mineral_fields", "miners_at_the_end"), [(0, 0.0), (2, 4.0), (8, 16.0)])
    def test_a_command_center_in_production_brings_the_fields_the_state_says_and_takes_no_new_base(
        self, mineral_fields: int, miners_at_the_end: float
    ) -> None:
        """No field to mine, sixteen SCVs and a command center done in 10 seconds, with no expansion handed over: until
        it is done no SCV mines, and from then two a field it brings, none for one that stands at no expansion."""
        going_up = WorkerBuild(
            unit_type=UnitTypeId.COMMAND_CENTER,
            time_left=GameTime(seconds=10),
            builder_walks_there=False,
            mineral_fields_added=mineral_fields,
        )
        state = make_game_start_state(
            minerals=0.0,
            units={UnitTypeId.SCV: 16, UnitTypeId.COMMAND_CENTER: 1},
            supply_used=16.0,
            mineral_fields=0,
            free_geysers=0,
            worker_builds=(going_up,),
        )
        plan = make_best_plan(state, Reward(half_life=None), horizon_seconds=30)

        assert plan.intervals[0].miners == pytest.approx(0.0)
        assert plan.intervals[-1].miners == pytest.approx(miners_at_the_end)

    @pytest.mark.parametrize(
        ("planned_expansions", "miners_at_the_end"),
        [
            ([PlannedExpansion(mineral_fields=2, geysers=0), PlannedExpansion(mineral_fields=8, geysers=0)], 4.0),
            ([PlannedExpansion(mineral_fields=8, geysers=0), PlannedExpansion(mineral_fields=2, geysers=0)], 16.0),
        ],
        ids=["the small base first", "the full base first"],
    )
    def test_the_first_command_center_a_plan_starts_brings_the_first_new_bases_fields(
        self, planned_expansions: list[PlannedExpansion], miners_at_the_end: float
    ) -> None:
        """No field to mine, sixteen SCVs, the minerals for one command center, and another going up at no expansion,
        which takes no new base: once the plan's own is done, two SCVs mine at each field of the first new base,
        whatever the second holds."""
        going_up = WorkerBuild(
            unit_type=UnitTypeId.COMMAND_CENTER, time_left=GameTime(seconds=10), builder_walks_there=False
        )
        state = make_game_start_state(
            minerals=400.0,
            units={UnitTypeId.SCV: 16, UnitTypeId.COMMAND_CENTER: 1},
            supply_used=16.0,
            mineral_fields=0,
            free_geysers=0,
            worker_builds=(going_up,),
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None),
            horizon_seconds=100,
            fluid_after=whole_over_any_horizon,
            planned_expansions=planned_expansions,
        )

        assert len(start_seconds(plan, UnitTypeId.COMMAND_CENTER)) == 1
        assert plan.intervals[-1].miners == pytest.approx(miners_at_the_end)

    @pytest.mark.parametrize(
        ("planned_expansions", "refineries"),
        [
            ([PlannedExpansion(mineral_fields=8, geysers=0), PlannedExpansion(mineral_fields=2, geysers=2)], 0),
            ([PlannedExpansion(mineral_fields=2, geysers=2), PlannedExpansion(mineral_fields=8, geysers=0)], 2),
        ],
        ids=["the base without geysers first", "the base with geysers first"],
    )
    def test_a_base_of_fewer_fields_and_more_geysers_is_taken_after_the_one_before_it(
        self, planned_expansions: list[PlannedExpansion], refineries: int
    ) -> None:
        """Refineries worth something, no free geyser, and one command center to start: it brings the first new base's
        geysers alone, none where that base has none, though the second has two."""
        state = make_game_start_state(minerals=1000.0, free_geysers=0)
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.REFINERY: 1.0}, half_life=None),
            horizon_seconds=130,
            fluid_after=whole_over_any_horizon,
            start_limits={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.SCV: 0},
            planned_expansions=planned_expansions,
        )

        assert len(start_seconds(plan, UnitTypeId.REFINERY)) == refineries

    @pytest.mark.parametrize("counts", [{"mineral_fields": -1, "geysers": 2}, {"mineral_fields": 8, "geysers": -1}])
    def test_a_planned_expansion_of_a_negative_count_raises(self, counts: dict[str, int]) -> None:
        with pytest.raises(ValueError, match="must not be negative"):
            PlannedExpansion(**counts)
