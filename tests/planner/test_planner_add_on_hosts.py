"""A plan tells a barracks with an add-on from one with none: it starts no add-on on a barracks that is training, and
each marine's item says which of the two trains it."""

import dataclasses

import pytest

from planner.planner_support import (
    GAME_DATA,
    UNIFORM_2_SECOND_TIME_GRID,
    make_best_plan,
    make_game_start_state,
    start_seconds,
    whole_over_any_horizon,
)
from sc2nachos import GameTime
from sc2nachos.extensions.planner import (
    BuildPlan,
    EconomyModel,
    PlanItem,
    PlannerState,
    ProducerActivity,
    ProductionKind,
    Reward,
    StatePlanner,
    UnitCompletion,
)
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.ids import UnitTypeId, UpgradeId

# The first reactor is worth far more than a marine, so the best plan starts it as soon as a barracks can build it.
_REACTOR_FIRST = Reward.from_unit_weights({UnitTypeId.REACTOR_BARRACKS: 100.0, UnitTypeId.MARINE: 1.0}, half_life=None)


# Limits that leave a plan marines and one reactor, and nothing that makes room for more of either.
_START_LIMITS_OF_ONE_REACTOR: dict[UnitTypeId | UpgradeId, int] = {
    UnitTypeId.SCV: 0,
    UnitTypeId.COMMAND_CENTER: 0,
    UnitTypeId.ORBITAL_COMMAND: 0,
    UnitTypeId.SUPPLY_DEPOT: 0,
    UnitTypeId.REFINERY: 0,
    UnitTypeId.BARRACKS: 0,
    UnitTypeId.TECH_LAB_BARRACKS: 0,
    UnitTypeId.REACTOR_BARRACKS: 1,
}


def _make_state_with_two_barracks(*marines_in_training: ProducerActivity) -> PlannerState:
    """A game's start with two barracks more, one of them with a tech lab, and room and stock for marines and a
    reactor, with each of `marines_in_training` at one of the barracks."""
    return make_game_start_state(
        minerals=1000.0,
        vespene=500.0,
        supply_used=12.0 + len(marines_in_training),
        supply_cap=39.0,
        units={
            UnitTypeId.SCV: 12,
            UnitTypeId.COMMAND_CENTER: 1,
            UnitTypeId.SUPPLY_DEPOT: 3,
            UnitTypeId.BARRACKS: 2,
            UnitTypeId.TECH_LAB_BARRACKS: 1,
        },
        producer_activities=marines_in_training,
        unit_completions=tuple(
            UnitCompletion(unit_type=UnitTypeId.MARINE, time_left=activity.time_left)
            for activity in marines_in_training
        ),
    )


def _marine_in_training(*, seconds_left: float, producer_has_add_on: bool) -> ProducerActivity:
    """A barracks training a marine for `seconds_left` more, one with an add-on or one with none."""
    return ProducerActivity(
        producer_type=UnitTypeId.BARRACKS,
        time_until_start=GameTime.ZERO,
        time_left=GameTime(seconds=seconds_left),
        needs_tech_lab=False,
        producer_has_add_on=producer_has_add_on,
    )


def _make_reactor_first_plan(state: PlannerState, *, add_on_hosts_apart_for: GameTime = GameTime.INFINITE) -> BuildPlan:
    """The best plan of a minute from `state` for a reactor before all else, every start whole."""
    return make_best_plan(
        state,
        _REACTOR_FIRST,
        horizon_seconds=60,
        fluid_after=whole_over_any_horizon,
        add_on_hosts_apart_for=add_on_hosts_apart_for,
        start_limits=_START_LIMITS_OF_ONE_REACTOR,
    )


