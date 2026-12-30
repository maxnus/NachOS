"""What Terran can make, read from the game's data, and Terran's rules on top."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, final

from sc2nachos.extensions.planner._production_kind import ProductionKind
from sc2nachos.gamedata import Cost, Resources, Tech
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.match import Race
from sc2nachos.units import UnitType

if TYPE_CHECKING:
    from sc2nachos.gamedata import GameData, UnitTypeData


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ProductionItem:
    """Something the planner can start: a unit, a structure, a townhall's morph, an add-on or an upgrade."""

    product: UnitTypeId | UpgradeId
    """What it makes: the unit type, or the upgrade it researches."""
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
    """Whether a worker builds it, away from its work from the walk there through the build to the walk back."""

    @property
    def unit_type(self) -> UnitTypeId | None:
        """The unit type it makes, or `None` for an upgrade."""
        return self.product if isinstance(self.product, UnitTypeId) else None

    @property
    def upgrade(self) -> UpgradeId | None:
        """The upgrade it researches, or `None` for a unit type."""
        return self.product if isinstance(self.product, UpgradeId) else None

    @property
    def name(self) -> str:
        """The name of what it makes or researches."""
        return self.product.name

    @property
    def kind(self) -> ProductionKind:
        """How it is made: researched, built by a worker, built by its host as an add-on, morphed into, or
        trained."""
        if isinstance(self.product, UpgradeId):
            return ProductionKind.RESEARCH
        if self.is_built_by_worker:
            return ProductionKind.BUILD
        if self.product in UnitType.AnyAddOn.type_ids:
            return ProductionKind.ADD_ON
        if self.morphed_from is not None:
            return ProductionKind.MORPH
        return ProductionKind.TRAIN

    @property
    def build_seconds(self) -> float:
        """How long it takes, in seconds."""
        return self.cost.time.seconds

    @property
    def cancel_refund(self) -> Resources:
        """The minerals and vespene the game gives back for one cancelled before it is done, whatever its progress: all
        of a train or a research, and three quarters, rounded up, of a structure, an add-on or a morph (in game)."""
        if self.kind in (ProductionKind.TRAIN, ProductionKind.RESEARCH):
            return self.cost.resources

        return Resources(math.ceil(0.75 * self.cost.minerals), math.ceil(0.75 * self.cost.vespene))


