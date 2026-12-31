"""The build planner's solvers: HiGHS, its presolve, and Gurobi with HiGHS behind it."""

import time

import gurobipy
import numpy as np
import pytest
from gurobipy import GRB

from planner_support import GAME_DATA, make_best_plan, make_game_start_state
from sc2nachos import GameTime
from sc2nachos.extensions.planner import Reward, Solver, StatePlanner
from sc2nachos.extensions.planner._milp import LinearProgram, RowExpression, SolverSettings
from sc2nachos.extensions.planner._milp._highs_presolve import HighsPresolve, PresolveOutcome
from sc2nachos.extensions.planner._milp._matrix_form import MatrixForm, SolverResult
from sc2nachos.ids import UnitTypeId, UpgradeId


def _dense_program(size: int) -> tuple[LinearProgram, RowExpression]:
    """A linear program of `size` variables between 0 and 1, each worth 0 to 1, under 20 random constraints, each at
    most 5, which HiGHS's presolve leaves whole, and the objective of their worth."""
    generator = np.random.default_rng(0)
    program = LinearProgram()
    variables = program.add_variables(size, upper=1.0)
    constraints = RowExpression(20)
    constraints.add_coefficients(variables, generator.normal(size=(20, size)))
    program.add_constraints(constraints, upper=5.0)
    worth = RowExpression(1)
    worth.add_coefficients(variables, generator.uniform(size=(1, size)))
    return program, worth


def _make_solver_settings(solver: Solver, *, time_limit: float | None = None) -> SolverSettings:
    """Settings that solve with `solver` to a relative gap of 1e-6, within `time_limit` seconds if it is given."""
    return SolverSettings(
        solver=solver,
        time_limit=time_limit,
        node_limit=None,
        relative_gap=1e-6,
        display=False,
        gurobi_threads=1,
        gurobi_presolve_with_highs=True,
    )


def _program_of_one_whole_number(*, lower: float, upper: float) -> MatrixForm:
    """A program of one whole number between `lower` and `upper`, to make as large as it goes."""
    program = LinearProgram()
    count = program.add_variables(1, lower=lower, upper=upper, integral=True)
    worth = RowExpression(1)
    worth.add_coefficients(count, 1.0)
    return program.to_matrix_form(worth)


def _gurobis_license_is_size_limited() -> bool:
    """Whether Gurobi's license refuses a program of 2001 variables, as the size-limited one of gurobipy does."""
    with gurobipy.Env(params={"OutputFlag": 0}) as environment, gurobipy.Model(env=environment) as model:
        model.addMVar(2001)
        try:
            model.optimize()
        except gurobipy.GurobiError as error:
            return error.errno == GRB.Error.SIZE_LIMIT_EXCEEDED
    return False


class TestMaximizeWithRoundedIntegers:
    """A whole number and a fraction beside it, at most 3 together, the fraction worth more and at most 1.5."""

    @staticmethod
    def _maximize(values: list[float], *, fraction_at_least: float = 0.0) -> list[float] | None:
        program = LinearProgram()
        whole = program.add_variables(1, upper=5.0, integral=True)
        fraction = program.add_variables(1, lower=fraction_at_least, upper=1.5)
        together = RowExpression(1)
        together.add_coefficients(whole, 1.0)
        together.add_coefficients(fraction, 1.0)
        program.add_constraints(together, upper=3.0)
        worth = RowExpression(1)
        worth.add_coefficients(whole, 1.0)
        worth.add_coefficients(fraction, 2.0)
        found = program.maximize_with_rounded_integers(worth, np.array(values)).values
        return None if found is None else found.tolist()

    def test_the_others_fit_the_whole_number_nearest(self) -> None:
        assert self._maximize([1.999999, 1.000001]) == pytest.approx([2.0, 1.0], abs=1e-9)

    def test_there_are_none_where_nothing_fits_it(self) -> None:
        assert self._maximize([2.6, 0.4], fraction_at_least=0.4) is None


