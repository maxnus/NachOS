"""A mixed-integer linear program built a run of rows at a time, solved by HiGHS or Gurobi."""

from __future__ import annotations

import dataclasses
import math
import time
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import assert_never, final

import numpy as np
from loguru import logger
from scipy.sparse import coo_array, csr_array

from sc2nachos.extensions.planner._milp._gurobi import maximize_with_gurobi
from sc2nachos.extensions.planner._milp._highs import maximize_with_highs
from sc2nachos.extensions.planner._milp._matrix_form import BoolArray, FloatArray, MatrixForm, SolverResult
from sc2nachos.extensions.planner._milp._solver import Solver


@final
@dataclass(frozen=True, slots=True)
class VariableBlock:
    """A run of a program's variables, from `start`, `size` long."""

    start: int
    """The index of its first variable."""
    size: int
    """How many variables it holds."""

    def to_slice(self) -> slice:
        """Where its variables are among the program's, as a slice of them."""
        return slice(self.start, self.start + self.size)


@final
class RowExpression:
    """A linear expression in each of a run of rows: a matrix of coefficients on each block of variables it involves,
    one row of it to each row, and a constant for each row.

    `add_coefficients` and `add_expression` change the expression they are called on and return it, so that calls
    chain; `selected_rows`, `summed` and `weighted_sums` make a new one.
    """

    __slots__ = ("constant", "rows", "_coefficients")

    def __init__(self, rows: int) -> None:
        self.rows = rows
        self.constant: FloatArray = np.zeros(rows)
        self._coefficients: dict[VariableBlock, FloatArray] = {}

    @property
    def coefficients(self) -> Mapping[VariableBlock, FloatArray]:
        """The matrix of coefficients on each block of variables it involves, a row to each of its rows."""
        return MappingProxyType(self._coefficients)

    def add_coefficients(self, block: VariableBlock, coefficients: FloatArray | float) -> RowExpression:
        """Add to this expression `coefficients` times the variables of `block`: a matrix of a row to each of this
        expression's rows and a column to each of the block's variables, or one number for every one of them. Returns
        this expression."""
        matrix = np.broadcast_to(np.asarray(coefficients, dtype=float), (self.rows, block.size))
        if block in self._coefficients:
            self._coefficients[block] = self._coefficients[block] + matrix
        else:
            self._coefficients[block] = matrix.copy()
        return self

    def add_expression(self, other: RowExpression, factor: FloatArray | float = 1.0) -> RowExpression:
        """Add to this expression another one of as many rows, `other`, row by row: its coefficients and its constant,
        each row times `factor`, one number or one a row. Returns this expression."""
        scale = np.broadcast_to(np.asarray(factor, dtype=float), (self.rows,))
        for block, matrix in other.coefficients.items():
            self.add_coefficients(block, matrix * scale[:, None])
        self.constant = self.constant + other.constant * scale
        return self

    def selected_rows(self, rows: BoolArray) -> RowExpression:
        """A new expression of the rows of this one that `rows` marks."""
        chosen = RowExpression(int(rows.sum()))
        for block, matrix in self._coefficients.items():
            chosen.add_coefficients(block, matrix[rows])
        chosen.constant = self.constant[rows]
        return chosen

    def summed(self, weights: FloatArray) -> RowExpression:
        """A new expression of one row: this expression's rows, each times its weight in `weights`, summed."""
        total = RowExpression(1)
        for block, matrix in self._coefficients.items():
            total.add_coefficients(block, weights @ matrix)
        total.constant = np.array([weights @ self.constant])
        return total

    def weighted_sums(self, weights: FloatArray) -> RowExpression:
        """A new expression of a row to each row of `weights`: this expression's rows, each times its weight in that
        row, summed."""
        sums = RowExpression(weights.shape[0])
        for block, matrix in self._coefficients.items():
            sums.add_coefficients(block, weights @ matrix)
        sums.constant = weights @ self.constant
        return sums

    def values_at(self, variable_values: FloatArray) -> FloatArray:
        """Each row's value with the program's variables at `variable_values`."""
        result = self.constant.copy()
        for block, matrix in self._coefficients.items():
            result += matrix @ variable_values[block.to_slice()]
        return result

    def nonzero_coefficients(self, row_offset: int = 0) -> tuple[list[FloatArray], list[FloatArray], list[FloatArray]]:
        """Each coefficient but 0 as scipy's sparse matrices take them, in coordinate format: its row index, its
        variable index and its value. `row_offset` is added to each row index: the row of a program this expression's
        first row becomes."""
        rows: list[FloatArray] = []
        columns: list[FloatArray] = []
        coefficients: list[FloatArray] = []
        for block, matrix in self._coefficients.items():
            row_indices, column_indices = np.nonzero(matrix)
            rows.append((row_indices + row_offset).astype(float))
            columns.append((column_indices + block.start).astype(float))
            coefficients.append(matrix[row_indices, column_indices])
        return rows, columns, coefficients


