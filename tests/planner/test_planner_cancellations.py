"""The build planner's cancellations: the structures going up that a plan gives up for what they give back."""

import dataclasses
import json
import math
from pathlib import Path

import pytest

from planner_support import (
    GAME_DATA,
    NODE_LIMIT,
    TERRAN_MODEL,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    make_best_plan,
    make_game_start_state,
    make_main_base_game,
    make_main_base_observation,
    start_seconds,
)
from sc2nachos import Api, GameTime, Resources
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import (
    BuildPlan,
    EconomyModel,
    PlanCancellation,
    Planner,
    PlannerState,
    ProductionKind,
    ProgramSize,
    Reward,
    StatePlanner,
    TimeGrid,
    WorkerBuild,
)
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.units import UnitType
from support import make_observation, make_unit

_SCV_REWARD = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)


_MARINE_REWARD = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)


def _make_state_of_one_scv_building(
    build: WorkerBuild, *, minerals: float = 0.0, mineral_fields: int = 0, barracks: int = 0
) -> PlannerState:
    """A state of a command center, `barracks` barracks and one SCV, which builds `build`, with `minerals` in stock and
    `mineral_fields` fields to mine: by default it has nothing and brings in nothing, so what its plan spends, a
    cancelled structure gave back."""
    return make_game_start_state(
        minerals=minerals,
        supply_used=1.0,
        units={UnitTypeId.SCV: 1, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: barracks},
        mineral_fields=mineral_fields,
        free_geysers=0,
        worker_builds=(build,),
    )


_BARRACKS_GOING_UP = WorkerBuild(
    unit_type=UnitTypeId.BARRACKS, time_left=GameTime(seconds=40), builder_walks_there=False, unit_id=7
)


