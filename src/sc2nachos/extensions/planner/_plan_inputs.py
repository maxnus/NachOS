"""What one plan is planned from."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._economy_model import EconomyModel
    from sc2nachos.extensions.planner._kept_decisions import KeptDecisions
    from sc2nachos.extensions.planner._planner_state import PlannerState
    from sc2nachos.extensions.planner._reward import Reward
    from sc2nachos.extensions.planner._terran_model import ProductionItem, TerranModel
    from sc2nachos.ids import UnitTypeId, UpgradeId


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlannedExpansion:
    """An expansion the bot means to take next, as what a townhall a plan starts there brings once done: its mineral
    fields and its geysers.

    Raises `ValueError` for a negative count.
    """

    mineral_fields: int
    """The mineral fields it brings."""
    geysers: int
    """The geysers it brings, each free for a refinery."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for an invalid field."""
        if self.mineral_fields < 0 or self.geysers < 0:
            raise ValueError(
                "a planned expansion's fields and geysers must not be negative, "
                f"not {self.mineral_fields} and {self.geysers}"
            )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanInputs:
    """What one plan is planned from, and how: all that `PlanProgram` builds its program from.

    Raises `ValueError` unless `fluid_after_seconds` holds one time for each item.
    """

    items: Sequence[ProductionItem]
    """The items the plan may start."""
    model: TerranModel
    """Terran's items, by which the unit types of `state` and of `start_limits` are read."""
    edge_seconds: Sequence[float]
    """The edges of the plan's intervals, in seconds from `state`'s time: the first at 0, the last at the horizon."""
    state: PlannerState
    """The state of the game the plan starts from."""
    reward: Reward
    """What the plan is worth."""
    economy: EconomyModel
    """What workers and MULEs bring in, and how long a worker walks to build."""
    start_limits: Mapping[UnitTypeId | UpgradeId, int]
    """The most of an item that start over the plan. A unit type's limit is that of the type it counts as, the lowest
    of those of one type, and a limit on no item of the plan does nothing."""
    earliest_start_seconds: Mapping[UnitTypeId | UpgradeId, float]
    """The seconds from the plan's start before which the plan starts none of an item, by the type a unit type counts
    as. Nothing for an item it does not hold, and a time not after the plan's start does nothing."""
    latest_start_seconds: Mapping[UnitTypeId | UpgradeId, float]
    """The seconds from the plan's start after which the plan starts none of an item, by the type a unit type counts
    as. Nothing for an item it does not hold, and a time before the plan's start leaves the item no start."""
    cancellable_types: frozenset[UnitTypeId]
    """The unit types of which the plan may cancel a structure going up, each as the type it counts as."""
    cancel_penalties: Mapping[UnitTypeId, float]
    """What cancelling a structure of each unit type takes off what the solver makes the most of, in the reward's
    unit, by the type it counts as. Nothing for a type it does not hold."""
    cancel_restart_delay_seconds: float
    """For how many seconds from its start a plan that cancels a structure starts none of the structure's type."""
    planned_expansions: Sequence[PlannedExpansion]
    """The expansions the plan's command centers take, in order. The plan starts at most that many, each bringing the
    geysers of the next of them once done, and its fields `economy`'s `new_base_walk_time` later."""
    add_on_hosts_apart_seconds: float
    """The seconds from the plan's start before which an interval must start for the plan to tell a host with an
    add-on from one with none in it: none with 0, and every interval with infinity."""
    fluid_after_seconds: Sequence[float]
    """The seconds from the plan's start after which each item's starts are fluid, whole until then: one for each of
    `items`, in their order."""
    max_ignored_overrun_fraction: float
    """The fraction of an interval that a whole start, or a build under way, may run into it by and leave it
    free."""
    unlock_fraction: float
    """How much of a structure granting a tech, and of an upgrade, must be done before what needs it starts. With 0,
    what needs it starts in the fraction that the fractions done of them allow."""
    spendable_income_fraction: float
    """The fraction of an interval's income that pays for what starts in it, beside the stock at its start."""
    kept_decisions: KeptDecisions | None = None
    """What the plan holds of the stage solved before it, in the first intervals of `edge_seconds`, or `None` for a
    first stage and a plan solved in one."""

    @property
    def mineral_fields_coming(self) -> int:
        """The mineral fields that the townhalls going up and all the `planned_expansions` bring."""
        going_up = sum(build.mineral_fields_added for build in self.state.worker_builds)
        return going_up + sum(expansion.mineral_fields for expansion in self.planned_expansions)

    @property
    def geysers_coming(self) -> int:
        """The geysers that the townhalls going up and all the `planned_expansions` bring."""
        going_up = sum(build.geysers_added for build in self.state.worker_builds)
        return going_up + sum(expansion.geysers for expansion in self.planned_expansions)

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for an invalid field."""
        if len(self.fluid_after_seconds) != len(self.items):
            raise ValueError(
                f"fluid_after_seconds holds {len(self.fluid_after_seconds)} times for {len(self.items)} items"
            )
