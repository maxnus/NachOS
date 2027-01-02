"""What the game says about an ability."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, Self, final

from s2clientprotocol import data_pb2

from sc2nachos._shared.readable_int_enum import ReadableIntEnum
from sc2nachos.gamedata._cost import Cost
from sc2nachos.gamedata._sent_as import SENT_UNCHANGED, SentAs
from sc2nachos.gamedata._techtree._overrides import (
    ABILITIES_JOINING_OTHER_COMMANDS,
    ABILITIES_PLACING_AT_THE_TARGET,
    ABILITIES_SENT_AS_ANOTHER,
    COST_OVERRIDES,
    KEEPS_ORDERS_ABILITIES,
    KEEPS_ORDERS_BY_TYPE,
    MULTI_UNIT_ABILITIES,
)
from sc2nachos.ids import AbilityId, UnitTypeId, UpgradeId

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sc2nachos.gamedata._techtree import TechTree
    from sc2nachos.gamedata._upgrade_data import UpgradeData


class TargetType(ReadableIntEnum):
    """What an ability must be aimed at."""

    # The game names this value `None`, which is not a valid attribute name, so it is read off the descriptor.
    NOTHING = data_pb2.AbilityData.Target.Value("None")
    POINT = data_pb2.AbilityData.Target.Point
    UNIT = data_pb2.AbilityData.Target.Unit
    POINT_OR_UNIT = data_pb2.AbilityData.Target.PointOrUnit
    POINT_OR_NOTHING = data_pb2.AbilityData.Target.PointOrNone


class CommandBehavior(Enum):
    """What a command of an ability does to the unit's orders (tool `sweep_orders`)."""

    REPLACES = "replaces"
    """Drops the unit's orders and runs instead: a move, an attack, a worker's build."""
    QUEUES = "queues"
    """Goes behind whatever the structure is making, queued or not: a train or a research."""
    NEEDS_IDLE = "needs idle"
    """A structure accepts it only while making nothing, and otherwise answers `NOT_SUPPORTED`: an add-on, a morph, a
    lift."""
    KEEPS_ORDERS = "keeps orders"
    """Runs without disturbing the unit's orders, so it competes with nothing: stim, both halves of a toggle and the
    rest of `KEEPS_ORDERS_ABILITIES`, plus every ability that makes nothing and is offered only to types that hold no
    order of their own — a structure's own rally, load, cancel and energy casts. Given to a producer, each of those
    leaves what it is making at its current progress (in game). `CANCEL` is not one of them: a ghost and an
    infestor are offered it too, and it takes them off what they are channeling."""


# The behaviors by type of an ability whose performers all share one.
_NO_BEHAVIORS: Mapping[UnitTypeId, CommandBehavior] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class CommandBehaviors:
    """What a command of one ability does to a unit's orders: its own behavior, and each unit type's where that
    differs."""

    own: CommandBehavior = CommandBehavior.REPLACES
    by_type: Mapping[UnitTypeId, CommandBehavior] = field(default_factory=lambda: _NO_BEHAVIORS)


