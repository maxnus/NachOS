"""The planner's `fluid_after`: from when an item's starts may be fractional."""

import math

import pytest

from planner_support import TERRAN_MODEL, UNIFORM_2_SECOND_TIME_GRID, make_best_plan, make_game_start_state
from sc2nachos import GameTime
from sc2nachos.extensions.planner import EconomyModel, PlannerState, Reward
from sc2nachos.extensions.planner._plan_inputs import PlanInputs
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._planner import fluid_after_seconds_of
from sc2nachos.ids import UnitTypeId, UpgradeId


def _default_whole_seconds_by_name(state: PlannerState, economy: EconomyModel) -> dict[str, float]:
    """The default seconds each item of a plan for marines and stimpack starts whole for, from `state` by `economy`, by
    the item's name, but those of add-ons, barracks and refineries."""
    items = TERRAN_MODEL.items_for(unit_types=[UnitTypeId.MARINE, UnitTypeId.FACTORY], upgrades=[UpgradeId.STIMPACK])
    seconds = fluid_after_seconds_of(items, fluid_after=None, state=state, economy=economy)
    named = ("COMMAND_CENTER", "FACTORY", "STIMPACK", "ORBITAL_COMMAND", "SUPPLY_DEPOT", "SCV", "MARINE")
    return {item.name: fluid_after for item, fluid_after in zip(items, seconds, strict=True) if item.name in named}


