"""The state of the game as the planner reads it: plain values, taken from the api, which a bot may change."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, final

from sc2nachos.gamedata import Resources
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
@dataclass(frozen=True, slots=True, kw_only=True)
class ProducerActivity:
    """A producer kept busy by what it makes now: a train, a morph, an add-on or a research."""

    producer_type: UnitTypeId
    """The type the producer counts as."""
    time_until_start: GameTime
    """The time from the state's until it starts: zero for one running, more for one queued behind another."""
    time_left: GameTime
    """The time from the state's until it is done."""
    needs_tech_lab: bool
    """Whether it is a unit its producer makes only with a tech lab."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class UnitCompletion:
    """A unit in production but a structure a worker builds: a train, a morph or an add-on."""

    unit_type: UnitTypeId
    """The type it counts as."""
    time_left: GameTime
    """The time from the state's until it is done, after what its producer makes before it."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerBuild:
    """A structure a worker builds, going up or with the worker on its way."""

    unit_type: UnitTypeId
    """The type it counts as."""
    time_left: GameTime
    """The building it has left: its whole build time if not begun."""
    builder_walks_there: bool
    """Whether a worker has yet to walk there: for a build not begun, and for a structure going up whose worker has
    left."""
    mineral_fields_added: int = 0
    """The mineral fields it brings once done. For a townhall at an expansion, the fields the expansion has left; none
    for a townhall anywhere else, and for any other structure."""
    geysers_added: int = 0
    """The geysers it brings once done, each free for a gas building. For a townhall at an expansion, the expansion's
    geysers with no gas building on them; none for a townhall anywhere else, and for any other structure."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlannerState:
    """The state of the game a plan starts from, as plain values: what `Planner.read_state` reads, which a bot may
    change with `dataclasses.replace` and hand to `Planner.plan_now`, to leave out a base about to fall, say. The
    planner pools what it holds: it never knows which base a field, a gas building or a worker is at.

    It holds each unit as the type it counts as, as `Planner` says: a barracks for a flying one, a siege tank for a
    sieged one, a hellion for a hellbat, a refinery for a rich one.

    Raises `ValueError` for `orbital_command_energies` of more or fewer orbital commands than `units` counts, and for
    `mineral_field_contents` of more or fewer fields than `mineral_fields`."""

    time: GameTime
    """The game time it was taken at, from which the plan's times count."""
    resources: Resources
    """The minerals and vespene in stock."""
    collected_resources: Resources = Resources(0.0, 0.0)
    """The minerals and vespene collected in the game so far, as its score counts them. A plan adds what it expects to
    collect to it, for `BuildPlan.measure_deviation` to hold a later state's against: nothing by default, which serves a
    state made by hand as long as the later one's counts from there too."""
    supply_used: float
    """The supply taken, by units alive and in production."""
    supply_cap: float
    """The supply cap, up to the game's limit. Where it is below `supply_used`, after a supply depot was lost, say, a
    plan starts nothing that takes supply until it has raised the cap to what is taken with it."""
    units: Mapping[UnitTypeId, int]
    """The number of this player's finished units alive counted as each type, those inside a gas building or a
    transport included, which the observation leaves out."""
    upgrades: frozenset[UpgradeId] = frozenset()
    """The upgrades done."""
    unit_completions: tuple[UnitCompletion, ...] = ()
    """Each unit in production but a structure a worker builds."""
    upgrade_completions: Mapping[UpgradeId, GameTime] = field(default_factory=dict)
    """Each upgrade being researched, with the time until it is done."""
    producer_activities: tuple[ProducerActivity, ...] = ()
    """What keeps each producer busy now."""
    worker_builds: tuple[WorkerBuild, ...] = ()
    """Each structure a worker builds, going up or with the worker on its way."""
    mineral_fields: int = 0
    """The mineral fields left at bases with a finished townhall of this player's."""
    mineral_field_contents: tuple[float, ...] | None = None
    """The minerals left in each of the `mineral_fields`, the most first, infinite for a field the game reports no
    minerals of. A plan takes each field to run out once that much is mined from it, with every worker it takes
    mining it from the plan's start. `None` for a state that does not say, as one made by hand: its fields then never
    run out."""
    gas_buildings_with_vespene: int = 0
    """This player's finished gas buildings with vespene left."""
    vespene_collectors: int = 0
    """The workers collecting vespene now: those the game counts as assigned to those gas buildings. The planner takes
    every other worker that builds nothing to be mining."""
    free_geysers: int = 0
    """The geysers without a gas building at bases with a finished townhall of this player's, less one for each gas
    building a worker is on its way to build."""
    orbital_command_energies: tuple[float, ...] | None = None
    """The energy of each of this player's finished orbital commands, the most first, as many as `units` counts.
    `None` for a state that does not say, as one made by hand: each orbital command is then taken to have 50, the
    energy of one MULE."""
    mule_times_left: tuple[GameTime, ...] = ()
    """How long each of this player's MULEs has left to live, the longest first: none by default. A plan counts what
    each still mines in that time."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for fields that hold what the class's docstring refuses."""
        energies = self.orbital_command_energies
        orbital_commands = self.units.get(UnitTypeId.ORBITAL_COMMAND, 0)
        if energies is not None and len(energies) != orbital_commands:
            raise ValueError(
                f"orbital_command_energies holds the energy of {len(energies)} orbital commands, but units counts "
                f"{orbital_commands}"
            )
        contents = self.mineral_field_contents
        if contents is not None and len(contents) != self.mineral_fields:
            raise ValueError(
                f"mineral_field_contents holds the minerals of {len(contents)} fields, but mineral_fields is "
                f"{self.mineral_fields}"
            )

    def without_expected_losses(self, expected_losses: Mapping[UnitTypeId, int], *, model: TerranModel) -> PlannerState:
        """This state without the units of `expected_losses`, how many of each type the bot expects to lose, each as the
        type it counts as by `model`: as many fewer units alive, the supply they take given back, and the supply cap at
        most what the units left provide. At most as many workers collect vespene as SCVs are left. All else is this
        state's: what is in production, and the mineral fields and gas buildings, of which the state does not say whose
        they are. An orbital command lost takes the least of the `orbital_command_energies` with it, and a MULE lost the
        shortest of the `mule_times_left`. `Planner.plan_now` calls it for its `expected_losses`, with the planner's own
        model.

        Raises `ValueError` for a negative number, and for more of a type than the state has alive."""
        lost: dict[UnitTypeId, int] = {}
        for unit_type, count in expected_losses.items():
            if count < 0:
                raise ValueError(f"expected losses must not be negative: {dict(expected_losses)}")
            if count:
                counted = model.unit_type_counted_as(unit_type)
                lost[counted] = lost.get(counted, 0) + count
        if not lost:
            return self

        units = dict(self.units)
        unit_data = model.game_data.units
        supply_used = self.supply_used
        for unit_type, count in lost.items():
            if count > units.get(unit_type, 0):
                raise ValueError(
                    f"the state has {units.get(unit_type, 0)} {unit_type.name} alive, fewer than the {count} expected "
                    f"lost"
                )
            units[unit_type] -= count
            supply_used -= unit_data[unit_type].supply_used * count
        supply_cap = self.supply_cap
        if any(unit_data[unit_type].supply_provided for unit_type in lost):
            supply_provided = sum(unit_data[unit_type].supply_provided * count for unit_type, count in units.items())
            supply_cap = min(supply_cap, supply_provided)
        energies = self.orbital_command_energies
        if energies is not None and (orbital_commands_lost := lost.get(UnitTypeId.ORBITAL_COMMAND, 0)):
            energies = tuple(sorted(energies, reverse=True)[: len(energies) - orbital_commands_lost])
        mules_left = max(len(self.mule_times_left) - lost.get(UnitTypeId.MULE, 0), 0)
        return dataclasses.replace(
            self,
            units=units,
            supply_used=max(supply_used, 0.0),
            supply_cap=supply_cap,
            vespene_collectors=min(self.vespene_collectors, units.get(UnitTypeId.SCV, 0)),
            orbital_command_energies=energies,
            mule_times_left=tuple(sorted(self.mule_times_left, reverse=True)[:mules_left]),
        )