def command_behaviors(
    tech_tree: TechTree, structures: frozenset[UnitTypeId], non_structures: frozenset[UnitTypeId]
) -> Mapping[AbilityId, CommandBehaviors]:
    """The command behaviors of each ability that does not simply replace every unit's orders, judged for each unit type
    that carries it out: an ability several types perform does to each what that type's own does.

    In order of precedence, an ability keeps the orders of the types `KEEPS_ORDERS_BY_TYPE` names for it, and of every
    type where it is in `KEEPS_ORDERS_ABILITIES`. An ability that makes something queues on a structure making a unit
    or a research, and needs the structure idle where it makes a structure: a morph, an add-on, a lift. An ability
    that makes nothing keeps the orders of a type that holds none of its own: a structure, an egg, a cocoon. Anything
    else replaces a unit's orders. An ability's own behavior is the one the types carrying it out share, or `REPLACES`
    where they differ; a type it is not offered to takes that.

    `structures` and `non_structures` are the types the tables say are and are not structures. They tell a barracks
    training a marine from a larva morphing into one, and a sieged tank from a bunker.
    """
    order_holders = _unit_types_holding_orders(tech_tree, non_structures)
    behaviors: dict[AbilityId, CommandBehaviors] = {}
    for ability in tech_tree.abilities.keys() | KEEPS_ORDERS_ABILITIES | KEEPS_ORDERS_BY_TYPE.keys():
        products_by_maker = tech_tree.ability(ability).products
        carried_out_by = _performers_of(ability, tech_tree) | products_by_maker.keys()
        behavior_by_type = {
            unit_type: _behavior(ability, unit_type, products_by_maker.get(unit_type), structures, order_holders)
            for unit_type in carried_out_by | KEEPS_ORDERS_BY_TYPE.get(ability, frozenset())
        }
        shared_behaviors = {behavior_by_type[unit_type] for unit_type in carried_out_by}
        own = shared_behaviors.pop() if len(shared_behaviors) == 1 else CommandBehavior.REPLACES
        by_type = {unit_type: kind for unit_type, kind in behavior_by_type.items() if kind is not own}
        if own is not CommandBehavior.REPLACES or by_type:
            behaviors[ability] = CommandBehaviors(own, MappingProxyType(by_type))
    return behaviors


def _behavior(
    ability: AbilityId,
    unit_type: UnitTypeId,
    product: UnitTypeId | UpgradeId | None,
    structures: frozenset[UnitTypeId],
    holders: frozenset[UnitTypeId],
) -> CommandBehavior:
    """What `ability` does to the orders of a unit of `unit_type`, which makes `product` by it."""
    if unit_type in KEEPS_ORDERS_BY_TYPE.get(ability, ()) or ability in KEEPS_ORDERS_ABILITIES:
        return CommandBehavior.KEEPS_ORDERS
    if product is not None:
        if unit_type not in structures:
            # A worker's build, a larva's train, a unit's own morph.
            return CommandBehavior.REPLACES
        makes_structure = isinstance(product, UnitTypeId) and product in structures
        return CommandBehavior.NEEDS_IDLE if makes_structure else CommandBehavior.QUEUES
    return CommandBehavior.REPLACES if unit_type in holders else CommandBehavior.KEEPS_ORDERS


# The behaviors of an ability that replaces every unit's orders.
_REPLACES = CommandBehaviors()


def _performers_of(ability: AbilityId, tech_tree: TechTree) -> frozenset[UnitTypeId]:
    """The unit types offered `ability`. The off half of a toggle is offered only once its on half has taken (in
    game), so the tables offer it to nobody, and it takes its on half's."""
    if (offered_to := tech_tree.ability(ability).performers) or not ability.name.endswith("_OFF"):
        return offered_to
    on_half = AbilityId.__members__.get(f"{ability.name.removesuffix('_OFF')}_ON")
    return tech_tree.ability(on_half).performers if on_half is not None else frozenset()


# The cost of an ability that makes nothing.
_FREE = Cost(0, 0)


def ability_costs(
    step_costs: Mapping[UnitTypeId, Cost],
    upgrades: Mapping[UpgradeId, UpgradeData],
    tech_tree: TechTree,
) -> Mapping[AbilityId, Cost]:
    """The cost of a command of each ability, supply included: the cost of the step that makes its product, of
    `step_costs`, or the upgrade's cost, time included: an orbital command 150 and 560 steps, a siege nothing. An
    ability several types perform costs what each makes costs, which is one cost for every ability there is: a lift
    nothing, a tech lab 50/25 and 400 steps. `COST_OVERRIDES` gives the few whose product does not say.
    """
    costs: dict[AbilityId, Cost] = {}
    for ability, in_tree in tech_tree.abilities.items():
        product_costs = {_cost_of_making(product, step_costs, upgrades) for product in in_tree.products.values()}
        if len(product_costs) == 1 and (product_cost := product_costs.pop()) is not None:
            costs[ability] = product_cost
    costs.update(COST_OVERRIDES)
    return costs