class TestFluidAfter:
    def test_an_item_has_what_fluid_after_returns_or_its_default_for_none(self) -> None:
        items = TERRAN_MODEL.items_for(unit_types=[UnitTypeId.MARINE], upgrades=[UpgradeId.STIMPACK])
        asked: list[UnitTypeId | UpgradeId] = []

        def fluid_after(item: UnitTypeId | UpgradeId) -> GameTime | None:
            asked.append(item)
            if item is UpgradeId.STIMPACK:
                return GameTime.INFINITE

            return GameTime(seconds=20) if item is UnitTypeId.SUPPLY_DEPOT else None

        seconds = fluid_after_seconds_of(
            items, fluid_after=fluid_after, state=make_game_start_state(), economy=EconomyModel()
        )

        seconds_by_name = {item.name: fluid_after for item, fluid_after in zip(items, seconds, strict=True)}
        assert seconds_by_name["SUPPLY_DEPOT"] == 20.0
        assert seconds_by_name["COMMAND_CENTER"] == 240.0
        assert seconds_by_name["STIMPACK"] == math.inf
        assert asked == [item.product for item in items]

    def test_at_a_games_start_it_is_by_default_60_seconds_each_100_resources_and_at_least_30(self) -> None:
        assert _default_whole_seconds_by_name(make_game_start_state(), EconomyModel()) == {
            "COMMAND_CENTER": 240.0,
            "FACTORY": 150.0,
            "STIMPACK": 120.0,
            "ORBITAL_COMMAND": 90.0,
            "SUPPLY_DEPOT": 60.0,
            "SCV": 30.0,
            "MARINE": 30.0,
        }

    def test_at_a_higher_income_it_is_by_default_shorter_in_proportion_and_at_least_30_seconds(self) -> None:
        # Thirty SCVs mine sixteen fields and an orbital command's MULEs add three SCVs' worth, against a game's twelve.
        state = make_game_start_state(units={UnitTypeId.SCV: 30, UnitTypeId.ORBITAL_COMMAND: 1}, mineral_fields=16)
        per_miner = EconomyModel().mule_minerals_per_orbital_second / 3
        economy = EconomyModel(minerals_per_miner_second=(per_miner, per_miner, per_miner / 2))

        seconds_by_name = _default_whole_seconds_by_name(state, economy)

        assert seconds_by_name["COMMAND_CENTER"] == pytest.approx(240 * 12 / 33)
        assert seconds_by_name["FACTORY"] == pytest.approx(seconds_by_name["COMMAND_CENTER"] * 250 / 400)
        assert seconds_by_name["STIMPACK"] == pytest.approx(seconds_by_name["COMMAND_CENTER"] * 200 / 400)
        assert seconds_by_name["ORBITAL_COMMAND"] == pytest.approx(seconds_by_name["COMMAND_CENTER"] * 150 / 400)
        assert seconds_by_name["SUPPLY_DEPOT"] == seconds_by_name["SCV"] == seconds_by_name["MARINE"] == 30.0

    def test_workers_past_what_the_fields_take_add_what_they_would_mine_there(self) -> None:
        saturated = make_game_start_state(units={UnitTypeId.SCV: 16})
        with_a_third_worker_a_field = make_game_start_state(units={UnitTypeId.SCV: 24})
        with_more_than_the_fields_take = make_game_start_state(units={UnitTypeId.SCV: 40})

        a_third_at_half = EconomyModel(minerals_per_miner_second=(1.0, 1.0, 0.5))
        command_center_seconds = [
            _default_whole_seconds_by_name(state, a_third_at_half)["COMMAND_CENTER"]
            for state in (saturated, with_a_third_worker_a_field, with_more_than_the_fields_take)
        ]

        assert command_center_seconds == pytest.approx([240 * 12 / 16, 240 * 12 / 20, 240 * 12 / 20])

    def test_by_default_a_field_takes_two_workers(self) -> None:
        saturated = make_game_start_state(units={UnitTypeId.SCV: 16})
        with_a_third_worker_a_field = make_game_start_state(units={UnitTypeId.SCV: 24})

        command_center_seconds = [
            _default_whole_seconds_by_name(state, EconomyModel())["COMMAND_CENTER"]
            for state in (saturated, with_a_third_worker_a_field)
        ]

        assert len(EconomyModel().minerals_per_miner_second) == 2
        assert command_center_seconds == pytest.approx([240 * 12 / 16] * 2)

    @pytest.mark.parametrize(
        "state",
        [
            make_game_start_state(units={UnitTypeId.SCV: 6}),
            make_game_start_state(units={}),
            make_game_start_state(mineral_fields=0),
        ],
    )
    def test_at_a_lower_income_or_none_it_is_by_default_what_it_is_at_a_games_start(self, state: PlannerState) -> None:
        assert _default_whole_seconds_by_name(state, EconomyModel()) == _default_whole_seconds_by_name(
            make_game_start_state(), EconomyModel()
        )

    def test_the_income_is_by_the_economy_it_is_handed(self) -> None:
        state = make_game_start_state(units={UnitTypeId.SCV: 12, UnitTypeId.ORBITAL_COMMAND: 2})
        per_miner = EconomyModel().mule_minerals_per_orbital_second / 3
        with_mules_of_three_workers = EconomyModel(minerals_per_miner_second=(per_miner, per_miner, per_miner / 2))
        mining_half_as_fast = EconomyModel(minerals_per_miner_second=(0.5, 0.5, 0.25))
        with_no_mules = EconomyModel(mule_energy_fraction=0.0)
        mining_nothing = EconomyModel(minerals_per_miner_second=(), mule_energy_fraction=0.0)

        with_mules_seconds = _default_whole_seconds_by_name(state, with_mules_of_three_workers)["COMMAND_CENTER"]
        slower_seconds = _default_whole_seconds_by_name(make_game_start_state(), mining_half_as_fast)["COMMAND_CENTER"]

        assert with_mules_seconds == pytest.approx(240 * 12 / 18)
        assert slower_seconds == 240.0
        assert _default_whole_seconds_by_name(state, with_no_mules)["COMMAND_CENTER"] == 240.0
        assert _default_whole_seconds_by_name(state, mining_nothing)["COMMAND_CENTER"] == 240.0

    def test_a_negative_time_raises(self) -> None:
        items = TERRAN_MODEL.items_for(unit_types=[UnitTypeId.MARINE], upgrades=[])
        with pytest.raises(ValueError, match="SCV"):
            fluid_after_seconds_of(
                items,
                fluid_after=lambda item: GameTime(seconds=-1) if item is UnitTypeId.SCV else None,
                state=make_game_start_state(),
                economy=EconomyModel(),
            )

    def test_starts_are_whole_in_the_intervals_that_start_before_their_items_time(self) -> None:
        reward = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)
        items = TERRAN_MODEL.items_for(unit_types=reward.unit_types, upgrades=reward.upgrades)

        def whole_numbers(fluid_after: GameTime) -> int:
            inputs = PlanInputs(
                items=items,
                model=TERRAN_MODEL,
                edge_seconds=UNIFORM_2_SECOND_TIME_GRID.edge_seconds(GameTime(seconds=60)),
                state=make_game_start_state(),
                reward=reward,
                economy=EconomyModel(),
                start_limits={},
                planned_expansions=(),
                fluid_after_seconds=[fluid_after.seconds] * len(items),
                max_ignored_overrun=0.25,
                unlock_fraction=0.0,
                spendable_income_fraction=0.5,
            )
            program = PlanProgram(inputs)
            return program.linear_program.integral_count

        assert whole_numbers(GameTime.ZERO) == 0
        assert whole_numbers(GameTime(seconds=10)) == 5 * len(items)
        assert whole_numbers(GameTime.INFINITE) == 30 * len(items)

    def test_a_plans_item_is_fluid_if_it_starts_no_earlier_than_its_items_time(self) -> None:
        plan = make_best_plan(
            make_game_start_state(),
            Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
            horizon_seconds=60,
            fluid_after=lambda _: GameTime(seconds=20),
        )

        fluid_starts = [planned.start for planned in plan.items if planned.is_fluid]
        whole_starts = [planned.start for planned in plan.items if not planned.is_fluid]
        assert whole_starts
        assert max(whole_starts) < GameTime(seconds=20)
        assert fluid_starts
        assert min(fluid_starts) >= GameTime(seconds=20)
