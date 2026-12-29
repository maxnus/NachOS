"""The build planner as an extension of an api: planning from a made-up game."""

import dataclasses
import sys
from typing import Any

import gurobipy
import pytest
from gurobipy import GRB
from s2clientprotocol import common_pb2, sc2api_pb2

from planner_support import (
    GEYSER_OFFSETS,
    NATURAL_CENTER,
    NODE_LIMIT,
    TERRAN_MODEL,
    make_main_base_game,
    make_main_base_observation,
    start_seconds,
)
from sc2nachos import AbilityId, Api, GameTime, UnitType
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import BuildPlan, EconomyModel, PlannedExpansion, Planner, Reward, Solver
from sc2nachos.extensions.planner._milp._matrix_form import MatrixForm, SolverResult
from sc2nachos.extensions.planner._plan_program import PlanProgram
from sc2nachos.extensions.planner._planner_state_reader import PlannerStateReader
from sc2nachos.ids import UnitTypeId
from support import ScriptedGame, make_game_info, make_observation, make_unit, shipped_game_data


def _require_plan(plan: BuildPlan | None) -> BuildPlan:
    """`plan`, which the solver found."""
    assert plan is not None
    return plan


def _read_planned_expansions(game: ScriptedGame) -> list[PlannedExpansion]:
    """What a townhall at each expansion of `game`'s map would bring, as a planner's state reader reads it in the game's
    first turn."""
    api = Api(extensions=Planner)
    planned_expansions: list[list[PlannedExpansion]] = []

    @api.on(TurnEvent)
    def read_planned_expansions(_: TurnEvent) -> None:
        reader = PlannerStateReader(api, TERRAN_MODEL)
        planned_expansions.append(reader.planned_expansions_of(list(api.expansions)))

    api.play(game.joined())
    return planned_expansions[0]