def cancel_abilities(
    tech_tree: TechTree, behaviors: Mapping[AbilityId, CommandBehaviors]
) -> Mapping[AbilityId, AbilityId]:
    """The ability that cancels each ability on a structure carrying it out, for those that have one.

    A train or a research is cancelled by `CANCEL_LAST`, provided every type offered the ability keeps a queue,
    which is to say is offered that cancel: a warp gate keeps none (in game). A morph, an add-on and arming a nuke take
    the cancel they were seen offered (tool `sweep_tech_tree`), `CANCEL` for every one of them.
    """
    keeps_a_queue = tech_tree.ability(AbilityId.CANCEL_LAST).performers
    cancels_by_ability = {
        ability: in_tree.cancelled_by
        for ability, in_tree in tech_tree.abilities.items()
        if in_tree.cancelled_by is not None
    }
    for ability, behavior in behaviors.items():
        offered_to = tech_tree.ability(ability).performers
        if behavior.own is CommandBehavior.QUEUES and offered_to and offered_to <= keeps_a_queue:
            cancels_by_ability[ability] = AbilityId.CANCEL_LAST
    return cancels_by_ability


def _cost_of_making(
    product: UnitTypeId | UpgradeId, step_costs: Mapping[UnitTypeId, Cost], upgrades: Mapping[UpgradeId, UpgradeData]
) -> Cost | None:
    """The cost of making `product`: an upgrade's cost, or the cost of the step that makes a unit type. `None` where it
    has no row."""
    if isinstance(product, UpgradeId):
        upgrade = upgrades.get(product)
        return None if upgrade is None else upgrade.cost
    return step_costs.get(product)


def _unit_types_holding_orders(tech_tree: TechTree, non_structures: frozenset[UnitTypeId]) -> frozenset[UnitTypeId]:
    """The unit types that hold an order of their own, which a command can take them off: those the game offers a
    move, and a unit offered an attack, a stop or a hold even where it cannot move, such as a sieged tank or a burrowed
    lurker. A structure, an egg and a cocoon hold none. A flying structure is offered a move under its flying type."""
    offered_a_move = tech_tree.ability(AbilityId.MOVE).performers
    offered_an_attack_stop_or_hold = frozenset().union(
        *(
            tech_tree.ability(ability).performers
            for ability in (AbilityId.ATTACK, AbilityId.STOP, AbilityId.HOLD_POSITION)
        )
    )
    return offered_a_move | (offered_an_attack_stop_or_hold & non_structures)


