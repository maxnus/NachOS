"""The build planner's solvers: HiGHS, its presolve, and Gurobi with HiGHS behind it."""

import time

import gurobipy
import numpy as np
import pytest
from gurobipy import GRB

from planner_support import make_best_plan, make_game_start_state
from sc2nachos.extensions.planner import Reward, Solver
from sc2nachos.extensions.planner._milp import LinearProgram, RowExpression, _gurobi
from sc2nachos.extensions.planner._milp._highs import maximize_with_highs
from sc2nachos.extensions.planner._milp._highs_presolve import HighsPresolve, PresolveOutcome
from sc2nachos.extensions.planner._milp._matrix_form import SolverResult
from sc2nachos.ids import UnitTypeId, UpgradeId


def _dense_program(size: int) -> tuple[LinearProgram, RowExpression]:
    """A linear program of `size` variables between 0 and 1, each worth 0 to 1, under 20 random constraints, each at
    most 5, which HiGHS's presolve leaves whole, and the objective of their worth."""
    generator = np.random.default_rng(0)
    program = LinearProgram()
    variables = program.add_variables(size, upper=1.0)
    constraints = RowExpression(20).add_coefficients(variables, generator.normal(size=(20, size)))
    program.add_constraints(constraints, upper=5.0)
    return program, RowExpression(1).add_coefficients(variables, generator.uniform(size=(1, size)))


def _gurobis_license_is_size_limited() -> bool:
    """Whether Gurobi's license refuses a program of 2001 variables, as the size-limited one of gurobipy does."""
    with gurobipy.Env(params={"OutputFlag": 0}) as environment, gurobipy.Model(env=environment) as model:
        model.addMVar(2001)
        try:
            model.optimize()
        except gurobipy.GurobiError as error:
            return error.errno == GRB.Error.SIZE_LIMIT_EXCEEDED
    return False


class TestRowExpression:
    def test_its_weighted_sum_is_a_row_to_each_row_of_weights(self) -> None:
        """Rows of x + 1 and 2y + 3, weighted 1 and 1, then 0 and 2: x + 2y + 4 and 4y + 6, at x = 5 and y = 7."""
        program = LinearProgram()
        pair = program.add_variables(2)
        expression = RowExpression(2).add_coefficients(pair, np.array([[1.0, 0.0], [0.0, 2.0]]))
        expression.constant = np.array([1.0, 3.0])

        sums = expression.weighted_sum(np.array([[1.0, 1.0], [0.0, 2.0]]))

        assert sums.row_count == 2
        assert sums.values_at(np.array([5.0, 7.0])).tolist() == [23.0, 34.0]
        assert expression.values_at(np.array([5.0, 7.0])).tolist() == [6.0, 17.0]