def read_planner_state(api: Api[object], *, model: TerranModel) -> PlannerState:
    """The state of the game `api` plays now, its unit types read by `model`."""
    counts, gas_buildings_with_vespene, vespene_collectors = _counts_of_own_units(api, model)
    field_contents, free_geysers = _bases_of(api)
    unit_completions, producer_activities, worker_builds = _production_of(api, model)
    refineries_not_begun = sum(
        build.unit_type is UnitTypeId.REFINERY and in_production.unit is None for build, in_production in worker_builds
    )
    upgrade_completions, research_activities = _researches_of(api, model)
    return PlannerState(
        time=api.time,
        resources=api.resources,
        collected_resources=api.score.collected,
        supply_used=api.supply.used,
        supply_cap=api.supply.cap,
        units=counts,
        upgrades=api.upgrades,
        unit_completions=tuple(unit_completions),
        upgrade_completions=upgrade_completions,
        producer_activities=tuple(producer_activities + research_activities),
        worker_builds=tuple(build for build, _ in worker_builds),
        mineral_fields=len(field_contents),
        mineral_field_contents=field_contents,
        gas_buildings_with_vespene=gas_buildings_with_vespene,
        vespene_collectors=vespene_collectors,
        free_geysers=max(free_geysers - refineries_not_begun, 0),
        orbital_command_energies=_energies_of_orbital_commands(api, model),
        mule_times_left=_times_left_of_mules(api),
    )