class TestCancellations:
    def test_a_plan_cancels_a_structure_going_up_where_what_it_gives_back_is_worth_more(self) -> None:
        """A barracks gives back 113 of its 150 minerals, which pay for two SCVs: the first starts with the plan."""
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)

        plan = make_best_plan(state, _SCV_REWARD, horizon_seconds=30, cancellable_types=[UnitTypeId.BARRACKS])

        assert plan.cancellations == (
            PlanCancellation(
                product=UnitTypeId.BARRACKS,
                kind=ProductionKind.BUILD,
                time_left=GameTime(seconds=40),
                refund=Resources(113, 0),
                unit_id=7,
            ),
        )
        assert start_seconds(plan, UnitTypeId.SCV) == [0.0, 12.0]
        assert plan.intervals[0].end.resources.minerals == pytest.approx(63.0)

    def test_a_plan_keeps_a_structure_that_is_worth_more_than_what_it_gives_back(self) -> None:
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP, minerals=50.0)

        plan = make_best_plan(state, _MARINE_REWARD, horizon_seconds=70, cancellable_types=[UnitTypeId.BARRACKS])

        assert plan.cancellations == ()
        assert start_seconds(plan, UnitTypeId.MARINE) == [40.0]

    def test_a_plan_cancels_nothing_by_default(self) -> None:
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)

        plan = make_best_plan(state, _SCV_REWARD, horizon_seconds=30)

        assert plan.cancellations == ()
        assert start_seconds(plan, UnitTypeId.SCV) == []

    def test_only_a_structure_of_a_cancellable_type_is_cancelled(self) -> None:
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)

        plan = make_best_plan(state, _SCV_REWARD, horizon_seconds=30, cancellable_types=[UnitTypeId.SUPPLY_DEPOT])

        assert plan.cancellations == ()

    def test_a_plan_handed_every_structure_but_the_command_centers_keeps_a_command_center(self) -> None:
        """A flying command center counts as a command center, so leaving `UnitTypeId.COMMAND_CENTER` alone out would
        still cancel it."""
        command_center = WorkerBuild(
            unit_type=UnitTypeId.COMMAND_CENTER, time_left=GameTime(seconds=60), builder_walks_there=False, unit_id=5
        )
        state = _make_state_of_one_scv_building(command_center)
        every_structure = UnitType.Structure.type_ids

        plan_of_every_structure = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=30, cancellable_types=every_structure
        )
        plan_without_one_type = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=30, cancellable_types=every_structure - {UnitTypeId.COMMAND_CENTER}
        )
        plan_without_command_centers = make_best_plan(
            state,
            _SCV_REWARD,
            horizon_seconds=30,
            cancellable_types=every_structure - UnitType.AnyCommandCenter.type_ids,
        )

        assert [cancellation.unit_id for cancellation in plan_of_every_structure.cancellations] == [5]
        assert [cancellation.unit_id for cancellation in plan_without_one_type.cancellations] == [5]
        assert plan_without_command_centers.cancellations == ()

    def test_a_structure_not_begun_is_not_cancelled(self) -> None:
        """Such a structure has no unit yet, so the state holds no id for it."""
        not_begun = WorkerBuild(unit_type=UnitTypeId.BARRACKS, time_left=GameTime(seconds=46), builder_walks_there=True)
        state = _make_state_of_one_scv_building(not_begun)

        plan = make_best_plan(state, _SCV_REWARD, horizon_seconds=30, cancellable_types=[UnitTypeId.BARRACKS])

        assert plan.cancellations == ()
        assert start_seconds(plan, UnitTypeId.SCV) == []

    def test_the_types_of_every_structure_may_be_handed_over_and_each_counts_as_the_type_its_unit_counts_as(
        self,
    ) -> None:
        """A lowered supply depot counts as a supply depot, and the types of other races do nothing."""
        depot = WorkerBuild(
            unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=10), builder_walks_there=False, unit_id=3
        )
        state = _make_state_of_one_scv_building(depot)

        of_every_structure = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=30, cancellable_types=UnitType.Structure.type_ids
        )
        of_the_lowered_depot = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=30, cancellable_types=UnitTypeId.SUPPLY_DEPOT_LOWERED
        )

        for plan in (of_every_structure, of_the_lowered_depot):
            (cancellation,) = plan.cancellations
            assert (cancellation.product, cancellation.refund, cancellation.unit_id) == (
                UnitTypeId.SUPPLY_DEPOT,
                Resources(75, 0),
                3,
            )

    def test_a_plan_keeps_the_supply_depot_whose_supply_it_trains_on(self) -> None:
        """At its supply cap with minerals to spare, a plan for SCVs trains none until the depot going up is done, so it
        keeps the depot, though cancelling it would give 75 minerals back."""
        depot = WorkerBuild(
            unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=4), builder_walks_there=False, unit_id=3
        )
        at_the_cap = make_game_start_state(minerals=400.0, supply_used=15.0)
        with_a_depot_going_up = dataclasses.replace(at_the_cap, worker_builds=(depot,))

        plan_without_the_depot = make_best_plan(
            at_the_cap, _SCV_REWARD, horizon_seconds=30, start_limits={UnitTypeId.SUPPLY_DEPOT: 0}
        )
        plan = make_best_plan(
            with_a_depot_going_up,
            _SCV_REWARD,
            horizon_seconds=30,
            start_limits={UnitTypeId.SUPPLY_DEPOT: 0},
            cancellable_types=UnitTypeId.SUPPLY_DEPOT,
        )

        assert start_seconds(plan_without_the_depot, UnitTypeId.SCV) == []
        assert plan.cancellations == ()
        assert start_seconds(plan, UnitTypeId.SCV)[0] == 4.0

    def test_a_cancelled_structure_is_never_done_and_a_kept_one_is(self) -> None:
        state = _make_state_of_one_scv_building(dataclasses.replace(_BARRACKS_GOING_UP, time_left=GameTime(seconds=10)))

        kept = make_best_plan(state, _SCV_REWARD, horizon_seconds=30)
        cancelled = make_best_plan(state, _SCV_REWARD, horizon_seconds=30, cancellable_types=[UnitTypeId.BARRACKS])

        assert kept.units_at_horizon().get(UnitTypeId.BARRACKS) == 1
        assert UnitTypeId.BARRACKS not in cancelled.units_at_horizon()

    def test_the_scv_of_a_cancelled_structure_works_once_it_has_walked_back(self) -> None:
        """The only SCV builds an engineering bay that is not done by the horizon. Kept, nobody mines and nothing pays
        for a marine. Cancelled, the 94 minerals back pay for a marine at the plan's start, and the SCV mines after
        its walk back, as the SCV of a finished structure does: 6 seconds, less the 3 it would wait to start mining."""
        engineering_bay = WorkerBuild(
            unit_type=UnitTypeId.ENGINEERING_BAY, time_left=GameTime(seconds=25), builder_walks_there=False, unit_id=4
        )
        state = _make_state_of_one_scv_building(engineering_bay, mineral_fields=8, barracks=1)
        no_scvs: dict[UnitTypeId | UpgradeId, int] = {UnitTypeId.SCV: 0}

        kept = make_best_plan(state, _MARINE_REWARD, horizon_seconds=20, start_limits=no_scvs)
        cancelled = make_best_plan(
            state,
            _MARINE_REWARD,
            horizon_seconds=20,
            start_limits=no_scvs,
            cancellable_types=[UnitTypeId.ENGINEERING_BAY],
        )

        assert [interval.miners for interval in kept.intervals] == [0.0] * 10
        assert start_seconds(kept, UnitTypeId.MARINE) == []
        assert [cancellation.product for cancellation in cancelled.cancellations] == [UnitTypeId.ENGINEERING_BAY]
        assert [interval.miners for interval in cancelled.intervals] == pytest.approx([0.0, 0.5] + [1.0] * 8)
        assert start_seconds(cancelled, UnitTypeId.MARINE)[0] == 0.0

    def test_a_cancelled_refinery_leaves_its_geyser_free_for_another(self) -> None:
        """A refinery with more building left than it ever has, and no SCV: the one way to a refinery within the
        horizon is to cancel it and build another on its geyser, the only one."""
        refinery = WorkerBuild(
            unit_type=UnitTypeId.REFINERY, time_left=GameTime(seconds=60), builder_walks_there=True, unit_id=9
        )
        state = make_game_start_state(free_geysers=0, worker_builds=(refinery,))
        reward = Reward.from_unit_weights({UnitTypeId.REFINERY: 1.0}, half_life=None)

        kept = make_best_plan(state, reward, horizon_seconds=40)
        cancelled = make_best_plan(state, reward, horizon_seconds=40, cancellable_types=[UnitTypeId.REFINERY])

        assert UnitTypeId.REFINERY not in kept.units_at_horizon()
        assert [cancellation.unit_id for cancellation in cancelled.cancellations] == [9]
        assert len(start_seconds(cancelled, UnitTypeId.REFINERY)) == 1
        assert cancelled.units_at_horizon()[UnitTypeId.REFINERY] == 1

    def test_a_program_with_nothing_to_cancel_is_the_size_of_one_that_may_cancel_nothing(self) -> None:
        """A cancellable structure takes one whole number, and a type with no structure going up takes none."""
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)

        def program_size(cancellable_types: list[UnitTypeId]) -> tuple[int, int]:
            program = PlanProgram(
                StatePlanner(GAME_DATA)._make_plan_inputs(
                    _SCV_REWARD,
                    state,
                    horizon=GameTime(seconds=30),
                    economy=EconomyModel(),
                    expected_losses={},
                    start_limits={},
                    earliest_starts={},
                    latest_starts={},
                    cancellable_types=cancellable_types,
                    cancel_penalties=0.0,
                    cancel_restart_delay=GameTime.ZERO,
                    planned_expansions=(),
                    grid=TimeGrid.doubling(),
                    fluid_after=None,
                    add_on_hosts_apart_for=GameTime.INFINITE,
                    max_ignored_overrun_fraction=0.25,
                    unlock_fraction=1.0,
                    spendable_income_fraction=0.5,
                )
            )
            size = program.linear_program.size
            return size.variable_count, size.integral_variable_count

        variables, whole = program_size([])
        assert program_size([UnitTypeId.SUPPLY_DEPOT]) == (variables, whole)
        assert program_size([UnitTypeId.BARRACKS]) == (variables + 1, whole + 1)