@final
class TerranModel:
    """Every item Terran can make, from the game's data: what it costs, how long it takes, the supply it takes and
    gives, what makes it and what it needs first.

    The forms of one unit, its `equivalent_types`, count as one type: the form an order makes. Of two forms an
    order makes, it is the one that needs fewer techs. So a flying barracks counts as a barracks, a sieged tank as a
    siege tank, and a hellbat as a hellion, which needs no armory; a bot that wants hellbats values an armory itself.
    A rich refinery counts as a refinery, which is what its order makes."""

    __slots__ = ("_counted_type_by_type", "_game_data", "_unit_items", "_upgrade_items")

    def __init__(self, game_data: GameData) -> None:
        self._game_data = game_data
        self._counted_type_by_type = _game_data_to_counted_type_by_type(game_data)
        item_rows = [
            row
            for unit_type, row in game_data.units.items()
            if self._counted_type_by_type.get(unit_type) is unit_type and _is_made_by_an_order(row)
        ]
        unit_items = {row.id: self._unit_item(row) for row in item_rows}
        self._unit_items: Mapping[UnitTypeId, ProductionItem] = MappingProxyType(unit_items)
        upgrade_items: dict[UpgradeId, ProductionItem] = {}
        for upgrade, upgrade_row in game_data.upgrades.items():
            researchers = frozenset(self.unit_type_counted_as(researcher) for researcher in upgrade_row.researchers)
            if researchers and researchers <= unit_items.keys():
                upgrade_items[upgrade] = ProductionItem(
                    product=upgrade,
                    cost=upgrade_row.cost,
                    supply_provided=0.0,
                    producers=researchers,
                    needs_tech_lab=False,
                    required_techs=upgrade_row.tech_requirements.techs,
                    required_upgrades=upgrade_row.tech_requirements.upgrades,
                    morphed_from=None,
                    is_built_by_worker=False,
                )
        self._upgrade_items: Mapping[UpgradeId, ProductionItem] = MappingProxyType(upgrade_items)

    @property
    def game_data(self) -> GameData:
        """The game's data the items were read from."""
        return self._game_data

    @property
    def unit_items(self) -> Mapping[UnitTypeId, ProductionItem]:
        """The item making each unit type that is one."""
        return self._unit_items

    @property
    def upgrade_items(self) -> Mapping[UpgradeId, ProductionItem]:
        """The item researching each upgrade Terran researches."""
        return self._upgrade_items

    @property
    def producer_type_sets(self) -> tuple[frozenset[UnitTypeId], ...]:
        """The sets of structure types that make the same things, each the largest of its kind: the townhalls, from
        any of which an SCV comes, and not the command center that alone morphs into an orbital command."""
        items = (*self._unit_items.values(), *self._upgrade_items.values())
        every_set = {item.producers for item in items if not item.is_built_by_worker}
        largest_sets = (producers for producers in every_set if not any(producers < other for other in every_set))
        return tuple(sorted(largest_sets, key=sorted))

    def item_making(self, product: UnitTypeId | UpgradeId) -> ProductionItem:
        """The item that makes `product`, a unit type, or researches it, an upgrade. Raises `ValueError` for one
        Terran neither makes nor researches."""
        is_unit_type = isinstance(product, UnitTypeId)
        item = self._unit_items.get(product) if is_unit_type else self._upgrade_items.get(product)
        if item is None:
            raise ValueError(f"Terran neither makes nor researches {product.name}")

        return item

    @property
    def types_counted_as_items(self) -> frozenset[UnitTypeId]:
        """Every unit type that counts as an item's: the items' types, and the types that count as them."""
        counted_types = self._counted_type_by_type.items()
        return frozenset(unit_type for unit_type, counted in counted_types if counted in self._unit_items)

    def unit_type_counted_as(self, unit_type: UnitTypeId) -> UnitTypeId:
        """The type a unit of `unit_type` counts as, an item's or one nothing makes: a barracks for a flying one, a
        hellion for a hellbat, a refinery for a rich one; `unit_type` itself for a type of another race."""
        return self._counted_type_by_type.get(unit_type, unit_type)

    def types_granting_tech(self, tech: Tech) -> frozenset[UnitTypeId]:
        """The types that grant `tech`, each as the type it counts as."""
        return frozenset(self.unit_type_counted_as(granting) for granting in self._game_data.types_granting(tech))

    def tech_lab_of(self, host_type: UnitTypeId) -> UnitTypeId | None:
        """The tech lab type `host_type` builds, or `None` if it builds none."""
        return self._add_on_of(host_type, UnitType.AnyTechLab.type_ids)

    def reactor_of(self, host_type: UnitTypeId) -> UnitTypeId | None:
        """The reactor type `host_type` builds, or `None` if it builds none."""
        return self._add_on_of(host_type, UnitType.AnyReactor.type_ids)

    def add_ons_of(self, host_type: UnitTypeId) -> frozenset[UnitTypeId]:
        """The add-on types `host_type` builds: its tech lab and its reactor."""
        add_ons = (self.tech_lab_of(host_type), self.reactor_of(host_type))
        return frozenset(add_on for add_on in add_ons if add_on is not None)

    def _add_on_of(self, host_type: UnitTypeId, add_on_types: frozenset[UnitTypeId]) -> UnitTypeId | None:
        """The add-on of `add_on_types` that `host_type` builds, or `None`."""
        for add_on_type in sorted(add_on_types):
            item = self._unit_items.get(add_on_type)
            if item is not None and host_type in item.producers:
                return add_on_type

        return None

    def types_morphed_from(self, unit_type: UnitTypeId) -> frozenset[UnitTypeId]:
        """The types a unit of `unit_type` morphs into."""
        return frozenset(morphed for morphed, item in self._unit_items.items() if item.morphed_from is unit_type)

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
            if upgrade not in self._upgrade_items:
                raise ValueError(f"the planner cannot research {upgrade.name} for Terran")
            wanted_upgrades.add(upgrade)
        to_visit = [self._unit_items[unit_type] for unit_type in sorted(wanted_types)]
        to_visit += [self._upgrade_items[upgrade] for upgrade in sorted(wanted_upgrades)]
        while to_visit:
            for needed in self._needs_of(to_visit.pop(), wanted_types):
                if needed.unit_type is not None and needed.unit_type not in wanted_types:
                    wanted_types.add(needed.unit_type)
                    to_visit.append(needed)
                elif needed.upgrade is not None and needed.upgrade not in wanted_upgrades:
                    wanted_upgrades.add(needed.upgrade)
                    to_visit.append(needed)
        return tuple(item for unit_type, item in self._unit_items.items() if unit_type in wanted_types) + tuple(
            item for upgrade, item in self._upgrade_items.items() if upgrade in wanted_upgrades
        )

    def _item_type_of(self, unit_type: UnitTypeId) -> UnitTypeId:
        """The type `unit_type` counts as, raising `ValueError` unless it is an item's."""
        counted = self.unit_type_counted_as(unit_type)
        if counted not in self._unit_items:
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
        if item.unit_type is not None and item.unit_type not in UnitType.Structure.type_ids:
            needed_types.update(add_on for producer in producers if (add_on := add_on_of(producer)) is not None)
        needed = [
            self._unit_items[needed_type] for needed_type in sorted(needed_types) if needed_type in self._unit_items
        ]
        return needed + [self._upgrade_items[upgrade] for upgrade in sorted(item.required_upgrades)]

    def _unit_item(self, row: UnitTypeData) -> ProductionItem:
        """The item making the unit type of `row`."""
        producers = frozenset(self.unit_type_counted_as(producer) for producer in row.producers)
        morphed_from = None if row.morphed_from is None else self.unit_type_counted_as(row.morphed_from)
        provided_before = 0.0 if morphed_from is None else self._game_data.units[morphed_from].supply_provided
        return ProductionItem(
            product=row.id,
            cost=Cost(row.cost.minerals, row.cost.vespene, max(row.cost.supply, 0.0), row.build_time),
            supply_provided=row.supply_provided - provided_before,
            producers=producers,
            needs_tech_lab=row.tech_requirements.needs_tech_lab,
            required_techs=row.tech_requirements.techs,
            required_upgrades=row.tech_requirements.upgrades,
            morphed_from=morphed_from,
            is_built_by_worker=UnitTypeId.SCV in producers,
        )


