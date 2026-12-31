"""What the stages of a plan before the one being solved have decided."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._milp import FloatArray


@final
@dataclass(frozen=True, slots=True, eq=False, kw_only=True)
class KeptDecisions:
    """What a stage keeps of the solution of the stage before it: what the plan starts in its first intervals, which
    both stages have alike, and what it cancels. Each sequence is in the order `PlanVariables` holds the variables
    in."""

    starts_so_far: Sequence[FloatArray]
    """For each item, its starts so far by the end of each kept interval, in whole numbers, but those
    `starts_without_add_on` holds."""
    starts_without_add_on: Mapping[int, FloatArray]
    """For each item a host makes with an add-on or without, by its index among the items: its starts at a host with
    none in each kept interval, in whole numbers."""
    cancellations: Sequence[FloatArray]
    """For each unit under way that the plan may cancel, 1 if it cancels it and 0 if not."""
    workers: Sequence[FloatArray] | None
    """For each tier of the workers at mineral fields and then at refineries, how many work in it in each kept
    interval. `None` where the stage may divide the workers anew."""