class TestCancelPenalties:
    def test_a_structure_is_cancelled_only_where_that_gains_more_than_its_penalty(self) -> None:
        """The plan's reward is given without the penalty, so it is that of the plan found with none."""
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)
        plan_keeping = make_best_plan(state, _SCV_REWARD, horizon_seconds=30)
        plan_cancelling = make_best_plan(state, _SCV_REWARD, horizon_seconds=30, cancellable_types=UnitTypeId.BARRACKS)
        gain = plan_cancelling.reward - plan_keeping.reward

        plan_under_a_lower_penalty = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=30, cancellable_types=UnitTypeId.BARRACKS, cancel_penalties=0.9 * gain
        )
        plan_under_a_higher_penalty = make_best_plan(
            state, _SCV_REWARD, horizon_seconds=30, cancellable_types=UnitTypeId.BARRACKS, cancel_penalties=1.1 * gain
        )

        assert gain > 1.0
        assert plan_under_a_lower_penalty.cancellations == plan_cancelling.cancellations
        assert plan_under_a_lower_penalty.reward == pytest.approx(plan_cancelling.reward, rel=1e-3)
        assert plan_under_a_higher_penalty.cancellations == ()
        assert plan_under_a_higher_penalty.reward == pytest.approx(plan_keeping.reward, rel=1e-3)

    def test_a_penalty_is_of_the_unit_type_it_names_as_the_type_it_counts_as(self) -> None:
        """A penalty on barracks leaves a supply depot's cancel alone; one on the lowered depot is the depot's, and of
        two for one type the higher counts."""
        depot = WorkerBuild(
            unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=10), builder_walks_there=False, unit_id=3
        )
        state = _make_state_of_one_scv_building(depot)

        def depots_cancelled_under(cancel_penalties: dict[UnitTypeId, float]) -> int:
            plan = make_best_plan(
                state,
                _SCV_REWARD,
                horizon_seconds=30,
                cancellable_types=UnitType.Structure.type_ids,
                cancel_penalties=cancel_penalties,
            )
            return len(plan.cancellations)

        assert depots_cancelled_under({}) == 1
        assert depots_cancelled_under({UnitTypeId.BARRACKS: 1e6}) == 1
        assert depots_cancelled_under({UnitTypeId.SUPPLY_DEPOT_LOWERED: 1e6}) == 0
        assert depots_cancelled_under({UnitTypeId.SUPPLY_DEPOT: 0.0, UnitTypeId.SUPPLY_DEPOT_LOWERED: 1e6}) == 0

    @pytest.mark.parametrize(
        "cancel_penalties",
        [-1.0, math.inf, math.nan, {UnitTypeId.BARRACKS: -1.0}, {UnitTypeId.BARRACKS: math.inf}],
    )
    def test_a_penalty_that_is_negative_or_not_finite_is_refused(
        self, cancel_penalties: float | dict[UnitTypeId, float]
    ) -> None:
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)

        with pytest.raises(ValueError, match="must be finite and not negative"):
            StatePlanner(GAME_DATA).plan(
                _SCV_REWARD, state, cancellable_types=UnitTypeId.BARRACKS, cancel_penalties=cancel_penalties
            )

    def test_plan_now_hands_the_penalties_on(self) -> None:
        """The barracks going up that a plan read from the game cancels with no penalty is kept under a high one."""
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(12, UnitTypeId.BARRACKS, at=(30.5, 30.5), build_progress=0.25)
        )
        game = make_main_base_game(observation, make_observation(1))
        api = Api(extensions=Planner)
        cancellation_counts: list[int] = []

        @api.on(TurnEvent)
        def plan_with_and_without_a_penalty(_: TurnEvent) -> None:
            if cancellation_counts:
                return

            state = dataclasses.replace(
                api.extensions.read_state(), resources=Resources(0, 0), mineral_fields=0, mineral_field_contents=()
            )
            for cancel_penalties in (0.0, 1e6):
                plan = api.extensions.plan_now(
                    _SCV_REWARD,
                    horizon=GameTime(seconds=30),
                    state=state,
                    cancellable_types=UnitTypeId.BARRACKS,
                    cancel_penalties=cancel_penalties,
                    time_limit=None,
                    node_limit=NODE_LIMIT,
                )
                assert plan is not None
                cancellation_counts.append(len(plan.cancellations))

        api.play(game.joined())

        assert cancellation_counts == [1, 0]

    def test_a_penalty_adds_no_variable_and_no_constraint_to_the_program(self) -> None:
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)

        def program_size_under(cancel_penalties: float) -> ProgramSize:
            program = PlanProgram(
                StatePlanner(GAME_DATA)._make_plan_inputs(
                    _SCV_REWARD,
                    state,
                    horizon=GameTime(seconds=30),
                    economy=EconomyModel(),
                    expected_losses={},
                    start_limits={},
                    earliest_starts={},
                    latest_starts={},
                    cancellable_types=[UnitTypeId.BARRACKS],
                    cancel_penalties=cancel_penalties,
                    cancel_restart_delay=GameTime.ZERO,
                    planned_expansions=(),
                    grid=TimeGrid.doubling(),
                    fluid_after=None,
                    add_on_hosts_apart_for=GameTime.INFINITE,
                    max_ignored_overrun_fraction=0.25,
                    unlock_fraction=1.0,
                    spendable_income_fraction=0.5,
                )
            )
            return program.linear_program.size

        assert program_size_under(25.0) == program_size_under(0.0)