class TestRowExpression:
    def test_its_weighted_sum_is_a_row_to_each_row_of_weights(self) -> None:
        """Rows of x + 1 and 2y + 3, weighted 1 and 1, then 0 and 2: x + 2y + 4 and 4y + 6, at x = 5 and y = 7."""
        program = LinearProgram()
        pair = program.add_variables(2)
        expression = RowExpression(2)
        expression.add_coefficients(pair, np.array([[1.0, 0.0], [0.0, 2.0]]))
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
        left = presolve.presolved_matrix_form.maximize_with_highs(time_limit=None, node_limit=None, relative_gap=1e-9)
        assert left.values is not None
        values = presolve.postsolved(left.values)
        whole = form.maximize_with_highs(time_limit=None, node_limit=None, relative_gap=1e-9)

        assert values is not None
        assert float(form.objective_coefficients @ values) + form.objective_constant == pytest.approx(whole.objective)

    def test_highs_presolve_that_fixes_every_variable_leaves_a_program_of_none(self) -> None:
        form = _program_of_one_whole_number(lower=0.0, upper=3.5)

        presolve = HighsPresolve.presolve_matrix_form(form, time_limit=None)

        assert presolve.outcome is PresolveOutcome.SOLVED
        assert presolve.presolved_matrix_form is not None
        assert len(presolve.presolved_matrix_form.objective_coefficients) == 0
        assert presolve.postsolved(np.zeros(0)) == pytest.approx([3.0])

    def test_highs_presolve_of_a_program_no_values_satisfy_leaves_none(self) -> None:
        form = _program_of_one_whole_number(lower=0.2, upper=0.8)

        presolve = HighsPresolve.presolve_matrix_form(form, time_limit=None)

        assert presolve.outcome is PresolveOutcome.INFEASIBLE
        assert presolve.presolved_matrix_form is None
        with pytest.raises(ValueError, match="ended infeasible"):
            presolve.postsolved(np.zeros(0))

    def test_gurobi_solves_a_program_presolve_leaves_whole_to_what_highs_finds(self) -> None:
        program, worth = _dense_program(1900)
        solutions = [program.maximize(worth, _make_solver_settings(solver)) for solver in Solver]

        assert [solution.solver for solution in solutions] == list(Solver)
        assert all(solution.is_optimal for solution in solutions)
        by_highs, by_gurobi = solutions
        assert by_gurobi.objective == pytest.approx(by_highs.objective, rel=1e-6)

    def test_gurobi_without_highs_presolve_solves_the_program_as_it_is_to_what_highs_finds(self) -> None:
        program, worth = _dense_program(100)
        form = program.to_matrix_form(worth)

        by_gurobi = form.maximize_with_gurobi(
            time_limit=None, node_limit=None, relative_gap=1e-6, presolve_with_highs=False
        )
        by_highs = form.maximize_with_highs(time_limit=None, node_limit=None, relative_gap=1e-6)

        assert by_gurobi is not None
        assert by_gurobi.solver is Solver.GUROBI
        assert by_gurobi.is_optimal
        assert by_gurobi.objective == pytest.approx(by_highs.objective, rel=1e-6)
        assert by_gurobi.presolved_size is None
        assert by_highs.presolved_size is None

    def test_a_plan_gurobi_found_says_how_large_what_the_presolve_left_was(self) -> None:
        """The same program as `test_a_plan_gurobi_refuses_is_highs_s_and_the_one_it_finds_alone`: the presolve leaves
        less of it, and Gurobi handed the program as it is reports none."""
        ready_for_stimpack = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
        )
        stimpack_alone = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)

        (report,) = make_best_plan(
            ready_for_stimpack, stimpack_alone, horizon_seconds=120, solver=Solver.GUROBI
        ).solve_report.stages
        (without_presolve,) = make_best_plan(
            ready_for_stimpack,
            stimpack_alone,
            horizon_seconds=120,
            solver=Solver.GUROBI,
            gurobi_presolve_with_highs=False,
        ).solve_report.stages

        assert report.solver is Solver.GUROBI
        assert report.presolved_program_size is not None
        assert 0 < report.presolved_program_size.variable_count < report.program_size.variable_count
        assert 0 < report.presolved_program_size.constraint_count < report.program_size.constraint_count
        assert report.presolved_program_size.integral_variable_count <= report.program_size.integral_variable_count
        assert without_presolve.solver is Solver.GUROBI
        assert without_presolve.program_size == report.program_size
        assert without_presolve.presolved_program_size is None

    def test_a_program_gurobi_refuses_without_highs_presolve_gives_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def refuse(*_: object, **__: object) -> SolverResult:
            raise gurobipy.GurobiError(GRB.Error.SIZE_LIMIT_EXCEEDED, "model too large for size-limited license")

        program, worth = _dense_program(10)
        monkeypatch.setattr(MatrixForm, "_optimize_gurobi_model", refuse)
        form = program.to_matrix_form(worth)

        refused = form.maximize_with_gurobi(
            time_limit=None, node_limit=None, relative_gap=1e-6, presolve_with_highs=False
        )

        assert refused is None

    def test_highs_prints_its_log_of_a_solve_only_where_asked_to_display_it(
        self, capfd: pytest.CaptureFixture[str]
    ) -> None:
        form = _program_of_one_whole_number(lower=0.0, upper=3.5)

        form.maximize_with_highs(time_limit=None, node_limit=None, relative_gap=1e-6)
        quiet = capfd.readouterr().out
        form.maximize_with_highs(time_limit=None, node_limit=None, relative_gap=1e-6, display=True)
        displayed = capfd.readouterr().out

        assert quiet == ""
        assert "HiGHS" in displayed

    def test_a_planners_solver_arguments_reach_the_solvers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Gurobi refusing the program, so that HiGHS is asked too."""
        handed: list[dict[str, object]] = []

        def refuse(_: MatrixForm, **arguments: object) -> None:
            handed.append(arguments)

        def find_no_values(_: MatrixForm, **arguments: object) -> SolverResult:
            handed.append(arguments)
            return SolverResult.not_found(seconds=0.0, message="not solved", solver=Solver.HIGHS)

        monkeypatch.setattr(MatrixForm, "maximize_with_gurobi", refuse)
        monkeypatch.setattr(MatrixForm, "maximize_with_highs", find_no_values)
        planner = StatePlanner(
            GAME_DATA, solver=Solver.GUROBI, solver_display=True, gurobi_threads=2, gurobi_presolve_with_highs=False
        )

        plan = planner.plan(Reward(half_life=None), make_game_start_state(), horizon=GameTime(seconds=60))

        assert plan is None
        by_gurobi, by_highs = handed
        assert (by_gurobi["display"], by_gurobi["threads"], by_gurobi["presolve_with_highs"]) == (True, 2, False)
        assert by_highs["display"] is True

    def test_gurobi_solves_on_the_threads_it_is_handed(self) -> None:
        program, worth = _dense_program(100)
        form = program.to_matrix_form(worth)

        on_one = form.maximize_with_gurobi(time_limit=None, node_limit=None, relative_gap=1e-6)
        on_two = form.maximize_with_gurobi(time_limit=None, node_limit=None, relative_gap=1e-6, threads=2)

        assert on_one is not None
        assert on_two is not None
        assert on_two.is_optimal
        assert on_two.objective == pytest.approx(on_one.objective, rel=1e-6)

    def test_a_program_too_large_for_the_size_limited_license_is_solved_by_highs(self) -> None:
        if not _gurobis_license_is_size_limited():
            pytest.skip("Gurobi's license here is not size-limited")
        program, worth = _dense_program(2100)

        by_highs = program.maximize(worth, _make_solver_settings(Solver.HIGHS))
        refused = program.maximize(worth, _make_solver_settings(Solver.GUROBI))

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
        monkeypatch.setattr(MatrixForm, "_optimize_gurobi_model", refuse)
        refused = make_best_plan(ready_for_stimpack, stimpack_alone, horizon_seconds=120, solver=Solver.GUROBI)

        assert by_highs.solve_report.solver is Solver.HIGHS
        assert refused.solve_report.solver is Solver.HIGHS
        assert refused.items == by_highs.items
        assert refused.reward == pytest.approx(by_highs.reward)

    def test_highs_taking_over_from_gurobi_has_what_is_left_of_the_time_limit(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gurobi refusing a program after the time limit leaves HiGHS no time, and the solve no values."""

        def refuse_late(*_: object, **__: object) -> None:
            time.sleep(0.02)

        monkeypatch.setattr(MatrixForm, "maximize_with_gurobi", refuse_late)
        program, worth = _dense_program(10)
        solution = program.maximize(worth, _make_solver_settings(Solver.GUROBI, time_limit=0.01))

        assert solution.values is None
        assert solution.solver is Solver.HIGHS
        assert solution.seconds >= 0.02
