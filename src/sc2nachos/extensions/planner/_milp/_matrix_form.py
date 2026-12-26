"""A mixed-integer linear program as the solvers take it, and the result of solving it."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import final

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import csr_array

from sc2nachos.extensions.planner._milp._solver import Solver

type FloatArray = NDArray[np.float64]
type BoolArray = NDArray[np.bool_]
type IntArray = NDArray[np.intp]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class MatrixForm:
    """A mixed-integer linear program to maximize, as matrices."""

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