class TestCancelRestartDelay:
    @staticmethod
    def _make_state_with_a_depot_going_up() -> PlannerState:
        """Ten SCVs mining with nothing in stock, a barracks, and a supply depot going up with 15 seconds left."""
        depot = WorkerBuild(
            unit_type=UnitTypeId.SUPPLY_DEPOT, time_left=GameTime(seconds=15), builder_walks_there=False, unit_id=3
        )
        return make_game_start_state(
            minerals=0.0,
            supply_used=11.0,
            units={UnitTypeId.SCV: 10, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
            free_geysers=0,
            worker_builds=(depot,),
        )

    @staticmethod
    def _seconds_of_depot_starts(plan: BuildPlan) -> list[float]:
        return [(item.start - plan.time).seconds for item in plan.items if item.product is UnitTypeId.SUPPLY_DEPOT]

    def test_a_plan_that_cancels_a_structure_starts_none_of_its_type_within_the_delay(self) -> None:
        """For marines, the plan gives up the depot for a marine sooner and starts a depot again within a minute. Held
        from that for a minute, it still gives up the depot, for less."""
        state = self._make_state_with_a_depot_going_up()

        plan = make_best_plan(state, _MARINE_REWARD, horizon_seconds=90, cancellable_types=UnitTypeId.SUPPLY_DEPOT)
        plan_held = make_best_plan(
            state,
            _MARINE_REWARD,
            horizon_seconds=90,
            cancellable_types=UnitTypeId.SUPPLY_DEPOT,
            cancel_restart_delay=GameTime(seconds=60),
        )

        assert len(plan.cancellations) == 1
        assert min(self._seconds_of_depot_starts(plan)) < 60
        assert len(plan_held.cancellations) == 1
        assert all(seconds >= 60 for seconds in self._seconds_of_depot_starts(plan_held))
        assert plan_held.reward < plan.reward - 1.0

    def test_the_delay_holds_the_intervals_that_start_within_it(self) -> None:
        """On a grid of 2 seconds, a delay of 21 seconds holds the starts up to the one at 20 seconds."""
        state = self._make_state_with_a_depot_going_up()

        plan = make_best_plan(
            state,
            _MARINE_REWARD,
            horizon_seconds=90,
            cancellable_types=UnitTypeId.SUPPLY_DEPOT,
            cancel_restart_delay=GameTime(seconds=21),
        )

        assert len(plan.cancellations) == 1
        assert 22 <= min(self._seconds_of_depot_starts(plan)) < 60

    def test_a_plan_that_keeps_the_structure_is_the_plan_it_was(self) -> None:
        """With a supply depot and minerals for many barracks, the plan keeps the one going up and starts as many more
        as with no delay."""
        state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP, minerals=2000.0)
        state = dataclasses.replace(
            state, units={**state.units, UnitTypeId.SCV: 10, UnitTypeId.SUPPLY_DEPOT: 1}, supply_used=10.0
        )
        reward = Reward.from_unit_weights({UnitTypeId.BARRACKS: 1.0}, half_life=None)

        def barracks_starts_and_reward(cancel_restart_delay: GameTime) -> tuple[int, float]:
            plan = make_best_plan(
                state,
                reward,
                horizon_seconds=60,
                cancellable_types=UnitTypeId.BARRACKS,
                cancel_restart_delay=cancel_restart_delay,
            )
            assert plan.cancellations == ()
            return sum(item.product is UnitTypeId.BARRACKS for item in plan.items), plan.reward

        starts, reward_of_the_plan = barracks_starts_and_reward(GameTime.ZERO)
        starts_under_a_delay, reward_under_a_delay = barracks_starts_and_reward(GameTime(seconds=60))

        assert starts >= 5
        assert starts_under_a_delay == starts
        assert reward_under_a_delay == pytest.approx(reward_of_the_plan, rel=1e-3)

    def test_the_delay_adds_a_row_to_each_structure_the_plan_may_cancel_and_no_variable(self) -> None:
        """Two supply depots going up get a row each. None where no depot can start within the delay, every structure
        being a walk of 6 seconds away."""
        state = self._make_state_with_a_depot_going_up()
        (depot,) = state.worker_builds
        state = dataclasses.replace(state, worker_builds=(depot, dataclasses.replace(depot, unit_id=4)))

        def program_size(cancellable_types: list[UnitTypeId], cancel_restart_delay: GameTime) -> tuple[int, int, int]:
            program = PlanProgram(
                StatePlanner(GAME_DATA)._make_plan_inputs(
                    _MARINE_REWARD,
                    state,
                    horizon=GameTime(seconds=90),
                    economy=WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
                    expected_losses={},
                    start_limits={},
                    earliest_starts={},
                    latest_starts={},
                    cancellable_types=cancellable_types,
                    cancel_penalties=0.0,
                    cancel_restart_delay=cancel_restart_delay,
                    planned_expansions=(),
                    grid=TimeGrid.doubling(),
                    fluid_after=None,
                    add_on_hosts_apart_for=GameTime.INFINITE,
                    max_ignored_overrun_fraction=0.25,
                    unlock_fraction=1.0,
                    spendable_income_fraction=0.5,
                )
            )
            size = program.linear_program.size
            return size.variable_count, size.integral_variable_count, size.constraint_count

        delay = GameTime(seconds=30)
        variables, whole, rows = program_size([UnitTypeId.SUPPLY_DEPOT], GameTime.ZERO)
        assert program_size([UnitTypeId.SUPPLY_DEPOT], delay) == (variables, whole, rows + 2)
        assert program_size([UnitTypeId.SUPPLY_DEPOT], GameTime(seconds=6)) == (variables, whole, rows)
        assert program_size([], delay) == program_size([], GameTime.ZERO)

    def test_a_structure_of_a_type_the_plan_does_not_make_is_cancelled_as_with_no_delay(self) -> None:
        """A plan for SCVs makes no engineering bay, so the one going up has no starts to hold."""
        engineering_bay = WorkerBuild(
            unit_type=UnitTypeId.ENGINEERING_BAY, time_left=GameTime(seconds=20), builder_walks_there=False, unit_id=7
        )
        state = _make_state_of_one_scv_building(engineering_bay)

        plan = make_best_plan(
            state,
            _SCV_REWARD,
            horizon_seconds=30,
            cancellable_types=UnitTypeId.ENGINEERING_BAY,
            cancel_restart_delay=GameTime(seconds=20),
        )

        assert [cancellation.product for cancellation in plan.cancellations] == [UnitTypeId.ENGINEERING_BAY]

    def test_a_negative_delay_is_refused(self) -> None:
        state = self._make_state_with_a_depot_going_up()

        with pytest.raises(ValueError, match="cancel restart delay must not be negative"):
            StatePlanner(GAME_DATA).plan(_MARINE_REWARD, state, cancel_restart_delay=GameTime(seconds=-1))

    def test_plan_now_hands_the_delay_on(self) -> None:
        """A negative delay handed to a plan read from the game is refused as one handed to `StatePlanner.plan` is."""
        game = make_main_base_game(make_main_base_observation(0), make_observation(1))
        api = Api(extensions=Planner)
        refused: list[bool] = []

        @api.on(TurnEvent)
        def plan_with_a_negative_delay(_: TurnEvent) -> None:
            if refused:
                return

            with pytest.raises(ValueError, match="cancel restart delay must not be negative"):
                api.extensions.plan_now(_SCV_REWARD, cancel_restart_delay=GameTime(seconds=-1))
            refused.append(True)

        api.play(game.joined())

        assert refused == [True]


