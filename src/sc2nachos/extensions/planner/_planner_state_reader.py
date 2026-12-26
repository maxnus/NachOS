"""Reads the game an api plays into what a plan starts from."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, final

from sc2nachos.extensions.planner._plan_inputs import PlannedExpansion
from sc2nachos.extensions.planner._planner_state import PlannerState, ProducerActivity, UnitCompletion, WorkerBuild
from sc2nachos.gametime import GameTime
from sc2nachos.geometry import Point
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.units import UnitType

if TYPE_CHECKING:
    from sc2nachos import Api, Expansion
    from sc2nachos.extensions.planner._terran_model import TerranModel
    from sc2nachos.ids import AbilityId
    from sc2nachos.state import InProduction
    from sc2nachos.units import OwnUnit


@final
class PlannerStateReader:
    """Reads the game `api` plays into what a plan starts from, its unit types as `model` counts them."""

    __slots__ = ("_api", "_model")

    def __init__(self, api: Api[object], model: TerranModel) -> None:
        self._api = api
        self._model = model

    def read_state(self) -> PlannerState:
        """The state of the game now."""
        counts, gas_buildings_with_vespene, vespene_collectors = self._counts_of_own_units()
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
            units=counts,
            upgrades=self._api.upgrades,
            unit_completions=tuple(unit_completions),
            upgrade_completions=upgrade_completions,
            producer_activities=tuple(producer_activities + research_activities),
            worker_builds=tuple(build for build, _ in worker_builds),
            mineral_fields=len(field_contents),
            mineral_field_contents=field_contents,
            gas_buildings_with_vespene=gas_buildings_with_vespene,
            vespene_collectors=vespene_collectors,
            free_geysers=max(free_geysers - refineries_not_begun, 0),
            orbital_command_energies=self._energies_of_orbital_commands(),
            mule_times_left=self._times_left_of_mules(),
        )

    def planned_expansions_of(self, expansions: Sequence[Expansion]) -> list[PlannedExpansion]:
        """What a townhall at each of `expansions` would bring, in their order: the mineral fields the expansion has
        left and its geysers with no gas building on them. An expansion with a townhall on it already, this player's or
        another's, finished or going up, is left out, since none can be built there."""
        planned_expansions: list[PlannedExpansion] = []
        for expansion in expansions:
            if expansion.townhall is None:
                mineral_fields, free_geysers = self._fields_and_free_geysers_of(expansion)
                planned_expansions.append(PlannedExpansion(mineral_fields=mineral_fields, geysers=free_geysers))
        return planned_expansions

    def _counts_of_own_units(self) -> tuple[dict[UnitTypeId, int], int, int]:
        """The number of this player's finished units counted as each type, of its finished refineries with vespene
        left, and of the workers assigned to those. Those known alive count, an SCV inside a refinery and a marine in a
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
        return counts, gas_buildings_with_vespene, vespene_collectors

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
        townhall of this player's. A field that reads no minerals is one the game says nothing of, a field with none
        being dead (in game), so it is given as never running out."""
        field_contents: list[float] = []
        free_geysers = 0
        for expansion in self._api.expansions:
            townhall = expansion.townhall
            if townhall is not None and townhall.is_own and townhall.is_complete:
                _, free_geysers_of_it = self._fields_and_free_geysers_of(expansion)
                field_contents += [
                    float(field.mineral_contents) or math.inf for field in expansion.mineral_fields.alive
                ]
                free_geysers += free_geysers_of_it
        return tuple(sorted(field_contents, reverse=True)), free_geysers

    def _fields_and_free_geysers_of(self, expansion: Expansion) -> tuple[int, int]:
        """The mineral fields `expansion` has left, and its geysers with no gas building on them."""
        gas_building_positions = {building.position for building in self._api.units.gas_buildings}
        free_geysers = sum(geyser.position not in gas_building_positions for geyser in expansion.geysers)
        return len(expansion.mineral_fields.alive), free_geysers

    def _production_under_way(
        self,
    ) -> tuple[list[UnitCompletion], list[ProducerActivity], list[tuple[WorkerBuild, InProduction]]]:
        """Each unit in production but a structure an SCV builds, with the time until it is done; what keeps each
        producer busy; and each structure an SCV builds, with what it was read from. A structure not begun, or going up
        with no SCV building it, waits for an SCV's walk there."""
        completions: list[UnitCompletion] = []
        worker_builds: list[tuple[WorkerBuild, InProduction]] = []
        builds_not_begun: dict[int, int] = {}
        by_producer: dict[int, list[InProduction]] = {}
        producers: dict[int, OwnUnit[Any]] = {}
        for in_production in self._api.in_production(self._model.types_counted_as_items):
            unit_type = self._model.unit_type_counted_as(in_production.product)
            producer = in_production.producer
            if self._model.unit_items[unit_type].is_built_by_worker:
                walks_there = in_production.unit is None or producer is None
                mineral_fields, geysers = self._fields_and_geysers_brought_by(in_production, builds_not_begun)
                build = WorkerBuild(
                    unit_type=unit_type,
                    time_left=in_production.time_left,
                    builder_walks_there=walks_there,
                    mineral_fields_added=mineral_fields,
                    geysers_added=geysers,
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
                    )
                )
        return completions, producer_activities, worker_builds

    def _fields_and_geysers_brought_by(
        self, in_production: InProduction, builds_not_begun: dict[int, int]
    ) -> tuple[int, int]:
        """The mineral fields left and the geysers with no gas building at the expansion a townhall `in_production`
        stands at, or is to stand at: the expansion whose center the townhall covers. None of either for a townhall
        anywhere else, and for anything but a townhall. `builds_not_begun` counts the townhalls not begun read so far
        of each worker, by its id, and is counted up, so that a worker's second one reads its second order."""
        data = self._api.data.units[in_production.product]
        footprint = data.footprint
        if in_production.product not in UnitType.Townhall.type_ids or footprint is None:
            return 0, 0

        built_at = _point_built_at(in_production, data.creation_ability, builds_not_begun)
        if built_at is None:
            return 0, 0

        covered = footprint.bounding_box(at=built_at)
        for expansion in self._api.expansions:
            if expansion.center in covered:
                return self._fields_and_free_geysers_of(expansion)

        return 0, 0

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
                )
            )
        return completions, producer_activities


def _point_built_at(
    in_production: InProduction, creation_ability: AbilityId | None, builds_not_begun: dict[int, int]
) -> Point | None:
    """Where the structure `in_production` stands, or for a build not begun, the point its worker's order of
    `creation_ability` is aimed at: the worker's first such order for the first of its builds read, as
    `builds_not_begun` counts them, the second for the second. `None` where neither says."""
    if in_production.unit is not None:
        return in_production.unit.position

    worker = in_production.producer
    if worker is None:
        return None

    read_before = builds_not_begun.get(worker.id, 0)
    builds_not_begun[worker.id] = read_before + 1
    points = [
        target
        for order in worker.orders
        if order.ability is creation_ability and isinstance(target := order.known_target, Point)
    ]
    return points[read_before] if read_before < len(points) else None
