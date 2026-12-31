"""What a program is solved with, and when the solve may stop."""

from dataclasses import dataclass
from typing import final

from sc2nachos.extensions.planner._milp._solver import Solver


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class SolverSettings:
    """The solver of a program, the limits it solves within and how it runs.

    Raises `ValueError` for a time or node limit not above 0, or a negative relative gap.
    """

    solver: Solver
    """The solver to use. HiGHS solves a program that Gurobi refuses."""
    time_limit: float | None
    """The most seconds of wall-clock time the solve may take, unlimited if `None`."""
    node_limit: int | None
    """The most nodes of branching, unlimited if `None`."""
    relative_gap: float
    """How far from the best the solver may stop, once it has proven its values that close, as a fraction of the
    objective."""
    display: bool
    """Whether the solver prints its log of the solve."""
    gurobi_threads: int
    """How many threads Gurobi solves on."""
    gurobi_presolve_with_highs: bool
    """Whether Gurobi solves what HiGHS's presolve leaves of the program, rather than the program as it is."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for an invalid field."""
        if self.time_limit is not None and self.time_limit <= 0:
            raise ValueError(f"a time limit must be above 0 seconds, not {self.time_limit}")
        if self.node_limit is not None and self.node_limit <= 0:
            raise ValueError(f"a node limit must be above 0, not {self.node_limit}")
        if self.relative_gap < 0:
            raise ValueError(f"the relative gap must not be negative, not {self.relative_gap}")