@final
@dataclass(frozen=True, slots=True)
class AbilityData:
    """One ability: what the game's table says about it, and what a command of it takes."""

    id: AbilityId
    """The ability described."""
    target_type: TargetType
    """What a command of it must be aimed at."""
    cast_range: float
    """Its range, or zero if it has none of its own."""
    footprint_radius: float | None
    """The radius around the commanded point that must be clear, or `None` if nothing is placed: half a structure's
    width, and for an add-on the reach past the far side of the structure it attaches to."""
    needs_placement: bool
    """Whether a command of it places a structure."""
    allows_autocast: bool
    """Whether it can be set to autocast, for some type that carries it out. An unburrow can for a roach and not for a
    drone (in game), and the switch takes effect only under each type's own game id, not `UNBURROW`'s."""
    performers: frozenset[UnitTypeId]
    """The unit types offered it. An ability several types perform is offered to each under its one id, though the
    game offers each type its own. The off half of a toggle, offered only once its on half has taken, has its on half's.
    Empty for an ability the sweep never saw offered: `GATEWAY_MORPH_WARP_GATE`, which the game orders every gateway to
    carry out once the research is done, and offers a gateway turned back from a warp gate (in game);
    `CREEP_TUMOR_BURROW`, which every creep tumor carries out by itself once finished (in game); `MORPH_ARCHON`, which
    two templar carry out together; and `CARRIER_BUILD_INTERCEPTORS`."""
    products: Mapping[UnitTypeId, UnitTypeId | UpgradeId] = field(hash=False)
    """The unit type it makes, or the upgrade it researches, by the unit type that carries it out: `LIFT`
    makes a flying barracks of a barracks and a flying starport of a starport. Empty for an ability that makes
    nothing."""
    cost: Cost
    """What a command of it charges. For a morph that is the difference from the source type: 150 for an orbital
    command, not the 550 its row holds as everything spent to reach it. Supply is charged as the product starts, less
    what the unit used up gives back: 1 for a marine, -1 for a spawning pool, 0 for a baneling. Its time is the build
    time the tables give what it makes, the source's taken off: 560 steps for an orbital command, none for a siege, and
    a warp-in's that of its unit's train at a gateway, not how long the warp-in takes. An ability several types perform
    costs the same for each. An ability that makes nothing costs nothing."""
    multi_unit: bool
    """Whether every unit one action names carries it out, so that `Units.command` gives it to several in one
    action: a move, an attack, a burrow, a lift, a marine's stim, a toggle, a tank's siege or an unload (tool
    `sweep_orders`). Any other ability one unit of an action carries out, and `command` gives it to each unit in an
    action of its own: what costs minerals or vespene, a build, an add-on, a train, a research or a morph (in game);
    every spell but a toggle; a landing, a load or a liberator's siege; and an ability no one has seen a group carry
    out. Commands of it given apart may go out as one action too, as `joins_other_commands` says."""
    joins_other_commands: bool
    """Whether commands of it given apart in one turn go out as one action where they are aimed at the same unit, or
    at the same point as the game keeps it, and queued alike, as one command to all their units would: every ability
    that is `multi_unit` but an archon's merge, which merges the two templar each of its commands names, and a
    load-all, which one action naming two command centers was seen to carry out for one of them (tool
    `sweep_orders`)."""
    cancelled_by: AbilityId | None
    """The ability that cancels this one on a structure carrying it out. For a train or a research it is
    `CANCEL_LAST`, which takes the last item off a barracks, an engineering bay and a command center alike (in
    game). For a morph, an add-on and arming a nuke it is `CANCEL`, since those answer `CANCEL_LAST`
    with `ERROR` (tool `sweep_tech_tree`). `None` for everything else, a warp-in and a build among them: a warp gate
    keeps no queue, and a structure under construction is cancelled on itself with `CANCEL`."""
    command_behavior: CommandBehavior
    """What a command of it does to the unit's orders: the behavior the types carrying it out share, or `REPLACES`
    where they differ; `command_behavior_for` gives each unit type's."""
    sent_as: Mapping[UnitTypeId, SentAs] = field(hash=False)
    """The game's ability it goes out as for each unit type named, and what that is aimed at; any other type is sent
    the ability itself. `UNLOAD` goes out to a medivac as its unload at a point aimed at the medivac, and `STIM` to a
    marine and to a marauder as that type's own, since one action naming both types would cost each unit two stims (in
    game). A custom id names every type it can be given to: `SIEGE` a tank's siege mode and an observer's surveillance
    mode, aimed at nothing. Empty for most abilities."""
    _behaviors_by_performer: Mapping[UnitTypeId, CommandBehavior] = field(repr=False, compare=False)

    @property
    def is_research(self) -> bool:
        """Whether it researches an upgrade."""
        return any(isinstance(product, UpgradeId) for product in self.products.values())

    @property
    def places_at_target(self) -> bool:
        """Whether, aimed at a point or a unit, it puts a structure or a unit there, where only one fits: a build, an
        add-on, a creep tumor, a landing, a rooting or a warp-in."""
        return self.needs_placement or self.id in ABILITIES_PLACING_AT_THE_TARGET

    def command_behavior_for(self, unit_type: UnitTypeId) -> CommandBehavior:
        """What a command of it does to the orders of a unit of `unit_type`: what that type's own does, as a
        ghost's hold fire keeps its orders and a burrowed lurker's takes it off its attack, and keeping the orders of
        the types `KEEPS_ORDERS_BY_TYPE` names for it, such as a barracks given a smart (in game)."""
        return self._behaviors_by_performer.get(unit_type, self.command_behavior)

    @classmethod
    def _from_proto(
        cls,
        data: data_pb2.AbilityData,
        tech_tree: TechTree,
        behaviors: Mapping[AbilityId, CommandBehaviors],
        costs: Mapping[AbilityId, Cost],
        cancels: Mapping[AbilityId, AbilityId],
    ) -> Self:
        """Read one ability from the game's table, with what `tech_tree`, `behaviors`, `costs` and `cancels` say about
        it."""
        ability = AbilityId(data.ability_id)
        behavior = behaviors.get(ability, _REPLACES)
        return cls(
            id=ability,
            target_type=TargetType(data.target),
            cast_range=data.cast_range,
            footprint_radius=data.footprint_radius if data.HasField("footprint_radius") else None,
            needs_placement=data.is_building,
            allows_autocast=data.allow_autocast,
            performers=_performers_including_sent_as(ability, tech_tree),
            products=tech_tree.ability(ability).products,
            cost=costs.get(ability, _FREE),
            multi_unit=ability in MULTI_UNIT_ABILITIES,
            joins_other_commands=ability in ABILITIES_JOINING_OTHER_COMMANDS,
            cancelled_by=cancels.get(ability),
            command_behavior=behavior.own,
            sent_as=ABILITIES_SENT_AS_ANOTHER.get(ability, SENT_UNCHANGED),
            _behaviors_by_performer=behavior.by_type,
        )

    @classmethod
    def _custom(
        cls,
        ability: AbilityId,
        tech_tree: TechTree,
        behaviors: Mapping[AbilityId, CommandBehaviors],
        costs: Mapping[AbilityId, Cost],
        cancels: Mapping[AbilityId, AbilityId],
    ) -> Self:
        """The custom ability `ability`, sent as `ABILITIES_SENT_AS_ANOTHER` names for each type, with what
        `tech_tree`, `behaviors`, `costs` and `cancels` say about it. It takes no target and has no range."""
        sent_as = ABILITIES_SENT_AS_ANOTHER[ability]
        behavior = behaviors.get(ability, _REPLACES)
        return cls(
            id=ability,
            target_type=TargetType.NOTHING,
            cast_range=0.0,
            footprint_radius=None,
            needs_placement=False,
            allows_autocast=False,
            performers=_performers_including_sent_as(ability, tech_tree),
            products=tech_tree.ability(ability).products,
            cost=costs.get(ability, _FREE),
            multi_unit=ability in MULTI_UNIT_ABILITIES,
            joins_other_commands=ability in ABILITIES_JOINING_OTHER_COMMANDS,
            cancelled_by=cancels.get(ability),
            command_behavior=behavior.own,
            sent_as=sent_as,
            _behaviors_by_performer=behavior.by_type,
        )


def _performers_including_sent_as(ability: AbilityId, tech_tree: TechTree) -> frozenset[UnitTypeId]:
    """The unit types offered `ability`, the off half of a toggle taking its on half's as `_performers_of` does, and
    those offered the ability it goes out to them as: a medivac is offered the unload at a point that `UNLOAD` goes
    out to it as."""
    offered_to = _performers_of(ability, tech_tree)
    sent_as_by_type = ABILITIES_SENT_AS_ANOTHER.get(ability, SENT_UNCHANGED)
    return offered_to | {
        unit_type
        for unit_type, type_sent_as in sent_as_by_type.items()
        if (sent_ability := AbilityId.get(type_sent_as.ability)) is not None
        and unit_type in tech_tree.ability(sent_ability).performers
    }