@pytest.fixture(scope="module")
def plan_cancelling_a_barracks() -> BuildPlan:
    state = _make_state_of_one_scv_building(_BARRACKS_GOING_UP)
    return make_best_plan(state, _SCV_REWARD, horizon_seconds=30, cancellable_types=[UnitTypeId.BARRACKS])


class TestCancellationsOfAPlanWrittenAndRead:
    def test_a_plans_text_has_a_line_for_each_cancellation_before_its_items(
        self, plan_cancelling_a_barracks: BuildPlan
    ) -> None:
        lines = plan_cancelling_a_barracks.to_string().splitlines()

        assert lines[1] == "cancel BARRACKS with 0:40 left"
        assert lines[2] == plan_cancelling_a_barracks.items[0].to_string()

    def test_a_plan_read_from_its_dict_holds_its_cancellations(self, plan_cancelling_a_barracks: BuildPlan) -> None:
        read = BuildPlan.from_dict(json.loads(json.dumps(plan_cancelling_a_barracks.to_dict())))

        assert read.cancellations == plan_cancelling_a_barracks.cancellations
        assert read == plan_cancelling_a_barracks

    def test_a_plans_file_holds_a_cancellation_to_a_line_and_is_read_back(
        self, plan_cancelling_a_barracks: BuildPlan, tmp_path: Path
    ) -> None:
        plan_cancelling_a_barracks.to_file(tmp_path / "plan.json")
        lines = (tmp_path / "plan.json").read_text(encoding="utf-8").splitlines()
        lines_of_cancellations = [line for line in lines if '"unit_id": 7' in line]

        assert len(lines_of_cancellations) == 1
        assert lines_of_cancellations[0].startswith('{"product": "BARRACKS"')
        assert BuildPlan.from_file(tmp_path / "plan.json") == plan_cancelling_a_barracks

    def test_a_plan_written_before_plans_could_cancel_is_read_with_no_cancellation(
        self, plan_cancelling_a_barracks: BuildPlan
    ) -> None:
        plan_dict = plan_cancelling_a_barracks.to_dict()
        del plan_dict["cancellations"]

        assert BuildPlan.from_dict(plan_dict).cancellations == ()


