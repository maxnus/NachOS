"""HiGHS's presolve of a program, and its postsolve back. highspy is imported only where it is used, since it is an
optional install."""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, final

import numpy as np

from sc2nachos.extensions.planner._milp._matrix_form import FloatArray, MatrixForm

if TYPE_CHECKING:
    import highspy


class PresolveOutcome(Enum):
    """How HiGHS's presolve of a program ended."""

    REDUCED = "reduced"
    """It left a program to solve, smaller or as it was."""
    SOLVED = "solved"
    """It fixed every variable, leaving nothing to solve."""
    INFEASIBLE = "infeasible"
    """It found that no values satisfy the program, or that the program is unbounded."""
    TIMED_OUT = "timed out"
    """It reached the time limit."""
    FAILED = "failed"
    """It failed otherwise."""

    @classmethod
    def from_highs_status(cls, status: highspy.HighsPresolveStatus) -> PresolveOutcome:
        """The outcome HiGHS's presolve status says. Its enums are compared by value, not with `is`: highspy hands back
        a new object for each."""
        import highspy

        outcomes = {
            highspy.HighsPresolveStatus.kReduced: cls.REDUCED,
            highspy.HighsPresolveStatus.kNotReduced: cls.REDUCED,
            highspy.HighsPresolveStatus.kReducedToEmpty: cls.SOLVED,
            highspy.HighsPresolveStatus.kInfeasible: cls.INFEASIBLE,
            highspy.HighsPresolveStatus.kUnboundedOrInfeasible: cls.INFEASIBLE,
            highspy.HighsPresolveStatus.kTimeout: cls.TIMED_OUT,
        }
        return next((outcome for kind, outcome in outcomes.items() if kind == status), cls.FAILED)


@final
class HighsPresolve:
    """HiGHS's presolve of a program, which `presolve_matrix_form` does: the program it leaves, and the postsolve that
    maps values of that program back to values of the program handed in. `highs` is HiGHS as the presolve left it,
    which the postsolve needs."""

    __slots__ = ("_highs", "_outcome", "_presolved_matrix_form")

    def __init__(
        self, highs: highspy.Highs, *, outcome: PresolveOutcome, presolved_matrix_form: MatrixForm | None
    ) -> None:
        self._highs = highs
        self._outcome = outcome
        self._presolved_matrix_form = presolved_matrix_form

    @classmethod
    def presolve_matrix_form(cls, form: MatrixForm, *, time_limit: float | None) -> HighsPresolve:
        """HiGHS's presolve of `form`, done within `time_limit` seconds, `None` for no limit."""
        import highspy

        highs = highspy.Highs()
        highs.setOptionValue("output_flag", False)
        if time_limit is not None:
            highs.setOptionValue("time_limit", float(time_limit))
        highs.passModel(form.to_highs_lp())
        highs.presolve()
        outcome = PresolveOutcome.from_highs_status(highs.getModelPresolveStatus())
        left_to_solve = outcome in (PresolveOutcome.REDUCED, PresolveOutcome.SOLVED)
        presolved_matrix_form = MatrixForm.from_highs_lp(highs.getPresolvedLp()) if left_to_solve else None
        return cls(highs, outcome=outcome, presolved_matrix_form=presolved_matrix_form)

    @property
    def outcome(self) -> PresolveOutcome:
        """How the presolve ended."""
        return self._outcome

    @property
    def presolved_matrix_form(self) -> MatrixForm | None:
        """The program the presolve left, of no variables where it fixed them all, its objective that of the program
        handed in less that program's constant; `None` where the presolve left no program, as `outcome` says why."""
        return self._presolved_matrix_form

    def postsolved(self, values: FloatArray) -> FloatArray | None:
        """The values of the program handed in that `values` of `presolved_matrix_form` map back to, `None` where the
        postsolve cannot map them."""
        import highspy

        if self._presolved_matrix_form is None:
            raise ValueError(f"the presolve left no program to postsolve: it ended {self._outcome.value}")
        solution = highspy.HighsSolution()
        solution.col_value = values
        solution.row_value = self._presolved_matrix_form.matrix @ values
        solution.value_valid = True
        if self._highs.postsolve(solution) == highspy.HighsStatus.kError:
            return None

        postsolved = self._highs.getSolution()
        if not postsolved.value_valid:
            return None

        return np.asarray(postsolved.col_value, dtype=float)
