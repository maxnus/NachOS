"""How long the structures of a plan stand idle."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from sc2nachos.gametime import GameTime

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._build_plan import BuildPlan
    from sc2nachos.extensions.planner._terran_model import TerranModel
    from sc2nachos.ids import UnitTypeId


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ProducerIdleTime:
    """How long the structures of `producer_types` stand idle in a plan, of how long they stand, as
    `StatePlanner.measure_idle_time` measures it.

    A structure stands from when the plan expects it done, and is idle while it makes nothing: no unit, no add-on, no
    upgrade. A reactor gives its structure a second place to train at, which stands and is idle like a structure of its
    own. So a barracks with a reactor that trains one marine at a time is idle half its time.
    """

    producer_types: frozenset[UnitTypeId]
    """The structure types measured together, which make the same things: a barracks by itself, and the command
    center, the orbital command and the planetary fortress together, since an SCV comes from any of them."""
    idle: GameTime
    """For how long they stand and make nothing, added up over every structure and every reactor's second place."""
    standing: GameTime
    """For how long they stand, added up alike: two barracks standing for a minute each are two minutes."""

    @property
    def idle_fraction(self) -> float:
        """`idle` as a fraction of `standing`, or 0 for structures that never stand."""
        if self.standing <= GameTime.ZERO:
            return 0.0

        return self.idle.seconds / self.standing.seconds


@final
class IdleTimeMeasurer:
    """Measures how long the structures of a plan stand idle, by what the model says makes what."""

    __slots__ = ("_model", "_plan")

    def __init__(self, plan: BuildPlan, model: TerranModel) -> None:
        self._plan = plan
        self._model = model

    def measure_idle_times(self, *, until: GameTime) -> tuple[ProducerIdleTime, ...]:
        """How long each set of structure types that make the same things stands idle in the plan before `until`, of
        those that stand in that time."""
        idle_times = (
            self._measure_idle_time_of(producer_types, until=until) for producer_types in self._model.producer_type_sets
        )
        return tuple(idle_time for idle_time in idle_times if idle_time.standing > GameTime.ZERO)

    def _measure_idle_time_of(self, producer_types: frozenset[UnitTypeId], *, until: GameTime) -> ProducerIdleTime:
        """How long the structures of `producer_types` stand idle in the plan before `until`."""
        places = 0.0
        busy_places = 0.0
        idle_seconds = 0.0
        standing_seconds = 0.0
        last_seconds = self._plan.time.seconds
        changes = sorted(self._changes_of_places(producer_types))
        for change_seconds, places_change, busy_places_change in [*changes, (until.seconds, 0.0, 0.0)]:
            seconds = min(max(change_seconds, last_seconds), until.seconds)
            idle_seconds += max(places - busy_places, 0.0) * (seconds - last_seconds)
            standing_seconds += places * (seconds - last_seconds)
            places += places_change
            busy_places += busy_places_change
            last_seconds = seconds
        return ProducerIdleTime(
            producer_types=producer_types,
            idle=GameTime(seconds=idle_seconds),
            standing=GameTime(seconds=standing_seconds),
        )

    def _changes_of_places(self, producer_types: frozenset[UnitTypeId]) -> list[tuple[float, float, float]]:
        """Each change the plan makes to the places of `producer_types`: the seconds it happens at, by how much the
        places that stand change, and by how much those making something do."""
        model = self._model
        reactors = (model.reactor_of(producer_type) for producer_type in producer_types)
        types_adding_a_place = producer_types | {reactor for reactor in reactors if reactor is not None}
        standing_at_start = self._plan.intervals[0].start.units
        start_seconds = self._plan.time.seconds
        changes = [
            (start_seconds, standing_at_start.get(unit_type, 0.0), 0.0) for unit_type in sorted(types_adding_a_place)
        ]
        for plan_item in self._plan.items:
            item = model.item_making(plan_item.product)
            if plan_item.product in types_adding_a_place:
                changes.append((plan_item.end.seconds, 1.0, 0.0))
            if item.morphed_from in types_adding_a_place:
                # A structure that morphs is gone as its morph starts, and stands again, as its new type, once done.
                changes.append((plan_item.start.seconds, -1.0, 0.0))
            elif not item.is_built_by_worker and item.producers <= producer_types:
                changes.append((plan_item.start.seconds, 0.0, 1.0))
                changes.append((plan_item.end.seconds, 0.0, -1.0))
        return changes