class TestCancelRefund:
    @pytest.mark.parametrize(
        ("product", "refund"),
        [
            (UnitTypeId.BARRACKS, Resources(113, 0)),
            (UnitTypeId.SUPPLY_DEPOT, Resources(75, 0)),
            (UnitTypeId.TECH_LAB_BARRACKS, Resources(38, 19)),
            (UnitTypeId.ORBITAL_COMMAND, Resources(113, 0)),
            (UnitTypeId.MARAUDER, Resources(100, 25)),
            (UpgradeId.STIMPACK, Resources(100, 100)),
        ],
        ids=lambda value: value.name if isinstance(value, (UnitTypeId, UpgradeId)) else "",
    )
    def test_a_cancel_gives_back_three_quarters_rounded_up_but_all_of_a_train_or_a_research(
        self, product: UnitTypeId | UpgradeId, refund: Resources
    ) -> None:
        item = (
            TERRAN_MODEL.unit_items[product] if isinstance(product, UnitTypeId) else TERRAN_MODEL.upgrade_items[product]
        )

        assert item.cancel_refund == refund


class TestCancellationsInAGame:
    def test_the_state_holds_the_id_of_a_structure_going_up_which_a_plan_from_the_game_cancels(self) -> None:
        """An engineering bay going up in the made-up main, which a plan for SCVs with nothing coming in gives up."""
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(12, UnitTypeId.ENGINEERING_BAY, at=(30.5, 30.5), build_progress=0.25)
        )
        game = make_main_base_game(observation, make_observation(1))
        api = Api(extensions=Planner)
        ids_of_the_engineering_bay: list[int] = []
        ids_in_the_state: list[int | None] = []
        states_planned_from: list[PlannerState] = []
        plans: list[BuildPlan | None] = []

        @api.on(TurnEvent)
        def plan_scvs(_: TurnEvent) -> None:
            if plans:
                return

            ids_of_the_engineering_bay.extend(unit.id for unit in api.units.own.of_type(UnitTypeId.ENGINEERING_BAY))
            state = api.extensions.read_state()
            ids_in_the_state.extend(
                build.unit_id for build in state.worker_builds if build.unit_type is UnitTypeId.ENGINEERING_BAY
            )
            state_with_nothing_coming_in = dataclasses.replace(
                state, resources=Resources(0, 0), mineral_fields=0, mineral_field_contents=()
            )
            states_planned_from.append(state_with_nothing_coming_in)
            plans.append(
                api.extensions.plan_now(
                    _SCV_REWARD,
                    horizon=GameTime(seconds=30),
                    state=state_with_nothing_coming_in,
                    cancellable_types=UnitType.Structure.type_ids,
                    time_limit=None,
                    node_limit=NODE_LIMIT,
                )
            )

        api.play(game.joined())

        (plan,) = plans
        assert plan is not None
        assert len(ids_of_the_engineering_bay) == 1
        assert ids_in_the_state == ids_of_the_engineering_bay
        assert [cancellation.unit_id for cancellation in plan.cancellations] == ids_of_the_engineering_bay
        ids_by_type = {build.unit_type: build.unit_id for build in states_planned_from[0].worker_builds}
        assert ids_by_type == {UnitTypeId.SUPPLY_DEPOT: None, UnitTypeId.ENGINEERING_BAY: ids_of_the_engineering_bay[0]}
