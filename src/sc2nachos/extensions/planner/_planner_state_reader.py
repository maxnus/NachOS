"""Reads the game an api plays into what a plan starts from."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, final

from sc2nachos.extensions.planner._plan_inputs import PlannedExpansion
from sc2nachos.extensions.planner._planner_state import PlannerState, ProducerActivity, UnitCompletion, WorkerBuild
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.units import UnitType

if TYPE_CHECKING:
    from sc2nachos import Api, Expansion
    from sc2nachos.extensions.planner._terran_model import TerranModel
    from sc2nachos.state import InProduction
    from sc2nachos.units import OwnUnit


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class OwnUnitCounts:
    """This player's finished units, counted as a plan's state holds them."""

    units: dict[UnitTypeId, int]
    """How many count as each type."""
    gas_buildings_with_vespene: int
    """How many of them are gas buildings with vespene left."""
    vespene_collectors: int
    """How many workers the game counts as assigned to those gas buildings."""


@final
class PlannerStateReader:
    """Reads the game `api` plays into what a plan starts from, its unit types as `model` counts them."""

    __slots__ = ("_api", "_model")

    def __init__(self, api: Api[object], model: TerranModel) -> None:
        self._api = api
        self._model = model

    def read_state(self) -> PlannerState:
        """The state of the game now."""
        counts = self._count_own_units()
        field_contents, free_geysers = self._field_contents_and_free_geysers_of_own_bases()
        unit_completions, producer_activities, worker_builds = self._production_under_way()
        refineries_not_begun = sum(
            build.unit_type is UnitTypeId.REFINERY and in_production.unit is None
            for build, in_production in worker_builds
        )
        upgrade_completions, research_activities = self._researches_under_way()
        return PlannerState(
            time=self._api.time,
            resources=self._api.resources,
            collected_resources=self._api.score.collected,
            supply_used=self._api.supply.used,
            supply_cap=self._api.supply.cap,
            units=counts.units,
            upgrades=self._api.upgrades,
            unit_completions=tuple(unit_completions),
            upgrade_completions=upgrade_completions,
            producer_activities=tuple(producer_activities + research_activities),
            worker_builds=tuple(build for build, _ in worker_builds),
            mineral_fields=len(field_contents),
            mineral_field_contents=field_contents,
            gas_buildings_with_vespene=counts.gas_buildings_with_vespene,
            vespene_collectors=counts.vespene_collectors,
            idle_workers=self._count_idle_workers(counts, builder_count=len(worker_builds)),
            free_geysers=max(free_geysers - refineries_not_begun, 0),
            orbital_command_energies=self._energies_of_orbital_commands(),
            mule_times_left=self._times_left_of_mules(),
        )

    def planned_expansions_of(self, expansions: Sequence[Expansion]) -> list[PlannedExpansion]:
        """What a townhall at each of `expansions` would bring, in their order: the mineral fields the expansion has
        left and its geysers with no gas building on them. An expansion with a townhall on it already, this player's or
        another's, finished or going up, is left out, since none can be built there."""
        return [self._planned_expansion_of(expansion) for expansion in expansions if expansion.townhall is None]

    def _count_own_units(self) -> OwnUnitCounts:
        """This player's finished units, counted. Those known alive count, an SCV inside a refinery and a marine in a
        bunker among them, which the last observation leaves out (in game)."""
        counts: dict[UnitTypeId, int] = {}
        gas_buildings_with_vespene = 0
        vespene_collectors = 0
        for unit in self._api.known_units.own:
            if not unit.is_complete:
                continue
            counted = self._model.unit_type_counted_as(unit.type_id)
            counts[counted] = counts.get(counted, 0) + 1
            if UnitType.GasBuilding.includes(unit) and unit.vespene_contents > 0:
                gas_buildings_with_vespene += 1
                vespene_collectors += unit.assigned_harvesters
        return OwnUnitCounts(
            units=counts, gas_buildings_with_vespene=gas_buildings_with_vespene, vespene_collectors=vespene_collectors
        )

    def _count_idle_workers(self, counts: OwnUnitCounts, *, builder_count: int) -> int:
        """How many of this player's SCVs are idle, neither mining, collecting nor building, as far as the game tells:
        every SCV of `counts` but its collectors and the `builder_count` that build, at the game's first step, and none
        after it. A game starts with its workers already ordered to gather and counted as harvesters, twelve of twelve,
        and with none counted idle (in game), though none has reached a field, and later their orders do not tell
        either."""
        if self._api.time > GameTime.ZERO:
            return 0
        return max(counts.units.get(UnitTypeId.SCV, 0) - counts.vespene_collectors - builder_count, 0)

    def _energies_of_orbital_commands(self) -> tuple[float, ...]:
        """The energy of each of this player's finished units counted as an orbital command, the most first."""
        energies = (
            unit.energy
            for unit in self._api.known_units.own
            if unit.is_complete and self._model.unit_type_counted_as(unit.type_id) is UnitTypeId.ORBITAL_COMMAND
        )
        return tuple(sorted(energies, reverse=True))

    def _times_left_of_mules(self) -> tuple[GameTime, ...]:
        """How long each of this player's MULEs has left to live, the longest first. The game reports it of this
        player's own (in game)."""
        times_left = (
            unit.buff_duration_remaining for unit in self._api.known_units.own if unit.type_id is UnitTypeId.MULE
        )
        return tuple(sorted((time_left for time_left in times_left if time_left is not None), reverse=True))

    def _field_contents_and_free_geysers_of_own_bases(self) -> tuple[tuple[float, ...], int]:
        """The minerals left in each mineral field, the most first, and the geysers free, at bases with a finished
        townhall of this player's."""
        field_contents: list[float] = []
        free_geysers = 0
        for expansion in self._api.expansions:
            townhall = expansion.townhall
            if townhall is not None and townhall.is_own and townhall.is_complete:
                field_contents += [float(field.mineral_contents) for field in expansion.mineral_fields.alive]
                free_geysers += len(expansion.free_geysers)
        return tuple(sorted(field_contents, reverse=True)), free_geysers

    def _planned_expansion_of(self, expansion: Expansion) -> PlannedExpansion:
        """What a townhall at `expansion` brings: the mineral fields it has left, and its geysers with no gas building
        on them."""
        return PlannedExpansion(mineral_fields=len(expansion.mineral_fields.alive), geysers=len(expansion.free_geysers))

    def _production_under_way(
        self,
    ) -> tuple[list[UnitCompletion], list[ProducerActivity], list[tuple[WorkerBuild, InProduction]]]:
        """Each unit in production but a structure an SCV builds, with the time until it is done; what keeps each
        producer busy; and each structure an SCV builds, with what it was read from. A structure not begun, or going up
        with no SCV building it, waits for an SCV's walk there."""
        completions: list[UnitCompletion] = []
        worker_builds: list[tuple[WorkerBuild, InProduction]] = []
        by_producer: dict[int, list[InProduction]] = {}
        producers: dict[int, OwnUnit[Any]] = {}
        for in_production in self._api.in_production(self._model.types_counted_as_items):
            unit_type = self._model.unit_type_counted_as(in_production.product)
            producer = in_production.producer
            if self._model.unit_items[unit_type].is_built_by_worker:
                walks_there = in_production.unit is None or producer is None
                brought = self._expansion_brought_by(in_production)
                build = WorkerBuild(
                    unit_type=unit_type,
                    time_left=in_production.time_left,
                    builder_walks_there=walks_there,
                    mineral_fields_added=brought.mineral_fields,
                    geysers_added=brought.geysers,
                    unit_id=None if in_production.unit is None else in_production.unit.id,
                )
                worker_builds.append((build, in_production))
            elif producer is None:
                completions.append(UnitCompletion(unit_type=unit_type, time_left=in_production.time_left))
            else:
                by_producer.setdefault(producer.id, []).append(in_production)
                producers[producer.id] = producer
        producer_activities: list[ProducerActivity] = []
        for producer_id, queue in by_producer.items():
            producer = producers[producer_id]
            free_after_by_slot = [GameTime.ZERO] * max(producer.production_capacity, 1)
            for in_production in sorted(queue, key=lambda queued: queued.fraction == 0):
                unit_type = self._model.unit_type_counted_as(in_production.product)
                slot = free_after_by_slot.index(min(free_after_by_slot))
                start = free_after_by_slot[slot]
                end = start + in_production.time_left
                free_after_by_slot[slot] = end
                completions.append(UnitCompletion(unit_type=unit_type, time_left=end))
                producer_activities.append(
                    ProducerActivity(
                        producer_type=self._model.unit_type_counted_as(producer.type_id),
                        time_until_start=start,
                        time_left=end,
                        needs_tech_lab=self._model.unit_items[unit_type].needs_tech_lab,
                        producer_has_add_on=producer.add_on is not None,
                    )
                )
        return completions, producer_activities, worker_builds

    def _expansion_brought_by(self, in_production: InProduction) -> PlannedExpansion:
        """What a townhall `in_production` brings once done: the mineral fields left and the geysers with no gas
        building at the expansion it stands at, or is to stand at, the one whose center the townhall covers. None of
        either for a townhall anywhere else, and for anything but a townhall."""
        nothing = PlannedExpansion(mineral_fields=0, geysers=0)
        footprint = self._api.data.units[in_production.product].footprint
        built_at = in_production.position
        if in_production.product not in UnitType.Townhall.type_ids or footprint is None or built_at is None:
            return nothing

        covered = footprint.bounding_box(at=built_at)
        for expansion in self._api.expansions:
            if expansion.center in covered:
                return self._planned_expansion_of(expansion)

        return nothing

    def _researches_under_way(self) -> tuple[dict[UpgradeId, GameTime], list[ProducerActivity]]:
        """Each research's time until it is done, one structure researching one at a time, and what keeps each
        researcher busy."""
        completions: dict[UpgradeId, GameTime] = {}
        producer_activities: list[ProducerActivity] = []
        free_after: dict[int, GameTime] = {}
        researches = sorted(self._api.researches.items(), key=lambda research: research[1].fraction == 0)
        for upgrade, research in researches:
            start = free_after.get(research.unit.id, GameTime.ZERO)
            end = start + research.time_left
            free_after[research.unit.id] = end
            completions[upgrade] = end
            producer_activities.append(
                ProducerActivity(
                    producer_type=self._model.unit_type_counted_as(research.unit.type_id),
                    time_until_start=start,
                    time_left=end,
                    needs_tech_lab=False,
                    producer_has_add_on=False,
                )
            )
        return completions, producer_activities
