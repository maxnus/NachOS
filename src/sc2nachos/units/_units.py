"""A collection of units."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from typing import TYPE_CHECKING, Any, TypeVar, cast, final, overload

from sc2nachos.gamedata._unit_type import UnitType
from sc2nachos.geometry import Area, Point, Tile
from sc2nachos.ids import AbilityId, BuffId, UnitTypeId
from sc2nachos.units._own_unit import OwnUnit
from sc2nachos.units._unit import Unit
from sc2nachos.units._values import Alliance, Visibility

if TYPE_CHECKING:
    from sc2nachos.commands import Command
    from sc2nachos.commands._command_book import CommandBook
    from sc2nachos.geometry import PointLike


# How far from a structure's position, along each axis, a point in its footprint can lie: half the widest footprint, a
# huge rock's 12 tiles, and the tile it centers on.
_FOOTPRINT_REACH = 7.0
# What a command given to no unit raises.
COMMAND_NEEDS_A_UNIT = "a command needs a unit to give it to"

# A collection is covariant in its units, as an immutable sequence is: a collection of own units is a collection of
# units, and `own` and `commandable` read one. The type parameter syntax would infer the variance, and infers it
# invariant through those two self types, so the variable declares it.
U = TypeVar("U", bound=Unit[Any], covariant=True)


@final
class Units(Sequence[U]):
    """An immutable, ordered collection of units. Filters keep the order.

    Every filter returns a new collection. A query that picks the nearest unit, such as `closest_to`, raises
    `ValueError` on an empty collection; `structure_at` answers `None` where no structure stands. Two collections are
    equal, and hash alike, when they hold the same units in the same order; a collection never equals a tuple or a
    list.
    """

    __slots__ = ("_by_id", "_units")

    _units: tuple[U, ...]
    _by_id: dict[int, U] | None

    def __init__(self, units: Iterable[U] = ()) -> None:
        self._units = tuple(units)
        self._by_id = None

    @classmethod
    def combined[V: Unit[Any]](cls, *collections: Iterable[V]) -> Units[V]:
        """Every unit of `collections` in one collection, in order, each unit at its first appearance.

        Units are matched by id, so a unit in two collections appears once, and collections that overlap combine
        cleanly.
        """
        index: dict[int, V] = {}
        for collection in collections:
            for unit in collection:
                if unit.id not in index:
                    index[unit.id] = unit
        combined = Units(index.values())
        combined._by_id = index
        return combined

    def combined_with[V: Unit[Any]](self, units: V | Iterable[V]) -> Units[U | V]:
        """These units and then `units`, one unit or many, each unit at its first appearance, matched by id as
        `combined` matches them."""
        return Units.combined(self._units, _unit_tuple(units))

    def __len__(self) -> int:
        return len(self._units)

    def __iter__(self) -> Iterator[U]:
        return iter(self._units)

    @overload
    def __getitem__(self, index: int) -> U: ...

    @overload
    def __getitem__(self, index: slice) -> Units[U]: ...

    def __getitem__(self, index: int | slice) -> U | Units[U]:
        if isinstance(index, slice):
            return Units(self._units[index])
        return self._units[index]

    def __contains__(self, unit: object) -> bool:
        return unit in self._units

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Units):
            return NotImplemented
        return self._units == other._units

    def __hash__(self) -> int:
        return hash(self._units)

    def __repr__(self) -> str:
        return f"Units({list(self._units)!r})"

    # By id.

    def _index(self) -> dict[int, U]:
        """The units by id, built on first use."""
        if self._by_id is None:
            self._by_id = {unit.id: unit for unit in self._units}
        return self._by_id

    @property
    def ids(self) -> frozenset[int]:
        """The id of every unit."""
        return frozenset(self._index())

    def by_id(self, unit_id: int) -> U:
        """The unit with `unit_id`. Raises `KeyError` if there is none."""
        return self._index()[unit_id]

    def get(self, unit_id: int) -> U | None:
        """The unit with `unit_id`, or `None` if there is none."""
        return self._index().get(unit_id)

    def with_ids(self, unit_ids: int | Iterable[int]) -> Units[U]:
        """The units whose id is `unit_ids`, one id, or in it, a collection of them."""
        wanted = {unit_ids} if isinstance(unit_ids, int) else set(unit_ids)
        return Units(unit for unit in self._units if unit.id in wanted)

    def without_ids(self, unit_ids: int | Iterable[int]) -> Units[U]:
        """The units whose id is not `unit_ids`, one id, or not in it, a collection of them."""
        unwanted = {unit_ids} if isinstance(unit_ids, int) else set(unit_ids)
        return Units(unit for unit in self._units if unit.id not in unwanted)

    def without(self, units: Unit[Any] | Iterable[Unit[Any]]) -> Units[U]:
        """These units, leaving out `units`, one unit or many, matched by NachOS id, so a structure remembered under a
        new tag still matches."""
        return self.without_ids(unit.id for unit in _unit_tuple(units))

    # By what they are.

    def filter(self, predicate: Callable[[U], bool]) -> Units[U]:
        """The units for which `predicate` is true."""
        return Units(unit for unit in self._units if predicate(unit))

    @overload
    def of_type[K: UnitType.AnyType](
        self: Units[OwnUnit[Any]], unit_type: type[K], /, *unit_types: type[K]
    ) -> Units[OwnUnit[K]]: ...

    @overload
    def of_type[K: UnitType.AnyType](
        self: Units[Unit[Any]], unit_type: type[K], /, *unit_types: type[K]
    ) -> Units[Unit[K]]: ...

    @overload
    def of_type(
        self, unit_type: type[UnitType.AnyType] | UnitTypeId, /, *unit_types: type[UnitType.AnyType] | UnitTypeId
    ) -> Units[U]: ...

    @overload
    def of_type(self, type_ids: Iterable[UnitTypeId], /) -> Units[U]: ...

    def of_type(
        self,
        types: type[UnitType.AnyType] | UnitTypeId | Iterable[UnitTypeId],
        /,
        *unit_types: type[UnitType.AnyType] | UnitTypeId,
    ) -> Units[Any]:
        """The units of the given types, each a `UnitType`, a group of them, or a `UnitTypeId`, or of the
        `UnitTypeId`s in one collection given alone. Typed as those types when every one is a `UnitType`; the
        collection keeps its type otherwise. Raises `TypeError` for anything else.
        """
        if isinstance(types, UnitTypeId) and not unit_types:
            return Units(unit for unit in self._units if unit.type_id is types)
        wanted = _type_ids_of(types, unit_types)
        return Units(unit for unit in self._units if unit.type_id in wanted)

    @overload
    def excluding_type(
        self, unit_type: type[UnitType.AnyType] | UnitTypeId, /, *unit_types: type[UnitType.AnyType] | UnitTypeId
    ) -> Units[U]: ...

    @overload
    def excluding_type(self, type_ids: Iterable[UnitTypeId], /) -> Units[U]: ...

    def excluding_type(
        self,
        types: type[UnitType.AnyType] | UnitTypeId | Iterable[UnitTypeId],
        /,
        *unit_types: type[UnitType.AnyType] | UnitTypeId,
    ) -> Units[U]:
        """The units not of any of the given types, taken as `of_type` takes them."""
        if isinstance(types, UnitTypeId) and not unit_types:
            return Units(unit for unit in self._units if unit.type_id is not types)
        unwanted = _type_ids_of(types, unit_types)
        return Units(unit for unit in self._units if unit.type_id not in unwanted)

    def _of_alliance(self, alliance: Alliance) -> Units[U]:
        return Units(unit for unit in self._units if unit._raw_alliance == alliance)

    @property
    def own[K: UnitType.AnyType](self: Units[Unit[K]]) -> Units[OwnUnit[K]]:
        """This player's units."""
        return Units(unit for unit in self._units if isinstance(unit, OwnUnit))

    @property
    def allied(self) -> Units[U]:
        """The units of this player's allies."""
        return self._of_alliance(Alliance.ALLY)

    @property
    def neutral(self) -> Units[U]:
        """The map's own units."""
        return self._of_alliance(Alliance.NEUTRAL)

    @property
    def enemy(self) -> Units[U]:
        """The enemies' units."""
        return self._of_alliance(Alliance.ENEMY)

    @property
    def structures(self) -> Units[U]:
        """The structures, as `UnitType.Structure` has them: the types the game's tables give the structure
        attribute."""
        return self._in_group(UnitType.Structure)

    @property
    def non_structures(self) -> Units[U]:
        """The units that are not structures, those of `UnitType.NonStructure`: larvae, eggs and a sieged tank among
        them, and not a lifted barracks."""
        return self._in_group(UnitType.NonStructure)

    @property
    def workers(self) -> Units[U]:
        """The workers: SCVs, probes and drones, burrowed or not, as `UnitType.Worker` has them. A MULE is none."""
        return self._in_group(UnitType.Worker)

    @property
    def townhalls(self) -> Units[U]:
        """The townhalls, a lifted command center among them, as `UnitType.Townhall` has them."""
        return self._in_group(UnitType.Townhall)

    @property
    def mineral_fields(self) -> Units[U]:
        """The mineral fields of every kind, as `UnitType.AnyMineralField` has them."""
        return self._in_group(UnitType.AnyMineralField)

    @property
    def geysers(self) -> Units[U]:
        """The vespene geysers of every kind, as `UnitType.AnyVespeneGeyser` has them."""
        return self._in_group(UnitType.AnyVespeneGeyser)

    @property
    def gas_buildings(self) -> Units[U]:
        """The refineries, assimilators and extractors, as `UnitType.GasBuilding` has them."""
        return self._in_group(UnitType.GasBuilding)

    def _in_group(self, group: type[UnitType.AnyType]) -> Units[U]:
        """The units of a type in `group`."""
        wanted = group.type_ids
        return Units(unit for unit in self._units if unit.type_id in wanted)

    @property
    def complete(self) -> Units[U]:
        """The units that have finished building or warping in. Raises `NotReportedError` for a unit never shown
        visible."""
        return Units(unit for unit in self._units if unit.is_complete)

    @property
    def not_complete(self) -> Units[U]:
        """The units still building or warping in: those `complete` leaves out. Raises `NotReportedError` as it
        does."""
        return Units(unit for unit in self._units if not unit.is_complete)

    @property
    def alive(self) -> Units[U]:
        """The units not known to be dead, as `Unit.is_alive` has it."""
        return Units(unit for unit in self._units if unit.is_alive)

    @property
    def dead(self) -> Units[U]:
        """The units known to be dead: those `alive` leaves out."""
        return Units(unit for unit in self._units if unit.is_dead)

    @property
    def listed(self) -> Units[U]:
        """The units the last observation listed, as `Unit.is_listed` has it."""
        return Units(unit for unit in self._units if unit.is_listed)

    @property
    def not_listed(self) -> Units[U]:
        """The units the last observation did not list: those `listed` leaves out."""
        return Units(unit for unit in self._units if not unit.is_listed)

    @property
    def visible(self) -> Units[U]:
        """The units the last observation showed visible, as `Unit.is_visible` has it: in it, and seen, not cloaked or
        detected."""
        return Units(unit for unit in self._units if unit.is_visible)

    @property
    def commandable[K: UnitType.AnyType](self: Units[Unit[K]]) -> Units[OwnUnit[K]]:
        """The units this player can command now, as `Unit.is_commandable` has it."""
        return Units(unit for unit in self._units if isinstance(unit, OwnUnit) and unit.is_listed)

    def command(
        self: Units[OwnUnit[Any]],
        ability: AbilityId,
        *,
        target: PointLike | Unit[Any] | None = None,
        queued: bool = False,
        force: bool = False,
    ) -> Command:
        """Command the units to use `ability`, aimed at a point, a unit or nothing, and return the `Command`.

        Every unit carries it out, and a unit held twice counts once. An ability every unit of one command
        carries out (`AbilityData.multi_unit`) goes out as one action naming them all, so units commanded together
        keep their spacing where the game spreads them; any other goes out as an action to each. `queued` puts the
        command behind each unit's orders. Nothing is sent until the turn's handlers have all run.

        Commands of an ability that joins other commands (`AbilityData.joins_other_commands`), given apart in one turn,
        go out as one action where they are aimed at the same unit, or at the same point as the game keeps it, and are
        queued alike, so units commanded one at a time keep their spacing too. A command joins the last such action
        before it unless one of its units is named in that action or a later one, so a unit's commands go out in the
        order it was given them; another unit's may go out ahead of commands given before them. A command aimed at one
        of its own units, as a transport's unload where it stands is, joins nothing, and nothing joins it. The game
        answers an action naming several units `Success` if any of them can take it, so then every command it carries
        counts as sent: one whose units could not take it is not listed in `api.action_failures`, and the same command
        given them again is left out as one they are carrying out until the observations would show it.

        An unqueued command that replaces a unit's orders is not sent to a unit already doing it: sending it would only
        drop what the unit has queued behind it. What a unit is doing is the last such command sent to it, while the
        observation after its turn may not show it yet, and otherwise its first reported order. `force` sends it to
        those units too: that is how a unit is made to drop its queue and go on with its current order. It still
        competes with the turn's other commands like any other.

        An ability that goes out as another for some types (`AbilityData.sent_as`) goes out as that one to their units,
        in actions of its own, which join other commands' as the ability's own do. An add-on given no target goes out
        aimed at where its structure stands, as `build` says. An action the game refuses is listed in
        `api.action_failures` once for each unit it names, under the ability of that unit's command.

        Raises `ValueError` for no units, and `TypeError` for a unit that is not this player's. Raises `TypeError` for
        a target the ability cannot be aimed at, for an add-on with no point given to a flying structure, and for a
        transport's unload at a point aimed at one of the units itself, which is `UNLOAD` for that one: a group given
        an unload at one of its own transports is two commands. Raises `ValueError` for a research given to several
        units, and for an ability that places something at its target (`AbilityData.places_at_target`) given to several
        aimed at one; and for a custom ability given to a type it has nothing to be sent as for, or which this game's
        tables lack an ability it is sent as for.
        """
        return self._command_book().command(self._units, ability, target=target, queued=queued, force=force)

    def train(
        self: Units[OwnUnit[UnitType.Structure | UnitType.Larva]],
        unit_type: UnitTypeId,
        *,
        target: PointLike | Unit[Any] | None = None,
        queued: bool = False,
        force: bool = False,
    ) -> Command:
        """Command the units to make a unit of `unit_type` and return the `Command`, as `command` gives the ability
        their type makes it with: a barracks's `BARRACKS_TRAIN_MARINE`, a warp gate's `WARP_GATE_WARP_IN_ZEALOT`, aimed
        at a point, a larva's `LARVA_MORPH_DRONE`.

        It commands what a structure or a larva makes that is not a structure; `build` commands a structure a worker
        makes and an add-on, and `command` the rest, a morph such as an orbital command's or a baneling's among them.

        Raises `ValueError` where one of the units does not train `unit_type`, saying what does, and where two of them
        make it with different abilities, as a gateway and a warp gate a zealot: they are commanded apart. Raises
        otherwise as `command` does.
        """
        return self._command_book().train(self._units, unit_type, target=target, queued=queued, force=force)

    def build(
        self: Units[OwnUnit[UnitType.Worker | UnitType.AnyBarracks | UnitType.AnyFactory | UnitType.AnyStarport]],
        unit_type: UnitTypeId,
        *,
        target: PointLike | Unit[Any] | None = None,
        queued: bool = False,
        force: bool = False,
    ) -> Command:
        """Command the units to make a structure of `unit_type` and return the `Command`, as `command` gives the
        ability their type makes it with: an SCV's `SCV_BUILD_SUPPLY_DEPOT` aimed at a point, a drone's
        `DRONE_MORPH_EXTRACTOR` aimed at a geyser, a barracks's `BUILD_TECH_LAB`.

        It commands a structure a worker makes, and an add-on; `train` commands what a structure or a larva makes that
        is not a structure, and `command` the rest, a morph such as an orbital command's or a lair's among them.

        An add-on given no target goes out aimed at where its structure stands, which builds it beside the structure as
        no target would. With no point the game drops it in silence while a unit holds the add-on's site, and goes on
        dropping it once the site is clear (in game); aimed there, a held site is listed in `api.action_failures`. The
        `Command` keeps the target it was given, none.

        Raises `ValueError` where one of the units does not build `unit_type`, saying what does, and where two of them
        make it with different abilities. Raises otherwise as `command` does: `ValueError` for workers given one site.
        """
        return self._command_book().build(self._units, unit_type, target=target, queued=queued, force=force)

    def _command_book(self) -> CommandBook:
        """The book the units' commands go into. Raises `ValueError` for no units, and `TypeError` for a unit that is
        not this player's."""
        if not self._units:
            raise ValueError(COMMAND_NEEDS_A_UNIT)
        for unit in self._units:
            if not isinstance(unit, OwnUnit):
                raise TypeError(f"only this player's units take a command, and {unit} is not one")
        return self._units[0]._tracker.command_book

    @property
    def ground(self) -> Units[U]:
        """The units on the ground: those not flying, and the structures remembered in the fog, whose flying the game
        does not report, as `Unit.is_ground_structure` takes them."""
        return Units(unit for unit in self._units if _is_on_the_ground(unit))

    @property
    def air(self) -> Units[U]:
        """The units in the air: those `ground` leaves out."""
        return Units(unit for unit in self._units if not _is_on_the_ground(unit))

    @property
    def idle[O: OwnUnit[Any]](self: Units[O]) -> Units[O]:
        """This player's units without orders."""
        return Units(unit for unit in self._units if unit.is_idle)

    def doing[O: OwnUnit[Any]](self: Units[O], abilities: AbilityId | Collection[AbilityId]) -> Units[O]:
        """This player's units whose current order carries out `abilities`, one ability or any of several."""
        return Units(unit for unit in self._units if unit.is_doing(abilities))

    def with_buff(self, buff_ids: BuffId | Collection[BuffId]) -> Units[U]:
        """The units with `buff_ids`, one buff or any of several, among their buffs. Raises `NotReportedError` for a
        unit never shown visible."""
        return Units(unit for unit in self._units if unit.has_buff(buff_ids))

    # By what they can hit.

    def having_in_range(self, target: Unit[Any], *, margin: float = 0.0) -> Units[U]:
        """The units that have `target` in range of a weapon, as `Unit.has_in_range` has it. Raises
        `NotReportedError` as it does."""
        return Units(unit for unit in self._units if unit.has_in_range(target, margin=margin))

    def in_range_of(self, attacker: Unit[Any], *, margin: float = 0.0) -> Units[U]:
        """The units `attacker` has in range of a weapon, as `Unit.has_in_range` has it. Raises `NotReportedError` as
        it does."""
        return Units(unit for unit in self._units if attacker.has_in_range(unit, margin=margin))

    # By where they are. Written as plain loops over each unit's position: measured three times faster than `min`
    # with a key, and faster than building an array of positions, which would have to be rebuilt on every query
    # since the units move.

    def inside(self, areas: Area | Iterable[Area]) -> Units[U]:
        """The units standing in `areas`: in one area, or in any of several."""
        if isinstance(areas, Area):
            return Units(unit for unit in self._units if unit._position in areas)
        regions = tuple(areas)
        return Units(unit for unit in self._units if any(unit._position in region for region in regions))

    def outside(self, areas: Area | Iterable[Area]) -> Units[U]:
        """The units standing in none of `areas`: those `inside` leaves out."""
        if isinstance(areas, Area):
            return Units(unit for unit in self._units if unit._position not in areas)
        regions = tuple(areas)
        return Units(unit for unit in self._units if not any(unit._position in region for region in regions))

    def within(self, distance: float, *, of: PointLike | Unit[Any] | Iterable[PointLike | Unit[Any]]) -> Units[U]:
        """The units at most `distance` from `of`, a point or a unit, or from any of several, measured between
        positions. Raises `ValueError` for a distance that is negative or not a number."""
        if not distance >= 0:
            raise ValueError(f"a distance is at least 0, not {distance}")
        centers = _positions(of)
        distance_squared = distance * distance
        kept = []
        for unit in self._units:
            position = unit._position
            x, y = position[0], position[1]
            for cx, cy in centers:
                dx = x - cx
                dy = y - cy
                if dx * dx + dy * dy <= distance_squared:
                    kept.append(unit)
                    break
        return Units(kept)

    def beyond(self, distance: float, *, of: PointLike | Unit[Any] | Iterable[PointLike | Unit[Any]]) -> Units[U]:
        """The units farther than `distance` from `of`, a point or a unit, and from every one of several: those
        `within` leaves out. Raises `ValueError` as `within` does."""
        return self.without(self.within(distance, of=of))

    def split_by_distance(self, max_gap: float) -> tuple[Units[U], ...]:
        """The units split into clusters more than `max_gap` apart, measured between positions: two units at most
        `max_gap` apart are in one cluster, and so are two joined through any chain of such units, however far apart.

        The clusters come in the order of their first units, and each keeps the order of its units. Empty for no units.
        Raises `ValueError` for a `max_gap` that is negative or not a number.
        """
        if not max_gap >= 0:
            raise ValueError(f"a distance is at least 0, not {max_gap}")
        max_gap_squared = max_gap * max_gap
        # The x, y and index of each unit in no cluster yet, sorted by x, so that a unit is measured only to those
        # within `max_gap` of it along x.
        unclustered = sorted((unit._position[0], unit._position[1], index) for index, unit in enumerate(self._units))
        clusters: list[list[int]] = []
        while unclustered:
            cluster = [unclustered.pop()]
            # The loop also walks the units it adds to the cluster, so it ends once none has another near it.
            for x, y, _ in cluster:
                start = bisect_left(unclustered, (x - max_gap,))
                stop = bisect_right(unclustered, (x + max_gap, math.inf))
                too_far = []
                for candidate in unclustered[start:stop]:
                    dx = candidate[0] - x
                    dy = candidate[1] - y
                    if dx * dx + dy * dy <= max_gap_squared:
                        cluster.append(candidate)
                    else:
                        too_far.append(candidate)
                unclustered[start:stop] = too_far
            clusters.append(sorted(index for _, _, index in cluster))
        return tuple(Units(self._units[index] for index in cluster) for cluster in sorted(clusters))

    def sorted(self, key: Callable[[U], Any], *, reverse: bool = False) -> Units[U]:
        """The units in the order of `key`, ascending unless `reverse`. Units of equal key keep their order."""
        return Units(sorted(self._units, key=key, reverse=reverse))

    def sorted_by_distance_to(self, point_or_unit: PointLike | Unit[Any]) -> Units[U]:
        """The units from nearest to `point_or_unit`, a point or a unit's position, to furthest. Units at equal
        distance keep their order."""
        x, y = _ground_position_of(point_or_unit)
        distances = []
        for unit in self._units:
            position = unit._position
            dx = position[0] - x
            dy = position[1] - y
            distances.append(dx * dx + dy * dy)
        order = sorted(range(len(distances)), key=distances.__getitem__)
        return Units(self._units[index] for index in order)

    def closest_n_to(self, count: int, point_or_unit: PointLike | Unit[Any]) -> Units[U]:
        """The `count` units nearest to `point_or_unit`, a point or a unit's position, nearest first, or all of them if
        there are fewer."""
        if count < 0:
            raise ValueError(f"cannot pick {count} units")
        return self.sorted_by_distance_to(point_or_unit)[:count]

    def closest_to(self, point_or_unit: PointLike | Unit[Any]) -> U:
        """The unit nearest to `point_or_unit`, a point or a unit's position. At equal distance, the first in the
        collection: a unit in it is at distance 0 from itself, and is picked unless another on the same spot comes
        first."""
        if not self._units:
            raise ValueError("no units to choose from")
        x, y = _ground_position_of(point_or_unit)
        closest = self._units[0]
        nearest = math.inf
        for unit in self._units:
            position = unit._position
            dx = position[0] - x
            dy = position[1] - y
            distance = dx * dx + dy * dy
            if distance < nearest:
                nearest = distance
                closest = unit
        return closest

    def closest_distance_to(self, point_or_unit: PointLike | Unit[Any]) -> float:
        """The distance from `point_or_unit`, a point or a unit's position, to the nearest unit's position."""
        if not self._units:
            raise ValueError("no units to measure to")
        x, y = _ground_position_of(point_or_unit)
        nearest = math.inf
        for unit in self._units:
            position = unit._position
            dx = position[0] - x
            dy = position[1] - y
            distance = dx * dx + dy * dy
            if distance < nearest:
                nearest = distance
        return math.sqrt(nearest)

    def structure_at(self, point: PointLike | Tile) -> U | None:
        """The structure on the ground whose footprint holds `point`, a tile reading as its center, or `None` if none of
        these does. Of one in sight and a snapshot over the same ground, the one in sight; a lifted structure covers no
        ground."""
        tile = Tile.at(point)
        x, y = _ground_position_of(tile.center if isinstance(point, Tile) else point)
        remembered = None
        for unit in self._units:
            position = unit._position
            if abs(position[0] - x) > _FOOTPRINT_REACH or abs(position[1] - y) > _FOOTPRINT_REACH:
                continue
            if not unit.is_ground_structure or (footprint := unit.footprint) is None:
                continue
            if tile not in footprint.tiles(at=position):
                continue
            if unit.is_listed and unit.visibility.in_sight:
                return unit
            if remembered is None:
                remembered = unit
        return remembered

    @property
    def center(self) -> Point:
        """The mean of the units' positions."""
        if not self._units:
            raise ValueError("no units to find the center of")
        x = y = 0.0
        for unit in self._units:
            position = unit._position
            x += position[0]
            y += position[1]
        count = len(self._units)
        return Point((x / count, y / count))

    # Totals, each named after the `Unit` property it adds up and read as that property reads: a unit out of sight
    # counts as it last read in sight, and one the game never showed visible raises `NotReportedError`.

    @property
    def supply_used(self) -> float:
        """The supply the units take, their types' `supply_used` together: 0.5 for a zergling, 0 for a structure."""
        return sum((unit.type_data.supply_used for unit in self._units), 0.0)

    @property
    def health(self) -> float:
        """The units' health together."""
        return sum((unit.health for unit in self._units), 0.0)

    @property
    def health_max(self) -> float:
        """The units' maximum health together."""
        return sum((unit.health_max for unit in self._units), 0.0)

    @property
    def health_fraction(self) -> float:
        """The units' health together as a fraction of their maximum health together, so that a big unit weighs more
        than a small one. 0 where that maximum is 0, as for no units."""
        return _fraction(self.health, self.health_max)

    @property
    def shield(self) -> float:
        """The units' shield together."""
        return sum((unit.shield for unit in self._units), 0.0)

    @property
    def shield_max(self) -> float:
        """The units' maximum shield together."""
        return sum((unit.shield_max for unit in self._units), 0.0)

    @property
    def shield_fraction(self) -> float:
        """The units' shield together as a fraction of their maximum shield together, so that a unit without one does
        not lower it. 0 where that maximum is 0, as for no units or none with a shield."""
        return _fraction(self.shield, self.shield_max)

    @property
    def life(self) -> float:
        """The units' health and shield together."""
        return sum((unit.life for unit in self._units), 0.0)

    @property
    def life_max(self) -> float:
        """The units' maximum health and shield together."""
        return sum((unit.life_max for unit in self._units), 0.0)

    @property
    def life_fraction(self) -> float:
        """The units' health and shield together as a fraction of their maximum together. 0 where that maximum is 0,
        as for no units."""
        return _fraction(self.life, self.life_max)

    @property
    def energy(self) -> float:
        """The units' energy together."""
        return sum((unit.energy for unit in self._units), 0.0)

    @property
    def energy_max(self) -> float:
        """The units' maximum energy together."""
        return sum((unit.energy_max for unit in self._units), 0.0)

    @property
    def energy_fraction(self) -> float:
        """The units' energy together as a fraction of their maximum energy together, so that a unit without energy
        does not lower it. 0 where that maximum is 0, as for no units or none with energy."""
        return _fraction(self.energy, self.energy_max)


