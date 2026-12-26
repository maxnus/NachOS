"""How long a worker is away from its work to build a structure."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._economy_model import EconomyModel
    from sc2nachos.extensions.planner._planner_state import WorkerBuild
    from sc2nachos.extensions.planner._terran_model import TerranModel
    from sc2nachos.ids import UnitTypeId


@final
class BuilderWalks:
    """How long a worker walks to build each structure of `model` that a worker builds, by `economy`, and how long it
    is away after the build.

    Raises `ValueError` for a negative walk from `economy`'s `builder_walk_time`.
    """

    __slots__ = ("_initial_harvest_delay_seconds", "_seconds_there")

    def __init__(self, model: TerranModel, economy: EconomyModel) -> None:
        self._seconds_there = {
            unit_type: economy.builder_walk_time_of(unit_type).seconds
            for unit_type, item in model.unit_items.items()
            if item.is_built_by_worker
        }
        self._initial_harvest_delay_seconds = economy.initial_harvest_delay.seconds

    def seconds_there(self, unit_type: UnitTypeId | None) -> float:
        """The seconds a worker walks to build a `unit_type`: none to what no worker builds, or to an upgrade's
        `None`."""
        return 0.0 if unit_type is None else self._seconds_there.get(unit_type, 0.0)

    def seconds_away_after(self, unit_type: UnitTypeId | None) -> float:
        """The seconds a worker that built a `unit_type` is away after it: its walk back, as long as the walk there,
        less the economy's `initial_harvest_delay`, which it pays as it starts to mine or to collect, as every worker
        does; none if the walk is shorter than the delay."""
        return max(self.seconds_there(unit_type) - self._initial_harvest_delay_seconds, 0.0)

    def seconds_until_built(self, build: WorkerBuild) -> float:
        """The seconds until `build` is done, after the worker's walk there if it has yet to walk."""
        walk = self.seconds_there(build.unit_type) if build.builder_walks_there else 0.0
        return build.time_left.seconds + walk