@final
class LinearProgram:
    """A mixed-integer linear program: blocks of variables, each bounded and integral or not, and runs of rows, each
    a linear expression held between bounds."""

    __slots__ = ("_columns", "_coefficients", "_integral", "_lower", "_row_lower", "_row_upper", "_rows", "_upper")

    def __init__(self) -> None:
        self._lower: list[FloatArray] = []
        self._upper: list[FloatArray] = []
        self._integral: list[BoolArray] = []
        self._rows: list[FloatArray] = []
        self._columns: list[FloatArray] = []
        self._coefficients: list[FloatArray] = []
        self._row_lower: list[FloatArray] = []
        self._row_upper: list[FloatArray] = []

    @property
    def variable_count(self) -> int:
        """How many variables it holds."""
        return sum(len(lower) for lower in self._lower)

    @property
    def row_count(self) -> int:
        """How many rows it holds."""
        return sum(len(lower) for lower in self._row_lower)

    @property
    def integral_count(self) -> int:
        """How many of its variables are integral."""
        return int(sum(integral.sum() for integral in self._integral))

    def add_variables(
        self,
        size: int,
        *,
        lower: FloatArray | float = 0.0,
        upper: FloatArray | float = math.inf,
        integral: BoolArray | bool = False,
    ) -> VariableBlock:
        """A new block of `size` variables, each between `lower` and `upper` and integral where `integral` says, each
        one value or one a variable."""
        block = VariableBlock(self.variable_count, size)
        self._lower.append(np.broadcast_to(np.asarray(lower, dtype=float), (size,)).copy())
        self._upper.append(np.broadcast_to(np.asarray(upper, dtype=float), (size,)).copy())
        self._integral.append(np.broadcast_to(np.asarray(integral, dtype=bool), (size,)).copy())
        return block

    def add_constraints(
        self, expression: RowExpression, *, lower: FloatArray | float = -math.inf, upper: FloatArray | float = math.inf
    ) -> None:
        """Add a row for each row of `expression`, held between `lower` and `upper`, one value or one a row."""
        rows, columns, coefficients = expression.nonzero_coefficients(row_offset=self.row_count)
        self._rows += rows
        self._columns += columns
        self._coefficients += coefficients
        self._row_lower.append(
            np.broadcast_to(np.asarray(lower, dtype=float), (expression.rows,)) - expression.constant
        )
        self._row_upper.append(
            np.broadcast_to(np.asarray(upper, dtype=float), (expression.rows,)) - expression.constant
        )

    def maximize(
        self,
        objective: RowExpression,
        *,
        solver: Solver = Solver.HIGHS,
        time_limit: float | None,
        node_limit: int | None,
        relative_gap: float,
    ) -> SolverResult:
        """Solve for the greatest `objective`, a single row, with `solver`, HiGHS by default, within `time_limit`
        seconds of wall-clock time and `node_limit` nodes of branching, each unlimited if `None`. The solver stops once
        it has proven its values within `relative_gap` of the best, relative to the objective. A program Gurobi
        refuses, as one larger than its licence allows, HiGHS solves within what is left of `time_limit`."""
        form = self.to_matrix_form(objective)
        started = time.perf_counter()
        match solver:
            case Solver.GUROBI:
                result = maximize_with_gurobi(
                    form, time_limit=time_limit, node_limit=node_limit, relative_gap=relative_gap
                )
                if result is not None:
                    return result

                logger.warning("Gurobi gave no result for the program, so HiGHS solves it")
            case Solver.HIGHS:
                pass
            case _:
                assert_never(solver)
        remaining = None if time_limit is None else time_limit - (time.perf_counter() - started)
        if remaining is not None and remaining <= 0:
            message = "the time limit was reached before HiGHS could start"
            return SolverResult.not_found(seconds=time.perf_counter() - started, message=message, solver=Solver.HIGHS)

        result = maximize_with_highs(form, time_limit=remaining, node_limit=node_limit, relative_gap=relative_gap)
        return dataclasses.replace(result, seconds=time.perf_counter() - started)

    def to_matrix_form(self, objective: RowExpression) -> MatrixForm:
        """The program as matrices, to maximize `objective`, a single row."""
        size = self.variable_count
        coefficients = np.zeros(size)
        _, columns, values = objective.nonzero_coefficients()
        if columns:
            np.add.at(coefficients, np.concatenate(columns).astype(int), np.concatenate(values))
        matrix, row_lower, row_upper = self._constraint_matrix_and_bounds(size)
        return MatrixForm(
            objective_coefficients=coefficients,
            objective_constant=float(objective.constant[0]),
            matrix=matrix,
            row_lower_bounds=row_lower,
            row_upper_bounds=row_upper,
            variable_lower_bounds=np.concatenate(self._lower),
            variable_upper_bounds=np.concatenate(self._upper),
            is_integral=np.concatenate(self._integral),
        )

    def _constraint_matrix_and_bounds(self, size: int) -> tuple[csr_array, FloatArray, FloatArray]:
        """Every row: the matrix, and each row's lower and upper bound."""
        if not self._rows:
            return csr_array((0, size)), np.zeros(0), np.zeros(0)

        matrix = coo_array(
            (
                np.concatenate(self._coefficients),
                (np.concatenate(self._rows).astype(int), np.concatenate(self._columns).astype(int)),
            ),
            shape=(self.row_count, size),
        )
        return matrix.tocsr(), np.concatenate(self._row_lower), np.concatenate(self._row_upper)