def _is_made_by_an_order(row: UnitTypeData) -> bool:
    """Whether an order that costs something makes the unit type of `row`: neither a MULE nor an auto-turret."""
    return bool(row.producers) and not row.cost.is_free


def _game_data_to_counted_type_by_type(game_data: GameData) -> dict[UnitTypeId, UnitTypeId]:
    """The type each Terran unit type counts as: of the `equivalent_types` of what its order makes, the one an order
    makes rather than one morphed from another of them, and of two, the one needing fewer techs."""
    rows = {unit_type: row for unit_type, row in game_data.units.items() if row.race is Race.TERRAN}
    counted_type_by_type: dict[UnitTypeId, UnitTypeId] = {}
    for unit_type, row in rows.items():
        made = _unit_type_data_to_type_its_order_makes(game_data, row)
        if made not in rows:
            made = unit_type
        equivalents = {equivalent for equivalent in rows[made].equivalent_types.type_ids if equivalent in rows}
        made_first = [equivalent for equivalent in equivalents if rows[equivalent].morphed_from not in equivalents]
        counted_type_by_type[unit_type] = min(
            made_first or [made], key=lambda equivalent: (len(rows[equivalent].tech_requirements.techs), equivalent)
        )
    return counted_type_by_type


def _unit_type_data_to_type_its_order_makes(game_data: GameData, row: UnitTypeData) -> UnitTypeId:
    """The type the order that makes the unit type of `row` makes: a refinery for a rich one, since the geyser
    and not the order makes it rich; the type itself where an order makes it, or nothing does."""
    ability = None if row.creation_ability is None else game_data.abilities.get(row.creation_ability)
    if ability is not None:
        for producer in sorted(row.producers):
            made = ability.products.get(producer)
            if isinstance(made, UnitTypeId) and made is not row.id and made in game_data.units:
                return made

    return row.id