def _fraction(part: float, whole: float) -> float:
    """`part` as a fraction of `whole`, or 0 where `whole` is 0."""
    return part / whole if whole else 0.0


def _unit_tuple[T: Unit[Any]](units: T | Iterable[T]) -> tuple[T, ...]:
    """The units given, one unit or any number of them, as a tuple."""
    return (units,) if isinstance(units, Unit) else tuple(units)


def _type_ids_of(
    types: type[UnitType.AnyType] | UnitTypeId | Iterable[UnitTypeId],
    unit_types: tuple[type[UnitType.AnyType] | UnitTypeId, ...],
) -> frozenset[UnitTypeId]:
    """The ids `types` and `unit_types` stand for, as `of_type` takes them: each a `UnitType` or a group, expanded to
    its types, or a `UnitTypeId`; or a collection of `UnitTypeId`s as `types` alone. Raises `TypeError` for anything
    else."""
    if isinstance(types, type) and issubclass(types, UnitType.AnyType) and not unit_types:
        return types.type_ids
    if unit_types or isinstance(types, UnitTypeId | type | str) or not isinstance(types, Iterable):
        return _unit_type_ids_in((types, *unit_types))
    ids = frozenset(types)
    if not all(isinstance(type_id, UnitTypeId) for type_id in ids):
        raise TypeError(f"a collection of unit types holds UnitTypeIds alone, not {sorted(map(repr, ids))}")
    return ids


