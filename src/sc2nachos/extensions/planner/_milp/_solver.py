"""The solvers the build planner finds a plan with."""

from dataclasses import dataclass
from enum import Enum
from typing import final


class Solver(Enum):
    """The solver the build planner finds a plan with."""

    HIGHS = "highs"
    """HiGHS, through SciPy."""
    GUROBI = "gurobi"
    """Gurobi, an optional install, on one thread unless the planner's `gurobi_threads` says otherwise. By default,
    the planner's `gurobi_presolve_with_highs`, Gurobi solves what HiGHS's presolve leaves of the program, and HiGHS's
    postsolve maps Gurobi's values back. With the size-limited license gurobipy comes with, the program left must have
    at most 2000 variables and 2000 rows, a row held between two bounds taking a variable of its own; a program Gurobi
    refuses, as one larger than that, is solved by HiGHS within what is left of the time limit, and the plan's
    `SolveReport.solver` is then `HIGHS`."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ProgramSize:
    """How large a program is: the more variables that must be whole numbers, the slower it is to solve."""

    variable_count: int
    """How many variables it has."""
    integral_variable_count: int
    """How many of its variables must be whole numbers."""
    constraint_count: int
    """How many constraints it has, each a row of its matrix."""

    def to_string(self) -> str:
        """The size as text, for a log: `"1487 variables, 457 of them whole, 2795 constraints"`."""
        return (
            f"{self.variable_count} variables, {self.integral_variable_count} of them whole, "
            f"{self.constraint_count} constraints"
        )