class TestAnAddOnsHostIsFree:
    def test_a_reactor_waits_for_the_marine_its_barracks_trains(self) -> None:
        """The barracks with the tech lab is free, and no reactor goes on it."""
        state = _make_state_with_two_barracks(_marine_in_training(seconds_left=20, producer_has_add_on=False))
        plan = _make_reactor_first_plan(state)
        assert start_seconds(plan, UnitTypeId.REACTOR_BARRACKS) == [20.0]

    def test_a_marine_at_the_barracks_with_the_tech_lab_keeps_no_reactor_waiting(self) -> None:
        state = _make_state_with_two_barracks(_marine_in_training(seconds_left=20, producer_has_add_on=True))
        plan = _make_reactor_first_plan(state)
        assert start_seconds(plan, UnitTypeId.REACTOR_BARRACKS) == [0.0]

    def test_with_all_hosts_counted_together_a_reactor_starts_while_its_barracks_trains(self) -> None:
        """What the planner did before it told them apart: one barracks is free, so one more thing starts."""
        state = _make_state_with_two_barracks(_marine_in_training(seconds_left=20, producer_has_add_on=False))
        plan = _make_reactor_first_plan(state, add_on_hosts_apart_for=GameTime.ZERO)
        assert start_seconds(plan, UnitTypeId.REACTOR_BARRACKS) == [0.0]

    def test_hosts_are_told_apart_in_the_intervals_that_start_before_the_time_alone(self) -> None:
        """Told apart for 8 seconds, the reactor starts in the first interval past them, at the busy barracks still."""
        state = _make_state_with_two_barracks(_marine_in_training(seconds_left=20, producer_has_add_on=False))
        plan = _make_reactor_first_plan(state, add_on_hosts_apart_for=GameTime(seconds=8))
        assert start_seconds(plan, UnitTypeId.REACTOR_BARRACKS) == [8.0]

    def test_a_plan_trains_its_marine_where_the_reactor_is_not_to_go(self) -> None:
        """Both barracks free: the reactor starts at once, and the marine beside it at the tech lab."""
        plan = _make_reactor_first_plan(_make_state_with_two_barracks())
        assert start_seconds(plan, UnitTypeId.REACTOR_BARRACKS) == [0.0]
        first_marine = next(item for item in plan.items if item.product is UnitTypeId.MARINE)
        assert (first_marine.start, first_marine.producer_has_add_on) == (GameTime.ZERO, True)

    def test_a_barracks_with_no_add_on_trains_one_marine_at_a_time_and_a_reactor_two(self) -> None:
        """With a reactor done on one barracks and nothing on the other, three marines start at once: one at the
        barracks with none, listed first, and two at the reactor."""
        state = dataclasses.replace(
            _make_state_with_two_barracks(),
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.SUPPLY_DEPOT: 3,
                UnitTypeId.BARRACKS: 2,
                UnitTypeId.REACTOR_BARRACKS: 1,
            },
        )
        plan = make_best_plan(
            state,
            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
            horizon_seconds=30,
            fluid_after=whole_over_any_horizon,
            start_limits=_START_LIMITS_OF_ONE_REACTOR | {UnitTypeId.REACTOR_BARRACKS: 0},
        )
        at_the_start = [item.producer_has_add_on for item in plan.items if item.start == GameTime.ZERO]
        assert at_the_start == [False, True, True]

    def test_a_tech_lab_whose_barracks_is_gone_trains_nothing(self) -> None:
        """The state's one barracks has a tech lab, and a second tech lab stands alone: one marauder trains at a time,
        as with all hosts counted together."""
        state = dataclasses.replace(
            _make_state_with_two_barracks(),
            units={
                UnitTypeId.SCV: 12,
                UnitTypeId.COMMAND_CENTER: 1,
                UnitTypeId.SUPPLY_DEPOT: 3,
                UnitTypeId.BARRACKS: 1,
                UnitTypeId.TECH_LAB_BARRACKS: 2,
            },
        )
        marauder_starts = []
        for add_on_hosts_apart_for in (GameTime.ZERO, GameTime.INFINITE):
            plan = make_best_plan(
                state,
                Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None),
                horizon_seconds=40,
                fluid_after=whole_over_any_horizon,
                add_on_hosts_apart_for=add_on_hosts_apart_for,
                start_limits=_START_LIMITS_OF_ONE_REACTOR | {UnitTypeId.REACTOR_BARRACKS: 0},
            )
            marauder_starts.append(start_seconds(plan, UnitTypeId.MARAUDER))
        assert marauder_starts == [[0.0], [0.0]]


