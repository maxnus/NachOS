"""What a program is solved with, and when the solve may stop."""

from dataclasses import dataclass
from typing import final

from sc2nachos.extensions.planner._milp._solver import Solver


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class SolverSettings:
    """The solver of a program, the limits it solves within and how it runs."""

    solver: Solver
    """The solver asked first."""
    time_limit: float | None
    """The most seconds of wall-clock time the solve may take, unlimited if `None`."""
    node_limit: int | None
    """The most nodes of branching, unlimited if `None`."""
    relative_gap: float
    """The solver stops once it has proven its values within this of the best, relative to the objective."""
    display: bool = False
    """Whether the solver prints its log of the solve."""
    gurobi_threads: int = 1
    """How many threads Gurobi solves on."""
    gurobi_presolve_with_highs: bool = True
    """Whether Gurobi solves what HiGHS's presolve leaves of the program, rather than the program as it is."""