class TestSolvers:
    def test_highs_presolve_maps_the_best_of_what_it_leaves_back_to_the_programs_best(self) -> None:
        """Five shares fixed at 1, which the presolve removes, beside fifty it leaves."""
        program, worth = _dense_program(50)
        worth.add_coefficients(program.add_variables(5, lower=1.0, upper=1.0), 2.0)
        form = program.to_matrix_form(worth)

        presolve = HighsPresolve.presolve_matrix_form(form, time_limit=None)
        assert presolve.outcome is PresolveOutcome.REDUCED
        assert presolve.presolved_matrix_form is not None
        assert len(presolve.presolved_matrix_form.objective_coefficients) == 50
        left = maximize_with_highs(presolve.presolved_matrix_form, time_limit=None, node_limit=None, relative_gap=1e-9)
        assert left.values is not None
        values = presolve.postsolved(left.values)
        whole = maximize_with_highs(form, time_limit=None, node_limit=None, relative_gap=1e-9)

        assert values is not None
        assert float(form.objective_coefficients @ values) + form.objective_constant == pytest.approx(whole.objective)

    def test_highs_presolve_that_fixes_every_variable_leaves_a_program_of_none(self) -> None:
        program = LinearProgram()
        count = program.add_variables(1, upper=3.5, integral=True)
        form = program.to_matrix_form(RowExpression(1).add_coefficients(count, 1.0))

        presolve = HighsPresolve.presolve_matrix_form(form, time_limit=None)

        assert presolve.outcome is PresolveOutcome.SOLVED
        assert presolve.presolved_matrix_form is not None
        assert len(presolve.presolved_matrix_form.objective_coefficients) == 0
        assert presolve.postsolved(np.zeros(0)) == pytest.approx([3.0])

    def test_highs_presolve_of_a_program_no_values_satisfy_leaves_none(self) -> None:
        program = LinearProgram()
        count = program.add_variables(1, lower=0.2, upper=0.8, integral=True)
        form = program.to_matrix_form(RowExpression(1).add_coefficients(count, 1.0))

        presolve = HighsPresolve.presolve_matrix_form(form, time_limit=None)

        assert presolve.outcome is PresolveOutcome.INFEASIBLE
        assert presolve.presolved_matrix_form is None
        with pytest.raises(ValueError, match="ended infeasible"):
            presolve.postsolved(np.zeros(0))

    def test_gurobi_solves_a_program_presolve_leaves_whole_to_what_highs_finds(self) -> None:
        program, worth = _dense_program(1900)
        solutions = [
            program.maximize(worth, solver=solver, time_limit=None, node_limit=None, relative_gap=1e-6)
            for solver in Solver
        ]

        assert [solution.solver for solution in solutions] == list(Solver)
        assert all(solution.is_optimal for solution in solutions)
        by_highs, by_gurobi = solutions
        assert by_gurobi.objective == pytest.approx(by_highs.objective, rel=1e-6)

    def test_gurobi_without_highs_presolve_solves_the_program_as_it_is_to_what_highs_finds(self) -> None:
        program, worth = _dense_program(100)
        form = program.to_matrix_form(worth)

        by_gurobi = _gurobi.maximize_with_gurobi(
            form, time_limit=None, node_limit=None, relative_gap=1e-6, presolve_with_highs=False
        )
        by_highs = maximize_with_highs(form, time_limit=None, node_limit=None, relative_gap=1e-6)

        assert by_gurobi is not None
        assert by_gurobi.solver is Solver.GUROBI
        assert by_gurobi.is_optimal
        assert by_gurobi.objective == pytest.approx(by_highs.objective, rel=1e-6)

    def test_a_program_gurobi_refuses_without_highs_presolve_gives_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def refuse(*_: object, **__: object) -> SolverResult:
            raise gurobipy.GurobiError(GRB.Error.SIZE_LIMIT_EXCEEDED, "model too large for size-limited license")

        program, worth = _dense_program(10)
        monkeypatch.setattr(_gurobi, "_maximize_matrix_form", refuse)

        assert (
            _gurobi.maximize_with_gurobi(
                program.to_matrix_form(worth),
                time_limit=None,
                node_limit=None,
                relative_gap=1e-6,
                presolve_with_highs=False,
            )
            is None
        )

    def test_a_program_too_large_for_the_size_limited_license_is_solved_by_highs(self) -> None:
        if not _gurobis_license_is_size_limited():
            pytest.skip("Gurobi's license here is not size-limited")
        program, worth = _dense_program(2100)

        by_highs = program.maximize(worth, solver=Solver.HIGHS, time_limit=None, node_limit=None, relative_gap=1e-6)
        refused = program.maximize(worth, solver=Solver.GUROBI, time_limit=None, node_limit=None, relative_gap=1e-6)

        assert refused.solver is Solver.HIGHS
        assert refused.objective == pytest.approx(by_highs.objective)

    def test_a_plan_gurobi_refuses_is_highs_s_and_the_one_it_finds_alone(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def refuse(*_: object, **__: object) -> SolverResult:
            raise gurobipy.GurobiError(GRB.Error.NO_LICENSE, "no Gurobi license found")

        # A barracks with a tech lab and stimpack's 100 minerals and 100 vespene: a program HiGHS's presolve leaves
        # Gurobi hundreds of variables of.
        ready_for_stimpack = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
        )
        stimpack_alone = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)

        by_highs = make_best_plan(ready_for_stimpack, stimpack_alone, horizon_seconds=120)
        monkeypatch.setattr(_gurobi, "_maximize_matrix_form", refuse)
        refused = make_best_plan(
            ready_for_stimpack, stimpack_alone, horizon_seconds=120, solver=Solver.GUROBI, found_by=Solver.HIGHS
        )

        assert refused.items == by_highs.items
        assert refused.reward == pytest.approx(by_highs.reward)

    def test_highs_taking_over_from_gurobi_has_what_is_left_of_the_time_limit(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gurobi refusing a program after the time limit leaves HiGHS no time, and the solve no values."""

        def refuse_late(*_: object, **__: object) -> None:
            time.sleep(0.02)

        monkeypatch.setattr("sc2nachos.extensions.planner._milp._linear_program.maximize_with_gurobi", refuse_late)
        program, worth = _dense_program(10)
        solution = program.maximize(worth, solver=Solver.GUROBI, time_limit=0.01, node_limit=None, relative_gap=1e-4)

        assert solution.values is None
        assert solution.solver is Solver.HIGHS
        assert solution.seconds >= 0.02