class TestWhatAnItemSays:
    def test_only_a_unit_a_host_trains_either_way_says_which(self) -> None:
        plan = _make_reactor_first_plan(_make_state_with_two_barracks())
        said = {item.product for item in plan.items if item.producer_has_add_on is not None}
        assert said == {UnitTypeId.MARINE}

    def test_no_item_says_with_all_hosts_counted_together(self) -> None:
        plan = _make_reactor_first_plan(_make_state_with_two_barracks(), add_on_hosts_apart_for=GameTime.ZERO)
        assert {item.producer_has_add_on for item in plan.items} == {None}

    def test_a_fluid_item_does_not_say(self) -> None:
        plan = make_best_plan(
            _make_state_with_two_barracks(),
            _REACTOR_FIRST,
            horizon_seconds=60,
            fluid_after=lambda _: GameTime.ZERO,
            start_limits=_START_LIMITS_OF_ONE_REACTOR,
        )
        marines = [item for item in plan.items if item.product is UnitTypeId.MARINE]
        assert marines
        assert {(item.is_fluid, item.producer_has_add_on) for item in marines} == {(True, None)}

    @pytest.mark.parametrize(
        ("producer_has_add_on", "text"),
        [(None, "0:10 MARINE"), (True, "0:10 MARINE (add-on)"), (False, "0:10 MARINE (no add-on)")],
    )
    def test_it_is_written_and_read_back(self, producer_has_add_on: bool | None, text: str) -> None:
        item = PlanItem(
            product=UnitTypeId.MARINE,
            kind=ProductionKind.TRAIN,
            start=GameTime(seconds=10),
            duration=GameTime(seconds=18),
            is_fluid=False,
            producer_has_add_on=producer_has_add_on,
        )
        assert item.to_string() == text
        assert PlanItem.from_dict(item.to_dict()) == item

    def test_an_item_written_before_plans_said_reads_as_not_saying(self) -> None:
        item = PlanItem(
            product=UnitTypeId.MARINE,
            kind=ProductionKind.TRAIN,
            start=GameTime(seconds=10),
            duration=GameTime(seconds=18),
            is_fluid=False,
            producer_has_add_on=True,
        )
        written_before = {name: value for name, value in item.to_dict().items() if name != "producer_has_add_on"}
        assert PlanItem.from_dict(written_before).producer_has_add_on is None


class TestTheProgramsSize:
    def _program_size(self, reward: Reward, add_on_hosts_apart_for: GameTime) -> tuple[int, int]:
        """The variables and the rows of the program of a minute's plan for `reward` from two barracks."""
        program = PlanProgram(
            StatePlanner(GAME_DATA)._make_plan_inputs(
                reward,
                _make_state_with_two_barracks(),
                horizon=GameTime(seconds=60),
                economy=EconomyModel(),
                expected_losses={},
                start_limits={},
                earliest_starts={},
                latest_starts={},
                cancellable_types=(),
                cancel_penalties=0.0,
                cancel_restart_delay=GameTime.ZERO,
                planned_expansions=(),
                grid=UNIFORM_2_SECOND_TIME_GRID,
                fluid_after=None,
                add_on_hosts_apart_for=add_on_hosts_apart_for,
                max_ignored_overrun_fraction=0.25,
                unlock_fraction=1.0,
                spendable_income_fraction=0.5,
            )
        )
        size = program.linear_program.size
        return size.variable_count, size.constraint_count

    def test_each_interval_told_apart_adds_a_variable_and_at_most_two_rows_for_a_marine(self) -> None:
        marines = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)
        variables_together, rows_together = self._program_size(marines, GameTime.ZERO)
        variables_for_10_seconds, rows_for_10_seconds = self._program_size(marines, GameTime(seconds=10))
        variables_throughout, rows_throughout = self._program_size(marines, GameTime.INFINITE)
        assert variables_for_10_seconds - variables_together == 5
        assert variables_throughout - variables_together == 30
        assert 0 < rows_for_10_seconds - rows_together <= 2 * 5
        assert rows_for_10_seconds < rows_throughout <= rows_together + 2 * 30

    def test_a_plan_with_no_unit_a_host_trains_either_way_is_no_larger(self) -> None:
        """Marauders need a tech lab, so nothing in the plan could be at a barracks with no add-on but its add-on."""
        marauders = Reward.from_unit_weights({UnitTypeId.MARAUDER: 1.0}, half_life=None)
        assert self._program_size(marauders, GameTime.INFINITE) == self._program_size(marauders, GameTime.ZERO)


def test_a_negative_time_is_refused() -> None:
    with pytest.raises(ValueError, match="add_on_hosts_apart_for"):
        StatePlanner(GAME_DATA).plan(
            Reward(half_life=None), _make_state_with_two_barracks(), add_on_hosts_apart_for=GameTime(seconds=-1)
        )
