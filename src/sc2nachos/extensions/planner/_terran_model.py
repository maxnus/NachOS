"""What Terran can make, read from the game's data, and Terran's rules on top."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, final

from sc2nachos.gamedata import Cost, Tech
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.match import Race
from sc2nachos.units import UnitType

if TYPE_CHECKING:
    from sc2nachos.gamedata import GameData, UnitTypeData

# The game's supply limit.
SUPPLY_LIMIT: Final = 200


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ProductionItem:
    """Something the planner can start: a unit, a structure, a townhall's morph, an add-on or an upgrade."""

    unit_type: UnitTypeId | None
    """What it makes, or `None` for an upgrade."""
    upgrade: UpgradeId | None
    """What it researches, or `None` for anything else."""
    cost: Cost
    """What it costs: the minerals and the vespene, paid as it starts, the supply it takes from its start, and the time
    it takes, never rounded to the plan's intervals."""
    supply_provided: float
    """The supply it adds to the cap once done, less what the type it morphs from provided."""
    producers: frozenset[UnitTypeId]
    """The types that make or research it, each as the type it counts as, a barracks rather than a flying one: an SCV
    for a structure a worker builds."""
    needs_tech_lab: bool
    """Whether its producer must have a tech lab."""
    required_techs: frozenset[Tech]
    """The techs that must stand before it starts."""
    required_upgrades: frozenset[UpgradeId]
    """The upgrades that must be done before it starts."""
    morphed_from: UnitTypeId | None
    """The type it is made from and uses up, a command center for an orbital command."""
    is_built_by_worker: bool
    """Whether an SCV builds it, away from its work from the walk there through the build to the walk back."""

    @property
    def product(self) -> UnitTypeId | UpgradeId | None:
        """What it makes or researches."""
        return self.unit_type if self.unit_type is not None else self.upgrade

    @property
    def name(self) -> str:
        """The name of what it makes or researches."""
        return "" if self.product is None else self.product.name

    @property
    def build_seconds(self) -> float:
        """How long it takes, in seconds."""
        return self.cost.time.seconds