def _unit_type_ids_in(unit_types: Iterable[object]) -> frozenset[UnitTypeId]:
    """The ids `unit_types` stand for, each a `UnitTypeId`, or a `UnitType` or a group expanded to its types. Raises
    `TypeError` for anything else, a collection among them."""
    ids: set[UnitTypeId] = set()
    for unit_type in unit_types:
        if isinstance(unit_type, UnitTypeId):
            ids.add(unit_type)
        elif isinstance(unit_type, type) and issubclass(unit_type, UnitType.AnyType):
            ids.update(unit_type.type_ids)
        else:
            raise TypeError(f"a unit type is a UnitTypeId, a UnitType or a group of them, not {unit_type!r}")
    return frozenset(ids)


def _is_on_the_ground(unit: Unit[Any]) -> bool:
    """Whether `unit` stands on the ground: one not flying, and a structure remembered in the fog, whose flying the game
    does not report."""
    return unit.visibility is Visibility.IN_FOG or not unit.is_flying


def _positions(of: PointLike | Unit[Any] | Iterable[PointLike | Unit[Any]]) -> list[tuple[float, float]]:
    """The ground positions of `of`: a point, a unit, or several of either."""
    # A point is a tuple of numbers; several are anything else that iterates.
    if isinstance(of, Unit) or (isinstance(of, tuple) and of and not isinstance(of[0], (tuple, Unit))):
        return [_ground_position_of(cast("PointLike | Unit[Any]", of))]
    several = cast("Iterable[PointLike | Unit[Any]]", of)
    return [_ground_position_of(item) for item in several]


def _ground_position_of(point_or_unit: PointLike | Unit[Any]) -> tuple[float, float]:
    """The ground-plane coordinates of `point_or_unit`: a point, or a unit's position."""
    if isinstance(point_or_unit, Unit):
        return point_or_unit._position[0], point_or_unit._position[1]
    return point_or_unit[0], point_or_unit[1]