def _counts_of_own_units(api: Api[object], model: TerranModel) -> tuple[dict[UnitTypeId, int], int, int]:
    """The number of this player's finished units counted as each type, of its finished refineries with vespene left,
    and of the workers assigned to those. Those known alive count, an SCV inside a refinery and a marine in a bunker
    among them, which the last observation leaves out (in game)."""
    counts: dict[UnitTypeId, int] = {}
    gas_buildings_with_vespene = 0
    vespene_collectors = 0
    for unit in api.known_units.own:
        if not unit.is_complete:
            continue
        counted = model.unit_type_counted_as(unit.type_id)
        counts[counted] = counts.get(counted, 0) + 1
        if UnitType.GasBuilding.includes(unit) and unit.vespene_contents > 0:
            gas_buildings_with_vespene += 1
            vespene_collectors += unit.assigned_harvesters
    return counts, gas_buildings_with_vespene, vespene_collectors


def _energies_of_orbital_commands(api: Api[object], model: TerranModel) -> tuple[float, ...]:
    """The energy of each of this player's finished units counted as an orbital command, the most first."""
    energies = (
        unit.energy
        for unit in api.known_units.own
        if unit.is_complete and model.unit_type_counted_as(unit.type_id) is UnitTypeId.ORBITAL_COMMAND
    )
    return tuple(sorted(energies, reverse=True))


def _times_left_of_mules(api: Api[object]) -> tuple[GameTime, ...]:
    """How long each of this player's MULEs has left to live, the longest first. The game reports it of this player's
    own (in game)."""
    times_left = (unit.buff_duration_remaining for unit in api.known_units.own if unit.type_id is UnitTypeId.MULE)
    return tuple(sorted((time_left for time_left in times_left if time_left is not None), reverse=True))


def _bases_of(api: Api[object]) -> tuple[tuple[float, ...], int]:
    """The minerals left in each mineral field, the most first, and the geysers free, at bases with a finished
    townhall of this player's. A field that reads no minerals is one the game says nothing of, a field with none
    being dead (in game), so it is given as never running out."""
    field_contents: list[float] = []
    free_geysers = 0
    for expansion in api.expansions:
        townhall = expansion.townhall
        if townhall is not None and townhall.is_own and townhall.is_complete:
            _, free_geysers_of_it = fields_and_free_geysers_of(api, expansion)
            field_contents += [float(field.mineral_contents) or math.inf for field in expansion.mineral_fields.alive]
            free_geysers += free_geysers_of_it
    return tuple(sorted(field_contents, reverse=True)), free_geysers