class TestPlanner:
    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_it_plans_from_the_game_when_asked_and_holds_the_plan(self, solver: Solver) -> None:
        game = make_main_base_game()
        api = Api(extensions=lambda api: Planner(api, solver=solver))
        plans: list[tuple[BuildPlan | None, BuildPlan]] = []

        @api.on(TurnEvent)
        def plan_marines(_: TurnEvent) -> None:
            before = api.extensions.plan
            plans.append(
                (
                    before,
                    _require_plan(
                        api.extensions.plan_now(
                            Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                            horizon=GameTime(seconds=60),
                            time_limit=None,
                            node_limit=NODE_LIMIT,
                        )
                    ),
                )
            )

        api.play(game.joined())

        ((before, plan),) = plans
        assert before is None
        assert api.extensions.plan is plan
        assert plan.solve_report.solver is solver
        assert plan.time == GameTime.ZERO
        assert plan.intervals[0].start.units[UnitTypeId.BARRACKS] == 1.0
        assert UnitTypeId.MARINE in {planned.product for planned in plan.items}

    def test_it_returns_none_and_holds_no_plan_if_the_solver_finds_none_within_its_limits(self) -> None:
        """A billionth of a second ends the solve before it has begun."""
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan | None] = []

        @api.on(TurnEvent)
        def plan_marines(_: TurnEvent) -> None:
            plans.append(
                api.extensions.plan_now(
                    Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                    horizon=GameTime(seconds=60),
                    time_limit=1e-9,
                )
            )

        api.play(game.joined())

        assert plans == [None]
        assert api.extensions.plan is None

    def test_it_holds_the_plan_before_if_the_solver_finds_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan | None] = []

        def find_no_plan(
            _: PlanProgram,
            *,
            solver: Solver,
            time_limit: float | None,
            node_limit: int | None,
            relative_gap: float,
            **_solver_arguments: object,
        ) -> None:
            return None

        @api.on(TurnEvent)
        def plan_marines_twice(_: TurnEvent) -> None:
            reward = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)
            plans.append(
                api.extensions.plan_now(reward, horizon=GameTime(seconds=60), time_limit=None, node_limit=NODE_LIMIT)
            )
            monkeypatch.setattr(PlanProgram, "solve", find_no_plan)
            plans.append(
                api.extensions.plan_now(reward, horizon=GameTime(seconds=60), time_limit=None, node_limit=NODE_LIMIT)
            )

        api.play(game.joined())

        found, not_found = plans
        assert found is not None
        assert not_found is None
        assert api.extensions.plan is found

    def test_it_has_production_not_shown_once_a_command_that_costs_something_went_out(self) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        not_shown: list[bool] = []

        @api.on(TurnEvent)
        def command_a_move_then_a_marine(_: TurnEvent) -> None:
            if not_shown:
                return

            not_shown.append(api.extensions.has_production_not_shown())
            api.units.own.workers[0].command(AbilityId.MOVE, target=NATURAL_CENTER)
            not_shown.append(api.extensions.has_production_not_shown())
            api.units.own.of_type(UnitType.Barracks)[0].train(UnitTypeId.MARINE)
            not_shown.append(api.extensions.has_production_not_shown())

        api.play(game.joined())

        assert not_shown == [False, False, True]

    def test_it_starts_a_command_center_only_for_an_expansion_it_is_handed(self) -> None:
        """A command center worth something once done, 200 minerals and twelve SCVs mining: over two minutes a plan
        starts one for the expansion it is handed, and none without."""
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan] = []

        @api.on(TurnEvent)
        def plan_with_and_without_an_expansion(_: TurnEvent) -> None:
            reward = Reward.from_unit_weights({UnitTypeId.COMMAND_CENTER: 1.0}, half_life=None)
            horizon = GameTime(minutes=2)
            plans.append(_require_plan(api.extensions.plan_now(reward, horizon=horizon)))
            plans.append(
                _require_plan(api.extensions.plan_now(reward, horizon=horizon, expansions=list(api.expansions)))
            )

        api.play(game.joined())

        without, with_one = plans
        assert [planned.product for planned in without.items].count(UnitTypeId.COMMAND_CENTER) == 0
        assert [planned.product for planned in with_one.items].count(UnitTypeId.COMMAND_CENTER) == 1

    def test_an_expansion_brings_its_fields_left_and_its_free_geysers_and_one_built_on_is_left_out(self) -> None:
        """The main, with its command center, and the natural, with a refinery on one of its two geysers: of the two
        handed over, the natural alone is a new base, of eight fields and one geyser."""
        observation = make_main_base_observation(0)
        geyser_x, geyser_y = GEYSER_OFFSETS[0]
        refinery_at = (NATURAL_CENTER[0] + geyser_x, NATURAL_CENTER[1] + geyser_y)
        observation.observation.raw_data.units.append(
            make_unit(13, UnitTypeId.REFINERY, at=refinery_at, build_progress=1.0, vespene_contents=2250)
        )
        game = make_main_base_game(observation, make_main_base_observation(1))

        assert _read_planned_expansions(game) == [PlannedExpansion(mineral_fields=8, geysers=1)]

    def test_an_expansion_with_a_command_center_going_up_is_no_new_base(self) -> None:
        observation = make_main_base_observation(0)
        observation.observation.raw_data.units.append(
            make_unit(12, UnitTypeId.COMMAND_CENTER, at=NATURAL_CENTER, build_progress=0.5)
        )
        game = make_main_base_game(observation, make_main_base_observation(1))

        assert _read_planned_expansions(game) == []

    def test_a_plans_relative_gap_reaches_the_solver(self, monkeypatch: pytest.MonkeyPatch) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        gaps: list[float] = []

        def note_the_gap(
            _: PlanProgram,
            *,
            solver: Solver,
            time_limit: float | None,
            node_limit: int | None,
            relative_gap: float,
            **_solver_arguments: object,
        ) -> None:
            gaps.append(relative_gap)

        monkeypatch.setattr(PlanProgram, "solve", note_the_gap)

        @api.on(TurnEvent)
        def plan_with_a_gap_and_without(_: TurnEvent) -> None:
            api.extensions.plan_now(Reward(half_life=None), relative_gap=0.05)
            api.extensions.plan_now(Reward(half_life=None))

        api.play(game.joined())

        assert gaps[:2] == [0.05, 1e-4]

    def test_it_plans_over_5_minutes_unless_handed_a_horizon(self) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan] = []

        @api.on(TurnEvent)
        def plan_twice(_: TurnEvent) -> None:
            plans.append(_require_plan(api.extensions.plan_now(Reward(half_life=None))))
            plans.append(_require_plan(api.extensions.plan_now(Reward(half_life=None), horizon=GameTime(seconds=60))))

        api.play(game.joined())

        by_default, over_a_minute = plans
        assert by_default.intervals[-1].end.time - by_default.time == GameTime(seconds=300)
        assert over_a_minute.intervals[-1].end.time - over_a_minute.time == GameTime(seconds=60)

    def test_it_plans_for_terran_alone(self) -> None:
        zerg = (
            sc2api_pb2.PlayerInfo(
                player_id=1,
                type=sc2api_pb2.PlayerType.Participant,
                race_requested=common_pb2.Race.Zerg,
                race_actual=common_pb2.Race.Zerg,
            ),
            sc2api_pb2.PlayerInfo(
                player_id=2, type=sc2api_pb2.PlayerType.Computer, race_requested=common_pb2.Race.Zerg
            ),
        )
        game = ScriptedGame([make_observation(0), make_observation(1)], game_info=make_game_info(players=zerg))
        with pytest.raises(ValueError, match="Terran alone"):
            Api(extensions=Planner).play(game.joined())

    @pytest.mark.parametrize(
        ("arguments", "refused"),
        [
            ({"max_ignored_overrun_fraction": -0.1}, "overrun ignored"),
            ({"max_ignored_overrun_fraction": 1.1}, "overrun ignored"),
            ({"unlock_fraction": -0.1}, "unlock fraction"),
            ({"unlock_fraction": 1.1}, "unlock fraction"),
            ({"spendable_income_fraction": -0.1}, "spendable income fraction"),
            ({"spendable_income_fraction": 1.1}, "spendable income fraction"),
            ({"add_on_hosts_apart_for": GameTime(seconds=-1)}, "add_on_hosts_apart_for"),
        ],
        ids=[
            "an overrun ignored below 0",
            "an overrun ignored above 1",
            "an unlock fraction below 0",
            "an unlock fraction above 1",
            "a spendable income fraction below 0",
            "a spendable income fraction above 1",
            "a negative time to tell add-on hosts apart for",
        ],
    )
    def test_a_plan_asked_for_with_an_argument_out_of_its_range_raises(
        self, arguments: dict[str, Any], refused: str
    ) -> None:
        game = ScriptedGame([make_observation(0), make_observation(1)], data=shipped_game_data())
        api = Api(extensions=Planner)

        @api.on(TurnEvent)
        def plan_with_the_arguments(_: TurnEvent) -> None:
            api.extensions.plan_now(Reward(half_life=None), **arguments)

        with pytest.raises(ValueError, match=refused):
            api.play(game.joined())

    def test_a_planner_for_gurobi_on_no_thread_raises(self) -> None:
        game = ScriptedGame([make_observation(0), make_observation(1)])
        with pytest.raises(ValueError, match="thread"):
            Api(extensions=lambda api: Planner(api, gurobi_threads=0)).play(game.joined())

    def test_the_solver_and_how_it_runs_may_be_set_later(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A planner built for HiGHS hands its next solve to Gurobi, with the settings it was given since."""
        handed: list[dict[str, object]] = []

        def find_no_values(_: MatrixForm, **arguments: object) -> SolverResult:
            handed.append(arguments)
            return SolverResult.not_found(seconds=0.0, message="not solved", solver=Solver.GUROBI)

        monkeypatch.setattr(MatrixForm, "maximize_with_gurobi", find_no_values)
        game = ScriptedGame([make_observation(0), make_observation(1)], data=shipped_game_data())
        api = Api(extensions=Planner)

        @api.on(TurnEvent, at_time=GameTime(steps=0))
        def plan_with_gurobi(_: TurnEvent) -> None:
            planner = api.extensions
            assert (planner.solver, planner.solver_display) == (Solver.HIGHS, False)
            assert (planner.gurobi_threads, planner.gurobi_presolve_with_highs) == (1, True)
            planner.solver = Solver.GUROBI
            planner.solver_display = True
            planner.gurobi_threads = 2
            planner.gurobi_presolve_with_highs = False
            planner.plan_now(Reward(half_life=None), horizon=GameTime(seconds=60))

        api.play(game.joined())

        (by_gurobi,) = handed
        assert (by_gurobi["display"], by_gurobi["threads"], by_gurobi["presolve_with_highs"]) == (True, 2, False)

    def test_setting_what_the_constructor_refuses_raises_and_changes_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kept: list[tuple[Solver, int]] = []
        monkeypatch.setitem(sys.modules, "gurobipy", None)
        game = ScriptedGame([make_observation(0), make_observation(1)], data=shipped_game_data())
        api = Api(extensions=Planner)

        @api.on(TurnEvent, at_time=GameTime(steps=0))
        def set_what_is_refused(_: TurnEvent) -> None:
            planner = api.extensions
            with pytest.raises(ImportError, match=r"pip install sc2nachos\[gurobi\]"):
                planner.solver = Solver.GUROBI
            with pytest.raises(ValueError, match="thread"):
                planner.gurobi_threads = 0
            kept.append((planner.solver, planner.gurobi_threads))

        api.play(game.joined())

        assert kept == [(Solver.HIGHS, 1)]

    def test_a_planner_for_gurobi_without_gurobipy_installed_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(sys.modules, "gurobipy", None)
        game = ScriptedGame([make_observation(0), make_observation(1)])
        with pytest.raises(ImportError, match=r"pip install sc2nachos\[gurobi\]"):
            Api(extensions=lambda api: Planner(api, solver=Solver.GUROBI)).play(game.joined())

    def test_a_planner_for_gurobi_where_gurobi_cannot_start_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def no_license(*_: object, **__: object) -> None:
            raise gurobipy.GurobiError(GRB.Error.NO_LICENSE, "no Gurobi license found")

        monkeypatch.setattr(gurobipy, "Env", no_license)
        game = ScriptedGame([make_observation(0), make_observation(1)])
        with pytest.raises(RuntimeError, match="Gurobi cannot start: no Gurobi license found"):
            Api(extensions=lambda api: Planner(api, solver=Solver.GUROBI)).play(game.joined())

    @pytest.mark.parametrize(
        ("limits", "refused"),
        [
            ({"time_limit": 0.0}, "time limit"),
            ({"node_limit": 0}, "node limit"),
            ({"relative_gap": -1e-4}, "relative gap"),
        ],
        ids=["a time limit of 0", "a node limit of 0", "a relative gap below 0"],
    )
    def test_a_plan_asked_for_with_a_limit_of_0_or_a_negative_gap_raises(
        self, limits: dict[str, Any], refused: str
    ) -> None:
        game = ScriptedGame([make_observation(0), make_observation(1)], data=shipped_game_data())
        api = Api(extensions=Planner)

        @api.on(TurnEvent)
        def plan_within_limits_it_refuses(_: TurnEvent) -> None:
            api.extensions.plan_now(Reward(half_life=None), **limits)

        with pytest.raises(ValueError, match=refused):
            api.play(game.joined())

    @pytest.mark.parametrize("solver", list(Solver), ids=lambda solver: solver.value)
    def test_a_plan_takes_its_own_time_limit(self, solver: Solver) -> None:
        """A billionth of a second finds no plan, and the default 3 seconds one, from the same planner."""
        game = make_main_base_game()
        api = Api(extensions=lambda api: Planner(api, solver=solver))
        plans: list[BuildPlan | None] = []

        @api.on(TurnEvent)
        def plan_with_no_time_and_with_some(_: TurnEvent) -> None:
            reward = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)
            plans.append(api.extensions.plan_now(reward, horizon=GameTime(seconds=60), time_limit=1e-9))
            plans.append(api.extensions.plan_now(reward, horizon=GameTime(seconds=60)))

        api.play(game.joined())

        assert plans[0] is None
        assert plans[1] is not None

    def test_a_negative_time_from_fluid_after_raises(self) -> None:
        game = ScriptedGame([make_observation(0), make_observation(1)], data=shipped_game_data())
        api = Api(extensions=Planner)

        @api.on(TurnEvent)
        def plan_marines(_: TurnEvent) -> None:
            api.extensions.plan_now(
                Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                horizon=GameTime(seconds=10),
                fluid_after=lambda _: GameTime(seconds=-1),
            )

        with pytest.raises(ValueError, match="negative time"):
            api.play(game.joined())

    def test_it_plans_from_a_state_it_is_handed(self) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan] = []

        @api.on(TurnEvent)
        def plan_from_a_later_time(_: TurnEvent) -> None:
            state = dataclasses.replace(api.extensions.read_state(), time=GameTime(seconds=90))
            reward = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None)
            plans.append(
                _require_plan(
                    api.extensions.plan_now(
                        reward, horizon=GameTime(seconds=60), state=state, time_limit=None, node_limit=NODE_LIMIT
                    )
                )
            )

        api.play(game.joined())

        ((plan),) = plans
        assert plan.time == plan.intervals[0].start.time == GameTime(seconds=90)

    def test_it_starts_no_more_of_an_item_than_the_limit_it_is_handed(self) -> None:
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan] = []

        @api.on(TurnEvent)
        def plan_scvs_twice(_: TurnEvent) -> None:
            reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)
            horizon = GameTime(seconds=40)
            plans.append(
                _require_plan(api.extensions.plan_now(reward, horizon=horizon, time_limit=None, node_limit=NODE_LIMIT))
            )
            limited_to_one_scv = api.extensions.plan_now(
                reward, horizon=horizon, start_limits={UnitTypeId.SCV: 1}, time_limit=None, node_limit=NODE_LIMIT
            )
            plans.append(_require_plan(limited_to_one_scv))

        api.play(game.joined())

        without, limited = plans
        assert len(start_seconds(without, UnitTypeId.SCV)) > 1
        assert len(start_seconds(limited, UnitTypeId.SCV)) == 1

    def test_it_plans_without_the_units_it_is_told_to_expect_lost(self) -> None:
        """Four of the main's twelve SCVs expected lost: the plan starts with eight, three of them at its refinery."""
        game = make_main_base_game()
        api = Api(extensions=Planner)
        plans: list[BuildPlan] = []

        @api.on(TurnEvent)
        def plan_without_four_scvs(_: TurnEvent) -> None:
            plan = api.extensions.plan_now(
                Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None),
                horizon=GameTime(seconds=10),
                expected_losses={UnitTypeId.SCV: 4},
                time_limit=None,
                node_limit=NODE_LIMIT,
            )
            plans.append(_require_plan(plan))

        api.play(game.joined())

        assert plans[0].intervals[0].start.units[UnitTypeId.SCV] == 8
        assert plans[0].intervals[0].miners == pytest.approx(5.0)

    @pytest.mark.parametrize(
        "arguments",
        [
            {"start_limits": {UnitTypeId.COMMAND_CENTER: -1}},
            {"expected_losses": {UnitTypeId.SCV: -1}},
            {"expected_losses": {UnitTypeId.BARRACKS: 1}},
            {"economy": EconomyModel(builder_walk_time=lambda _: GameTime(seconds=-1))},
        ],
        ids=[
            "a negative start limit",
            "a negative expected loss",
            "a loss of a unit it has none of",
            "a negative walk",
        ],
    )
    def test_a_negative_limit_loss_or_walk_or_a_loss_of_more_than_there_are_raises(
        self, arguments: dict[str, Any]
    ) -> None:
        game = ScriptedGame([make_observation(0), make_observation(1)], data=shipped_game_data())
        api = Api(extensions=Planner)

        @api.on(TurnEvent)
        def plan_marines(_: TurnEvent) -> None:
            api.extensions.plan_now(
                Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None),
                horizon=GameTime(seconds=10),
                **arguments,
            )

        with pytest.raises(ValueError):
            api.play(game.joined())
