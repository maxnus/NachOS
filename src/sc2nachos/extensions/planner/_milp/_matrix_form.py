"""A mixed-integer linear program as the solvers take it, and the result of solving it."""

from __future__ import annotations

import dataclasses
import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

import numpy as np
from loguru import logger
from numpy.typing import NDArray
from scipy.optimize import milp
from scipy.sparse import csc_array, csr_array

from sc2nachos.extensions.planner._milp._solver import ProgramSize, Solver

if TYPE_CHECKING:
    import highspy

type FloatArray = NDArray[np.float64]
type BoolArray = NDArray[np.bool_]
type IntArray = NDArray[np.intp]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class SolverResult:
    """What a solver found for a program."""

    values: FloatArray | None
    """Each variable's value, or `None` if it found none within its limits."""
    objective: float
    """The objective's value, `nan` without values."""
    gap: float
    """Its bound on how far the objective may be from the best, relative to it."""
    is_optimal: bool
    """Whether it proved the values the best, to the relative gap it was asked for."""
    seconds: float
    """The wall-clock seconds it took."""
    message: str
    """The solver's own words for how the solve ended, as `TIME_LIMIT`."""
    solver: Solver
    """The solver that was used."""
    presolved_size: ProgramSize | None = None
    """The size of what HiGHS's presolve left of the program, where the solver was handed that rather than the program
    itself: Gurobi, by default. `None` otherwise."""

    @classmethod
    def not_found(cls, *, seconds: float, message: str, solver: Solver) -> SolverResult:
        """The result of a solve by `solver` that found no values in `seconds`, and ended with `message`."""
        return cls(
            values=None,
            objective=math.nan,
            gap=math.inf,
            is_optimal=False,
            seconds=seconds,
            message=message,
            solver=solver,
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class MatrixForm:
    """A mixed-integer linear program to maximize, as matrices, which HiGHS or Gurobi solves. gurobipy and highspy
    are imported only where they are used, since they are an optional install."""

    objective_coefficients: FloatArray
    """The objective's coefficient on each variable."""
    objective_constant: float
    """The objective's constant term, which no variable multiplies."""
    matrix: csr_array
    """Each row's coefficients, a column to each variable."""
    row_lower_bounds: FloatArray
    """Each row's lower bound, `-inf` for none."""
    row_upper_bounds: FloatArray
    """Each row's upper bound, `inf` for none."""
    variable_lower_bounds: FloatArray
    """Each variable's lower bound, `-inf` for none."""
    variable_upper_bounds: FloatArray
    """Each variable's upper bound, `inf` for none."""
    is_integral: BoolArray
    """Whether each variable is integral."""

    @property
    def size(self) -> ProgramSize:
        """How large the program is."""
        return ProgramSize(
            variable_count=len(self.objective_coefficients),
            integral_variable_count=int(self.is_integral.sum()),
            constraint_count=len(self.row_lower_bounds),
        )

    @classmethod
    def from_highs_lp(cls, program: highspy.HighsLp) -> Self:
        """`program`, which minimizes, as a program to maximize the negative of its objective."""
        import highspy

        shape = (program.num_row_, program.num_col_)
        if program.num_row_ == 0:
            # A presolve that removes every row leaves the matrix it was handed in place.
            matrix = csr_array(shape)
        else:
            stored = program.a_matrix_
            parts = (np.asarray(stored.value_), np.asarray(stored.index_), np.asarray(stored.start_))
            is_stored_by_column = stored.format_ == highspy.MatrixFormat.kColwise
            matrix = csr_array(csc_array(parts, shape=shape)) if is_stored_by_column else csr_array(parts, shape=shape)
        is_integral = [kind == highspy.HighsVarType.kInteger for kind in program.integrality_]
        return cls(
            objective_coefficients=-np.asarray(program.col_cost_, dtype=float),
            objective_constant=-float(program.offset_),
            matrix=matrix,
            row_lower_bounds=np.asarray(program.row_lower_, dtype=float),
            row_upper_bounds=np.asarray(program.row_upper_, dtype=float),
            variable_lower_bounds=np.asarray(program.col_lower_, dtype=float),
            variable_upper_bounds=np.asarray(program.col_upper_, dtype=float),
            is_integral=np.asarray(is_integral, dtype=bool) if is_integral else np.zeros(program.num_col_, dtype=bool),
        )

    def to_highs_lp(self) -> highspy.HighsLp:
        """The program as HiGHS takes one, to minimize its objective's negative without its constant."""
        import highspy

        row_count = len(self.row_lower_bounds)
        variable_count = len(self.objective_coefficients)
        program = highspy.HighsLp()
        program.num_row_ = row_count
        program.num_col_ = variable_count
        program.col_cost_ = -self.objective_coefficients
        program.col_lower_ = self.variable_lower_bounds
        program.col_upper_ = self.variable_upper_bounds
        program.row_lower_ = self.row_lower_bounds
        program.row_upper_ = self.row_upper_bounds
        program.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        program.a_matrix_.num_row_ = row_count
        program.a_matrix_.num_col_ = variable_count
        program.a_matrix_.start_ = self.matrix.indptr.astype(np.int32)
        program.a_matrix_.index_ = self.matrix.indices.astype(np.int32)
        program.a_matrix_.value_ = self.matrix.data
        program.integrality_ = [
            highspy.HighsVarType.kInteger if is_integral else highspy.HighsVarType.kContinuous
            for is_integral in self.is_integral
        ]
        return program

    def maximize_with_highs(
        self, *, time_limit: float | None, node_limit: int | None, relative_gap: float, display: bool = False
    ) -> SolverResult:
        """The best values HiGHS finds, through SciPy, within `time_limit` seconds of wall-clock time and `node_limit`
        nodes of branching, each unlimited if `None`. It stops once it has proven its values within `relative_gap` of
        the best, relative to the objective. With `display`, HiGHS prints its log of the solve."""
        options: dict[str, float | int | bool] = {"disp": display, "mip_rel_gap": relative_gap}
        if time_limit is not None:
            options["time_limit"] = time_limit
        if node_limit is not None:
            options["node_limit"] = node_limit
        started = time.perf_counter()
        result = milp(
            -self.objective_coefficients,
            constraints=(self.matrix, self.row_lower_bounds, self.row_upper_bounds),
            bounds=(self.variable_lower_bounds, self.variable_upper_bounds),
            integrality=self.is_integral.astype(float),
            options=options,
        )
        seconds = time.perf_counter() - started
        if result.x is None:
            return SolverResult.not_found(seconds=seconds, message=str(result.message), solver=Solver.HIGHS)

        gap = getattr(result, "mip_gap", None)
        return SolverResult(
            values=np.asarray(result.x, dtype=float),
            objective=-float(result.fun) + self.objective_constant,
            gap=0.0 if gap is None else float(gap),
            # Scipy's status 0: the solver proved its values the best, to the gap asked for.
            is_optimal=result.status == 0,
            seconds=seconds,
            message=str(result.message),
            solver=Solver.HIGHS,
        )

    def maximize_with_gurobi(
        self,
        *,
        time_limit: float | None,
        node_limit: int | None,
        relative_gap: float,
        presolve_with_highs: bool = True,
        threads: int = 1,
        display: bool = False,
    ) -> SolverResult | None:
        """The best values Gurobi finds on `threads` threads, within `time_limit` seconds of wall-clock time and
        `node_limit` nodes of branching, each unlimited if `None`. It stops once it has proven its values within
        `relative_gap` of the best, relative to the objective less its constant. With `display`, Gurobi prints its log
        of the solve.

        With `presolve_with_highs`, the default, Gurobi solves what HiGHS's presolve leaves of the program, which is
        what fits most programs into Gurobi's size-limited license, and HiGHS's postsolve maps its values back; both
        count against `time_limit`. Without it Gurobi is handed the whole program, for a license that takes it.

        `None`, logged as a warning, where Gurobi refuses the program, as one larger than its license allows, or HiGHS
        cannot map Gurobi's values back.
        """
        import gurobipy as gp

        from sc2nachos.extensions.planner._milp._highs_presolve import HighsPresolve

        started = time.perf_counter()
        if not presolve_with_highs:
            try:
                result = self._optimize_gurobi_model(
                    time_limit=time_limit,
                    node_limit=node_limit,
                    relative_gap=relative_gap,
                    threads=threads,
                    display=display,
                )
            except gp.GurobiError as error:
                logger.warning("Gurobi refused the program of {}: {}", self.size.to_string(), error)
                return None

            return dataclasses.replace(result, seconds=time.perf_counter() - started)

        presolve = HighsPresolve.presolve_matrix_form(self, time_limit=time_limit)
        if presolve.presolved_matrix_form is None:
            message = f"HiGHS's presolve ended {presolve.outcome.value}"
            return SolverResult.not_found(seconds=time.perf_counter() - started, message=message, solver=Solver.GUROBI)

        seconds_left = None if time_limit is None else time_limit - (time.perf_counter() - started)
        if seconds_left is not None and seconds_left <= 0:
            message = "the time limit was reached in HiGHS's presolve"
            return SolverResult.not_found(seconds=time.perf_counter() - started, message=message, solver=Solver.GUROBI)

        result = presolve.presolved_matrix_form.maximize_with_gurobi(
            time_limit=seconds_left,
            node_limit=node_limit,
            relative_gap=relative_gap,
            presolve_with_highs=False,
            threads=threads,
            display=display,
        )
        if result is None:
            return None

        result = dataclasses.replace(result, presolved_size=presolve.presolved_matrix_form.size)
        if result.values is None:
            return dataclasses.replace(result, seconds=time.perf_counter() - started)

        values = presolve.postsolved(result.values)
        if values is None:
            logger.warning("HiGHS could not map Gurobi's values back to the program")
            return None

        return dataclasses.replace(
            result,
            values=values,
            objective=float(self.objective_coefficients @ values) + self.objective_constant,
            seconds=time.perf_counter() - started,
        )

    def _optimize_gurobi_model(
        self, *, time_limit: float | None, node_limit: int | None, relative_gap: float, threads: int, display: bool
    ) -> SolverResult:
        """The greatest objective Gurobi finds for the program, handed to it as a Gurobi model of every row and
        variable, on `threads` threads within its limits, printing its log with `display`. A program of no variables
        needs no Gurobi. Raises `gurobipy.GurobiError` where Gurobi refuses it."""
        import gurobipy as gp
        from gurobipy import GRB

        from sc2nachos.extensions.planner._milp._gurobi import add_rows_to_gurobi_model, name_of_gurobi_status

        variable_count = len(self.objective_coefficients)
        if variable_count == 0:
            return SolverResult(
                values=np.zeros(0),
                objective=self.objective_constant,
                gap=0.0,
                is_optimal=True,
                seconds=0.0,
                message="nothing to solve",
                solver=Solver.GUROBI,
            )

        parameters: dict[str, float | int] = {"OutputFlag": int(display), "Threads": threads, "MIPGap": relative_gap}
        if time_limit is not None:
            parameters["TimeLimit"] = time_limit
        if node_limit is not None:
            parameters["NodeLimit"] = node_limit
        with gp.Env(params=parameters) as environment, gp.Model(env=environment) as model:
            variables = model.addMVar(
                variable_count,
                lb=self.variable_lower_bounds,
                ub=self.variable_upper_bounds,
                vtype=np.where(self.is_integral, GRB.INTEGER, GRB.CONTINUOUS),
            )
            model.setObjective(self.objective_coefficients @ variables + self.objective_constant, GRB.MAXIMIZE)
            add_rows_to_gurobi_model(
                model, variables, self.matrix, lower=self.row_lower_bounds, upper=self.row_upper_bounds
            )
            model.optimize()
            message = name_of_gurobi_status(model.Status)
            if model.SolCount == 0:
                return SolverResult.not_found(seconds=model.Runtime, message=message, solver=Solver.GUROBI)

            return SolverResult(
                values=np.asarray(variables.X, dtype=float),
                objective=float(model.ObjVal),
                gap=float(model.MIPGap) if model.IsMIP else 0.0,
                is_optimal=model.Status == GRB.OPTIMAL,
                seconds=model.Runtime,
                message=message,
                solver=Solver.GUROBI,
            )