@final
class TerranModel:
    """Every item Terran can make, from the game's data: what it costs, how long it takes, the supply it takes and
    gives, what makes it and what it needs first.

    Each Terran unit type counts as one item's, of its `equivalent_types`: the one an order makes rather than one
    morphed from another of them, and of two, the one needing fewer techs. So a flying barracks counts as a barracks, a
    sieged tank as a siege tank, and a hellbat as a hellion, which needs no armory; a bot that wants hellbats values an
    armory itself. A type its order makes as another, a rich refinery, counts as that, a refinery."""

    __slots__ = ("_counted_types", "_game_data", "_items_by_type", "_items_by_upgrade")

    def __init__(self, game_data: GameData) -> None:
        self._game_data = game_data
        self._counted_types = _counted_types_of_terran_types(game_data)
        item_rows = [
            row
            for unit_type, row in game_data.units.items()
            if self._counted_types.get(unit_type) == unit_type and _is_made_by_an_order(row)
        ]
        items_by_type = {row.id: self._unit_item(row) for row in item_rows}
        self._items_by_type: Mapping[UnitTypeId, ProductionItem] = MappingProxyType(items_by_type)
        items_by_upgrade: dict[UpgradeId, ProductionItem] = {}
        for upgrade, upgrade_row in game_data.upgrades.items():
            researchers = frozenset(self.unit_type_counted_as(researcher) for researcher in upgrade_row.researchers)
            if researchers and researchers <= items_by_type.keys():
                items_by_upgrade[upgrade] = ProductionItem(
                    unit_type=None,
                    upgrade=upgrade,
                    cost=upgrade_row.cost,
                    supply_provided=0.0,
                    producers=researchers,
                    needs_tech_lab=False,
                    required_techs=upgrade_row.tech_requirements.techs,
                    required_upgrades=upgrade_row.tech_requirements.upgrades,
                    morphed_from=None,
                    is_built_by_worker=False,
                )
        self._items_by_upgrade: Mapping[UpgradeId, ProductionItem] = MappingProxyType(items_by_upgrade)

    @property
    def game_data(self) -> GameData:
        """The game's data the items were read from."""
        return self._game_data

    @property
    def unit_items(self) -> Mapping[UnitTypeId, ProductionItem]:
        """The item making each unit type that is one."""
        return self._items_by_type

    @property
    def upgrade_items(self) -> Mapping[UpgradeId, ProductionItem]:
        """The item researching each upgrade Terran researches."""
        return self._items_by_upgrade

    @property
    def types_counted_as_items(self) -> frozenset[UnitTypeId]:
        """Every unit type that counts as an item's: the items' types, and the types that count as them."""
        counted_types = self._counted_types.items()
        return frozenset(unit_type for unit_type, counted in counted_types if counted in self._items_by_type)

    def unit_type_counted_as(self, unit_type: UnitTypeId) -> UnitTypeId:
        """The type a unit of `unit_type` counts as, an item's or one nothing makes: a barracks for a flying one, a
        hellion for a hellbat, a refinery for a rich one; `unit_type` itself for a type of another race."""
        return self._counted_types.get(unit_type, unit_type)

    def types_granting_tech(self, tech: Tech) -> frozenset[UnitTypeId]:
        """The types that grant `tech`, each as the type it counts as."""
        return frozenset(self.unit_type_counted_as(granting) for granting in self._game_data.types_granting(tech))

    def tech_lab_of(self, host: UnitTypeId) -> UnitTypeId | None:
        """The tech lab type `host` builds, or `None` if it builds none."""
        return _add_on_of(host, UnitType.AnyTechLab.type_ids, self._items_by_type)

    def reactor_of(self, host: UnitTypeId) -> UnitTypeId | None:
        """The reactor type `host` builds, or `None` if it builds none."""
        return _add_on_of(host, UnitType.AnyReactor.type_ids, self._items_by_type)

    def is_add_on(self, unit_type: UnitTypeId) -> bool:
        """Whether `unit_type` is a tech lab or a reactor."""
        return unit_type in UnitType.AnyTechLab.type_ids or unit_type in UnitType.AnyReactor.type_ids

    def add_ons_of(self, host: UnitTypeId) -> frozenset[UnitTypeId]:
        """The add-on types `host` builds: its tech lab and its reactor."""
        add_ons = (self.tech_lab_of(host), self.reactor_of(host))
        return frozenset(add_on for add_on in add_ons if add_on is not None)

    def types_morphed_from(self, unit_type: UnitTypeId) -> frozenset[UnitTypeId]:
        """The types a unit of `unit_type` morphs into."""
        return frozenset(morphed for morphed, item in self._items_by_type.items() if item.morphed_from is unit_type)

    def start_limits_by_counted_type(
        self, start_limits: Mapping[UnitTypeId | UpgradeId, int]
    ) -> dict[UnitTypeId | UpgradeId, float]:
        """`start_limits`, each unit type's under the type it counts as, the lowest of those of one type."""
        limits: dict[UnitTypeId | UpgradeId, float] = {}
        for made, limit in start_limits.items():
            counted = self.unit_type_counted_as(made) if isinstance(made, UnitTypeId) else made
            limits[counted] = min(float(limit), limits.get(counted, math.inf))
        return limits

    def items_for(
        self, *, unit_types: Iterable[UnitTypeId], upgrades: Iterable[UpgradeId]
    ) -> tuple[ProductionItem, ...]:
        """The items a plan valuing `unit_types` and `upgrades` needs: those, what makes each, what each needs first, a
        tech lab where one is needed, a reactor for a producer of units that need none, and the economy, workers, supply
        depots, command centers, orbital commands and refineries. In the order the game's data lists the unit types,
        then the upgrades.

        Raises `ValueError` for a unit type or an upgrade Terran does not make.
        """
        wanted_types = {self._item_type_of(unit_type) for unit_type in unit_types}
        wanted_types.update(
            (
                UnitTypeId.SCV,
                UnitTypeId.SUPPLY_DEPOT,
                UnitTypeId.COMMAND_CENTER,
                UnitTypeId.ORBITAL_COMMAND,
                UnitTypeId.REFINERY,
            )
        )
        wanted_upgrades: set[UpgradeId] = set()
        for upgrade in upgrades:
            if upgrade not in self._items_by_upgrade:
                raise ValueError(f"the planner cannot research {upgrade.name} for Terran")
            wanted_upgrades.add(upgrade)
        to_visit = [self._items_by_type[unit_type] for unit_type in sorted(wanted_types)]
        to_visit += [self._items_by_upgrade[upgrade] for upgrade in sorted(wanted_upgrades)]
        while to_visit:
            for needed in self._needs_of(to_visit.pop(), wanted_types):
                if needed.unit_type is not None and needed.unit_type not in wanted_types:
                    wanted_types.add(needed.unit_type)
                    to_visit.append(needed)
                elif needed.upgrade is not None and needed.upgrade not in wanted_upgrades:
                    wanted_upgrades.add(needed.upgrade)
                    to_visit.append(needed)
        return tuple(item for unit_type, item in self._items_by_type.items() if unit_type in wanted_types) + tuple(
            item for upgrade, item in self._items_by_upgrade.items() if upgrade in wanted_upgrades
        )

    def _item_type_of(self, unit_type: UnitTypeId) -> UnitTypeId:
        """The type `unit_type` counts as, raising `ValueError` unless it is an item's."""
        counted = self.unit_type_counted_as(unit_type)
        if counted not in self._items_by_type:
            raise ValueError(f"the planner cannot make {unit_type.name} for Terran")
        return counted

    def _needs_of(self, item: ProductionItem, wanted_types: set[UnitTypeId]) -> list[ProductionItem]:
        """The items `item` cannot be made without, beside `wanted_types`: a producer, the cheapest of its producers if
        none is wanted; what it morphs from; the type each tech it needs is named after; its producers' tech lab if it
        needs one, or their reactor for a unit that needs none; and the upgrades it needs."""
        producers = item.producers & wanted_types or {
            min(sorted(item.producers), key=lambda producer: self._game_data.units[producer].total_cost.minerals)
        }
        needed_types = set(producers)
        if item.morphed_from is not None:
            needed_types.add(item.morphed_from)
        needed_types.update(self.unit_type_counted_as(tech.base_type) for tech in item.required_techs)
        add_on_of = self.tech_lab_of if item.needs_tech_lab else self.reactor_of
        if item.unit_type is not None and not _is_structure(self._game_data.units[item.unit_type]):
            needed_types.update(add_on for producer in producers if (add_on := add_on_of(producer)) is not None)
        needed = [
            self._items_by_type[needed_type]
            for needed_type in sorted(needed_types)
            if needed_type in self._items_by_type
        ]
        return needed + [self._items_by_upgrade[upgrade] for upgrade in sorted(item.required_upgrades)]

    def _unit_item(self, row: UnitTypeData) -> ProductionItem:
        """The item making the unit type of `row`."""
        producers = frozenset(self.unit_type_counted_as(producer) for producer in row.producers)
        morphed_from = None if row.morphed_from is None else self.unit_type_counted_as(row.morphed_from)
        provided_before = 0.0 if morphed_from is None else self._game_data.units[morphed_from].supply_provided
        return ProductionItem(
            unit_type=row.id,
            upgrade=None,
            cost=Cost(row.cost.minerals, row.cost.vespene, max(row.cost.supply, 0.0), row.build_time),
            supply_provided=row.supply_provided - provided_before,
            producers=producers,
            needs_tech_lab=row.tech_requirements.needs_tech_lab,
            required_techs=row.tech_requirements.techs,
            required_upgrades=row.tech_requirements.upgrades,
            morphed_from=morphed_from,
            is_built_by_worker=UnitTypeId.SCV in producers,
        )