def fields_and_free_geysers_of(api: Api[object], expansion: Expansion) -> tuple[int, int]:
    """The mineral fields `expansion` has left, and its geysers with no gas building on them."""
    gas_building_positions = {building.position for building in api.units.gas_buildings}
    free_geysers = sum(geyser.position not in gas_building_positions for geyser in expansion.geysers)
    return len(expansion.mineral_fields.alive), free_geysers


def _production_of(
    api: Api[object], model: TerranModel
) -> tuple[list[UnitCompletion], list[ProducerActivity], list[tuple[WorkerBuild, InProduction]]]:
    """Each unit in production but a structure an SCV builds, with the time until it is done; what keeps each
    producer busy; and each structure an SCV builds, with what it was read from. A structure not begun, or going up
    with no SCV building it, waits for an SCV's walk there."""
    completions: list[UnitCompletion] = []
    worker_builds: list[tuple[WorkerBuild, InProduction]] = []
    builds_not_begun: dict[int, int] = {}
    by_producer: dict[int, list[InProduction]] = {}
    producers: dict[int, OwnUnit[Any]] = {}
    for in_production in api.in_production(model.types_counted_as_items):
        unit_type = model.unit_type_counted_as(in_production.product)
        producer = in_production.producer
        if model.unit_items[unit_type].is_built_by_worker:
            walks_there = in_production.unit is None or producer is None
            mineral_fields, geysers = _fields_and_geysers_brought_by(api, in_production, builds_not_begun)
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
        lanes = [GameTime.ZERO] * max(producer.production_capacity, 1)
        for in_production in sorted(queue, key=lambda queued: queued.fraction == 0):
            unit_type = model.unit_type_counted_as(in_production.product)
            lane = lanes.index(min(lanes))
            start = lanes[lane]
            lanes[lane] = start + in_production.time_left
            completions.append(UnitCompletion(unit_type=unit_type, time_left=lanes[lane]))
            producer_activities.append(
                ProducerActivity(
                    producer_type=model.unit_type_counted_as(producer.type_id),
                    time_until_start=start,
                    time_left=lanes[lane],
                    needs_tech_lab=model.unit_items[unit_type].needs_tech_lab,
                )
            )
    return completions, producer_activities, worker_builds


def _fields_and_geysers_brought_by(
    api: Api[object], in_production: InProduction, builds_not_begun: dict[int, int]
) -> tuple[int, int]:
    """The mineral fields left and the geysers with no gas building at the expansion a townhall `in_production` stands
    at, or is to stand at: the expansion whose center the townhall covers. None of either for a townhall anywhere
    else, and for anything but a townhall. `builds_not_begun` counts the townhalls not begun read so far of each
    worker, by its id, and is counted up, so that a worker's second one reads its second order."""
    data = api.data.units[in_production.product]
    footprint = data.footprint
    if in_production.product not in UnitType.Townhall.type_ids or footprint is None:
        return 0, 0

    built_at = _point_built_at(in_production, data.creation_ability, builds_not_begun)
    if built_at is None:
        return 0, 0

    covered = footprint.bounding_box(at=built_at)
    for expansion in api.expansions:
        if expansion.center in covered:
            return fields_and_free_geysers_of(api, expansion)

    return 0, 0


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
        if order.ability == creation_ability and isinstance(target := order.known_target, Point)
    ]
    return points[read_before] if read_before < len(points) else None


def _researches_of(api: Api[object], model: TerranModel) -> tuple[dict[UpgradeId, GameTime], list[ProducerActivity]]:
    """Each research's time until it is done, one structure researching one at a time, and what keeps each researcher
    busy."""
    completions: dict[UpgradeId, GameTime] = {}
    producer_activities: list[ProducerActivity] = []
    free_after: dict[int, GameTime] = {}
    researches = sorted(api.researches.items(), key=lambda research: research[1].fraction == 0)
    for upgrade, research in researches:
        start = free_after.get(research.unit.id, GameTime.ZERO)
        end = start + research.time_left
        free_after[research.unit.id] = end
        completions[upgrade] = end
        producer_activities.append(
            ProducerActivity(
                producer_type=model.unit_type_counted_as(research.unit.type_id),
                time_until_start=start,
                time_left=end,
                needs_tech_lab=False,
            )
        )
    return completions, producer_activities
