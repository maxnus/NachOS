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

from sc2nachos.extensions.planner._milp._matrix_form import (
    BoolArray,
    FloatArray,
    IntArray,
    MatrixForm,
    SolverResult,
)
from sc2nachos.extensions.planner._milp._solver import ProgramSize, Solver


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

    `add_coefficients` and `add_expression` change the expression they are called on; `selected_rows` and
    `weighted_sum` make a new one.
    """

    __slots__ = ("constant", "row_count", "_coefficients")

    def __init__(self, row_count: int) -> None:
        self.row_count = row_count
        self.constant: FloatArray = np.zeros(row_count)
        self._coefficients: dict[VariableBlock, FloatArray] = {}

    @property
    def coefficients(self) -> Mapping[VariableBlock, FloatArray]:
        """The matrix of coefficients on each block of variables it involves, a row to each of its rows."""
        return MappingProxyType(self._coefficients)

    def add_coefficients(self, block: VariableBlock, coefficients: FloatArray | float) -> None:
        """Add to this expression `coefficients` times the variables of `block`: a matrix of a row to each of this
        expression's rows and a column to each of the block's variables, or one number for every one of them."""
        matrix = np.broadcast_to(np.asarray(coefficients, dtype=float), (self.row_count, block.size))
        if block in self._coefficients:
            self._coefficients[block] = self._coefficients[block] + matrix
        else:
            self._coefficients[block] = matrix.copy()

    def add_expression(self, other: RowExpression, factor: FloatArray | float = 1.0) -> None:
        """Add to this expression another one of as many rows, `other`, row by row: its coefficients and its constant,
        each row times `factor`, one number or one a row."""
        scale = np.broadcast_to(np.asarray(factor, dtype=float), (self.row_count,))
        for block, matrix in other.coefficients.items():
            self.add_coefficients(block, matrix * scale[:, None])
        self.constant = self.constant + other.constant * scale

    def selected_rows(self, row_mask: BoolArray) -> RowExpression:
        """A new expression of the rows of this one that `row_mask` marks."""
        chosen = RowExpression(int(row_mask.sum()))
        for block, matrix in self._coefficients.items():
            chosen.add_coefficients(block, matrix[row_mask])
        chosen.constant = self.constant[row_mask]
        return chosen

    def weighted_sum(self, weights: FloatArray) -> RowExpression:
        """A new expression of this expression's rows, each times its weight, summed: one row for `weights` of a weight
        a row, and for a matrix of them, a row to each of its rows."""
        weight_rows = np.atleast_2d(weights)
        sums = RowExpression(weight_rows.shape[0])
        for block, matrix in self._coefficients.items():
            sums.add_coefficients(block, weight_rows @ matrix)
        sums.constant = weight_rows @ self.constant
        return sums

    def values_at(self, variable_values: FloatArray) -> FloatArray:
        """Each row's value with the program's variables at `variable_values`."""
        result = self.constant.copy()
        for block, matrix in self._coefficients.items():
            result += matrix @ variable_values[block.to_slice()]
        return result

    def nonzero_coefficients(self, row_offset: int = 0) -> tuple[list[IntArray], list[IntArray], list[FloatArray]]:
        """Each coefficient but 0 as scipy's sparse matrices take them, in coordinate format: its row index, its
        variable index and its value. `row_offset` is added to each row index: the row of a program this expression's
        first row becomes."""
        row_indices: list[IntArray] = []
        column_indices: list[IntArray] = []
        coefficients: list[FloatArray] = []
        for block, matrix in self._coefficients.items():
            rows_in_block, columns_in_block = np.nonzero(matrix)
            row_indices.append(rows_in_block + row_offset)
            column_indices.append(columns_in_block + block.start)
            coefficients.append(matrix[rows_in_block, columns_in_block])
        return row_indices, column_indices, coefficients


@final
class LinearProgram:
    """A mixed-integer linear program: blocks of variables, each bounded and integral or not, and runs of rows, each
    a linear expression held between bounds."""

    __slots__ = (
        "_coefficients",
        "_column_indices",
        "_is_integral",
        "_row_indices",
        "_row_lower_bounds",
        "_row_upper_bounds",
        "_variable_blocks",
        "_variable_lower_bounds",
        "_variable_upper_bounds",
    )

    def __init__(self) -> None:
        self._variable_blocks: list[VariableBlock] = []
        self._variable_lower_bounds: list[FloatArray] = []
        self._variable_upper_bounds: list[FloatArray] = []
        self._is_integral: list[BoolArray] = []
        self._row_indices: list[IntArray] = []
        self._column_indices: list[IntArray] = []
        self._coefficients: list[FloatArray] = []
        self._row_lower_bounds: list[FloatArray] = []
        self._row_upper_bounds: list[FloatArray] = []

    @property
    def variable_count(self) -> int:
        """How many variables it holds."""
        return sum(len(lower_bounds) for lower_bounds in self._variable_lower_bounds)

    @property
    def row_count(self) -> int:
        """How many rows it holds."""
        return sum(len(lower_bounds) for lower_bounds in self._row_lower_bounds)

    @property
    def integral_count(self) -> int:
        """How many of its variables are integral."""
        return int(sum(is_integral.sum() for is_integral in self._is_integral))

    @property
    def size(self) -> ProgramSize:
        """How large it is."""
        return ProgramSize(
            variable_count=self.variable_count,
            integral_variable_count=self.integral_count,
            constraint_count=self.row_count,
        )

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
        self._variable_blocks.append(block)
        self._variable_lower_bounds.append(np.broadcast_to(np.asarray(lower, dtype=float), (size,)).copy())
        self._variable_upper_bounds.append(np.broadcast_to(np.asarray(upper, dtype=float), (size,)).copy())
        self._is_integral.append(np.broadcast_to(np.asarray(integral, dtype=bool), (size,)).copy())
        return block

    def hold_first_variables(self, block: VariableBlock, values: FloatArray) -> None:
        """Hold the first variables of `block` at `values`, one value a variable, for as many as there are values."""
        index = self._variable_blocks.index(block)
        self._variable_lower_bounds[index][: len(values)] = values
        self._variable_upper_bounds[index][: len(values)] = values

    def add_constraints(
        self, expression: RowExpression, *, lower: FloatArray | float = -math.inf, upper: FloatArray | float = math.inf
    ) -> None:
        """Add a row for each row of `expression`, held between `lower` and `upper`, one value or one a row."""
        row_indices, column_indices, coefficients = expression.nonzero_coefficients(row_offset=self.row_count)
        self._row_indices += row_indices
        self._column_indices += column_indices
        self._coefficients += coefficients
        self._row_lower_bounds.append(
            np.broadcast_to(np.asarray(lower, dtype=float), (expression.row_count,)) - expression.constant
        )
        self._row_upper_bounds.append(
            np.broadcast_to(np.asarray(upper, dtype=float), (expression.row_count,)) - expression.constant
        )

    def maximize(
        self,
        objective: RowExpression,
        *,
        solver: Solver = Solver.HIGHS,
        time_limit: float | None,
        node_limit: int | None,
        relative_gap: float,
        display: bool = False,
        gurobi_threads: int = 1,
        gurobi_presolve_with_highs: bool = True,
    ) -> SolverResult:
        """Solve for the greatest `objective`, a single row, with `solver`, HiGHS by default, within `time_limit`
        seconds of wall-clock time and `node_limit` nodes of branching, each unlimited if `None`. The solver stops once
        it has proven its values within `relative_gap` of the best, relative to the objective, and prints its log of
        the solve with `display`. Gurobi solves on `gurobi_threads` threads, and with `gurobi_presolve_with_highs`
        what HiGHS's presolve leaves of the program. A program Gurobi refuses, as one larger than its license allows,
        HiGHS solves within what is left of `time_limit`."""
        form = self.to_matrix_form(objective)
        started = time.perf_counter()
        match solver:
            case Solver.GUROBI:
                result = form.maximize_with_gurobi(
                    time_limit=time_limit,
                    node_limit=node_limit,
                    relative_gap=relative_gap,
                    presolve_with_highs=gurobi_presolve_with_highs,
                    threads=gurobi_threads,
                    display=display,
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

        result = form.maximize_with_highs(
            time_limit=remaining, node_limit=node_limit, relative_gap=relative_gap, display=display
        )
        return dataclasses.replace(result, seconds=time.perf_counter() - started)

    def maximize_with_rounded_integers(self, objective: RowExpression, values: FloatArray) -> SolverResult:
        """The best values HiGHS finds with every integral variable held at the whole number nearest to its value in
        `values`.

        A solver takes a value for whole that is a rounding error off, and the others fit that value: rounded alone,
        it may break a constraint by more than a solver allows."""
        form = self.to_matrix_form(objective)
        whole_values = np.rint(values)
        with_rounded_integers = dataclasses.replace(
            form,
            variable_lower_bounds=np.where(form.is_integral, whole_values, form.variable_lower_bounds),
            variable_upper_bounds=np.where(form.is_integral, whole_values, form.variable_upper_bounds),
            is_integral=np.zeros_like(form.is_integral),
        )
        return with_rounded_integers.maximize_with_highs(time_limit=None, node_limit=None, relative_gap=0.0)

    def to_matrix_form(self, objective: RowExpression) -> MatrixForm:
        """The program as matrices, to maximize `objective`, a single row."""
        size = self.variable_count
        coefficients = np.zeros(size)
        _, column_indices, values = objective.nonzero_coefficients()
        if column_indices:
            np.add.at(coefficients, np.concatenate(column_indices), np.concatenate(values))
        matrix, row_lower, row_upper = self._constraint_matrix_and_bounds(size)
        return MatrixForm(
            objective_coefficients=coefficients,
            objective_constant=float(objective.constant[0]),
            matrix=matrix,
            row_lower_bounds=row_lower,
            row_upper_bounds=row_upper,
            variable_lower_bounds=np.concatenate(self._variable_lower_bounds),
            variable_upper_bounds=np.concatenate(self._variable_upper_bounds),
            is_integral=np.concatenate(self._is_integral),
        )

    def _constraint_matrix_and_bounds(self, size: int) -> tuple[csr_array, FloatArray, FloatArray]:
        """Every row: the matrix, and each row's lower and upper bound."""
        if not self._row_indices:
            return csr_array((0, size)), np.zeros(0), np.zeros(0)

        matrix = coo_array(
            (
                np.concatenate(self._coefficients),
                (np.concatenate(self._row_indices), np.concatenate(self._column_indices)),
            ),
            shape=(self.row_count, size),
        )
        return matrix.tocsr(), np.concatenate(self._row_lower_bounds), np.concatenate(self._row_upper_bounds)