def _is_structure(row: UnitTypeData) -> bool:
    """Whether the unit type of `row` is a structure."""
    return row.id in UnitType.Structure.type_ids


def _is_made_by_an_order(row: UnitTypeData) -> bool:
    """Whether an order that costs something makes the unit type of `row`: neither a MULE nor an auto-turret."""
    return bool(row.producers) and not row.cost.is_free


def _counted_types_of_terran_types(game_data: GameData) -> dict[UnitTypeId, UnitTypeId]:
    """The type each Terran unit type counts as: of the `equivalent_types` of what its order makes, the one an order
    makes rather than one morphed from another of them, and of two, the one needing fewer techs."""
    rows = {unit_type: row for unit_type, row in game_data.units.items() if row.race is Race.TERRAN}
    counted_types: dict[UnitTypeId, UnitTypeId] = {}
    for unit_type, row in rows.items():
        made = _made_by_its_order(game_data, row)
        if made not in rows:
            made = unit_type
        equivalents = {equivalent for equivalent in rows[made].equivalent_types.type_ids if equivalent in rows}
        made_first = [equivalent for equivalent in equivalents if rows[equivalent].morphed_from not in equivalents]
        counted_types[unit_type] = min(
            made_first or [made], key=lambda equivalent: (len(rows[equivalent].tech_requirements.techs), equivalent)
        )
    return counted_types


def _made_by_its_order(game_data: GameData, row: UnitTypeData) -> UnitTypeId:
    """The type the order that makes the unit type of `row` makes: a refinery for a rich one, since the geyser
    and not the order makes it rich; the type itself where an order makes it, or nothing does."""
    ability = None if row.creation_ability is None else game_data.abilities.get(row.creation_ability)
    if ability is not None:
        for producer in sorted(row.producers):
            made = ability.products.get(producer)
            if isinstance(made, UnitTypeId) and made != row.id and made in game_data.units:
                return made

    return row.id


def _add_on_of(
    host: UnitTypeId, add_on_types: frozenset[UnitTypeId], items: Mapping[UnitTypeId, ProductionItem]
) -> UnitTypeId | None:
    """The add-on of `add_on_types` that `host` builds, or `None`."""
    for add_on_type in sorted(add_on_types):
        item = items.get(add_on_type)
        if item is not None and host in item.producers:
            return add_on_type

    return None
