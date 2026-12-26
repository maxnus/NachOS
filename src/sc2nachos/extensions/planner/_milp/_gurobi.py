"""Solving a program with Gurobi, on what HiGHS's presolve leaves of it. gurobipy and highspy are imported only where
they are used, since they are an optional install."""

from __future__ import annotations

import dataclasses
import time
from typing import TYPE_CHECKING

import numpy as np
from loguru import logger

from sc2nachos.extensions.planner._milp._highs_presolve import HighsPresolve
from sc2nachos.extensions.planner._milp._matrix_form import FloatArray, MatrixForm, SolverResult
from sc2nachos.extensions.planner._milp._solver import Solver

if TYPE_CHECKING:
    import gurobipy as gp
    from scipy.sparse import csr_array


def check_gurobi_starts() -> None:
    """Raise `ImportError` if gurobipy or highspy is not installed, and `RuntimeError` if Gurobi cannot start, as
    without a license."""
    try:
        import gurobipy as gp
        import highspy  # noqa: F401
    except ImportError as error:
        message = "Solver.GUROBI needs gurobipy and highspy, which `pip install sc2nachos[gurobi]` installs"
        raise ImportError(message) from error
    try:
        gp.Env(params={"OutputFlag": 0}).dispose()
    except gp.GurobiError as error:
        raise RuntimeError(f"Gurobi cannot start: {error}") from error


def maximize_with_gurobi(
    form: MatrixForm,
    *,
    time_limit: float | None,
    node_limit: int | None,
    relative_gap: float,
    presolve_with_highs: bool = True,
    threads: int = 1,
    display: bool = False,
) -> SolverResult | None:
    """The best values Gurobi finds for `form` on `threads` threads, within `time_limit` seconds of wall-clock time and
    `node_limit` nodes of branching, each unlimited if `None`. It stops once it has proven its values within
    `relative_gap` of the best, relative to the objective less its constant. With `display`, Gurobi prints its log of
    the solve.

    With `presolve_with_highs`, the default, Gurobi solves what HiGHS's presolve leaves of `form`, which is what fits
    most programs into Gurobi's size-limited license, and HiGHS's postsolve maps its values back; both count against
    `time_limit`. Without it Gurobi is handed `form` as it is, for a license that takes it.

    `None`, logged as a warning, where Gurobi refuses the program, as one larger than its license allows, or HiGHS
    cannot map Gurobi's values back.
    """
    import gurobipy as gp

    started = time.perf_counter()
    presolve = None
    form_to_solve = form
    remaining = time_limit
    if presolve_with_highs:
        presolve = HighsPresolve.presolve_matrix_form(form, time_limit=time_limit)
        if presolve.presolved_matrix_form is None:
            message = f"HiGHS's presolve ended {presolve.outcome.value}"
            return SolverResult.not_found(seconds=time.perf_counter() - started, message=message, solver=Solver.GUROBI)

        form_to_solve = presolve.presolved_matrix_form
        remaining = None if time_limit is None else time_limit - (time.perf_counter() - started)
        if remaining is not None and remaining <= 0:
            message = "the time limit was reached in HiGHS's presolve"
            return SolverResult.not_found(seconds=time.perf_counter() - started, message=message, solver=Solver.GUROBI)

    try:
        result = _maximize_matrix_form(
            form_to_solve,
            time_limit=remaining,
            node_limit=node_limit,
            relative_gap=relative_gap,
            threads=threads,
            display=display,
        )
    except gp.GurobiError as error:
        logger.warning("Gurobi refused the program: {}", error)
        return None

    if result.values is None or presolve is None:
        return dataclasses.replace(result, seconds=time.perf_counter() - started)

    values = presolve.postsolved(result.values)
    if values is None:
        logger.warning("HiGHS could not map Gurobi's values back to the program")
        return None

    return dataclasses.replace(
        result,
        values=values,
        objective=float(form.objective_coefficients @ values) + form.objective_constant,
        seconds=time.perf_counter() - started,
    )


def _maximize_matrix_form(
    form: MatrixForm,
    *,
    time_limit: float | None,
    node_limit: int | None,
    relative_gap: float,
    threads: int,
    display: bool,
) -> SolverResult:
    """The greatest objective Gurobi finds for `form` on `threads` threads within its limits, printing its log with
    `display`. A program of no variables needs no Gurobi. Raises `gurobipy.GurobiError` where Gurobi refuses it."""
    import gurobipy as gp
    from gurobipy import GRB

    variable_count = len(form.objective_coefficients)
    if variable_count == 0:
        return SolverResult(
            values=np.zeros(0),
            objective=form.objective_constant,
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
            lb=form.variable_lower_bounds,
            ub=form.variable_upper_bounds,
            vtype=np.where(form.is_integral, GRB.INTEGER, GRB.CONTINUOUS),
        )
        model.setObjective(form.objective_coefficients @ variables + form.objective_constant, GRB.MAXIMIZE)
        _add_rows(model, variables, form.matrix, lower=form.row_lower_bounds, upper=form.row_upper_bounds)
        model.optimize()
        message = _gurobi_status_to_name(model.Status)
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


def _add_rows(model: gp.Model, variables: gp.MVar, matrix: csr_array, *, lower: FloatArray, upper: FloatArray) -> None:
    """Hold each row of `matrix` times `variables` between its bound in `lower` and in `upper`. A row held between two
    bounds becomes an equality to a variable of its own between them, as Gurobi's `addRange` makes it."""
    bounded_below = np.isfinite(lower)
    bounded_above = np.isfinite(upper)
    equal = bounded_below & bounded_above & (lower == upper)
    ranged = bounded_below & bounded_above & ~equal
    if equal.any():
        model.addConstr(matrix[equal] @ variables == upper[equal])
    if (at_most := ~bounded_below & bounded_above).any():
        model.addConstr(matrix[at_most] @ variables <= upper[at_most])
    if (at_least := bounded_below & ~bounded_above).any():
        model.addConstr(matrix[at_least] @ variables >= lower[at_least])
    if ranged.any():
        ranges = model.addMVar(int(ranged.sum()), lb=lower[ranged], ub=upper[ranged])
        model.addConstr(matrix[ranged] @ variables - ranges == 0)


def _gurobi_status_to_name(status: int) -> str:
    """The name of Gurobi's status code `status`, as `OPTIMAL` or `TIME_LIMIT`."""
    from gurobipy import GRB

    names = (name for name in dir(GRB.Status) if name.isupper() and getattr(GRB.Status, name) == status)
    return next(names, f"status {status}")
