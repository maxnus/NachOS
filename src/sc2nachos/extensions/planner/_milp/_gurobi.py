"""What `MatrixForm` needs of Gurobi beside the solve itself. gurobipy and highspy are imported only where they are
used, since they are an optional install."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    import gurobipy as gp
    from scipy.sparse import csr_array

    from sc2nachos.extensions.planner._milp._matrix_form import FloatArray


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


def add_rows_to_gurobi_model(
    model: gp.Model, variables: gp.MVar, matrix: csr_array, *, lower: FloatArray, upper: FloatArray
) -> None:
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


def name_of_gurobi_status(status: int) -> str:
    """The name of Gurobi's status code `status`, as `OPTIMAL` or `TIME_LIMIT`."""
    from gurobipy import GRB

    names = (name for name in dir(GRB.Status) if name.isupper() and getattr(GRB.Status, name) == status)
    return next(names, f"status {status}")
