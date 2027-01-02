"""One of this player's own units."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from sc2nachos.gamedata._footprints import ADD_ON_OFFSET
from sc2nachos.gamedata._unit_type import UnitType
from sc2nachos.gametime import GameTime
from sc2nachos.geometry import Point
from sc2nachos.ids import AbilityId
from sc2nachos.units._snapshot import _Snapshot
from sc2nachos.units._unit import Unit
from sc2nachos.units._values import Order, Passenger, RallyTarget

if TYPE_CHECKING:
    from collections.abc import Collection

    from s2clientprotocol import raw_pb2

    from sc2nachos.commands import Command
    from sc2nachos.geometry import PointLike
    from sc2nachos.ids import UnitTypeId, UpgradeId


class OwnUnit[K: UnitType.AnyType](Unit[K]):
    """One of this player's units. It also reads what the game reports only to a unit's owner.

    A unit changes between `Unit` and `OwnUnit` in place when it changes sides, as under a neural parasite.
    """

    __slots__ = ()

    def command(
        self,
        ability: AbilityId,
        *,
        target: PointLike | Unit[Any] | None = None,
        queued: bool = False,
        force: bool = False,
    ) -> Command:
        """Command the unit to use `ability`, aimed at a point, a unit or nothing, and return the `Command`, as
        `Units.command` commands several: `unit.command(AbilityId.MOVE, target=point)` is
        `Units([unit]).command(AbilityId.MOVE, target=point)`.

        Raises as `Units.command` does.
        """
        return self._tracker.command_book.command(self, ability, target=target, queued=queued, force=force)

    def train(
        self: OwnUnit[UnitType.Structure | UnitType.Larva],
        unit_type: UnitTypeId,
        *,
        target: PointLike | Unit[Any] | None = None,
        queued: bool = False,
        force: bool = False,
    ) -> Command:
        """Command the structure or larva to make a unit of `unit_type` and return the `Command`, as `Units.train`
        commands several: `barracks.train(UnitTypeId.MARINE)` is `Units([barracks]).train(UnitTypeId.MARINE)`.

        Raises as `Units.train` does.
        """
        return self._tracker.command_book.train(self, unit_type, target=target, queued=queued, force=force)

    def build(
        self: OwnUnit[UnitType.Worker | UnitType.AnyBarracks | UnitType.AnyFactory | UnitType.AnyStarport],
        unit_type: UnitTypeId,
        *,
        target: PointLike | Unit[Any] | None = None,
        queued: bool = False,
        force: bool = False,
    ) -> Command:
        """Command the worker to make a structure of `unit_type`, or the barracks, factory or starport its add-on, and
        return the `Command`, as `Units.build` commands several: `scv.build(UnitTypeId.BUNKER, target=site)` is
        `Units([scv]).build(UnitTypeId.BUNKER, target=site)`.

        Raises as `Units.build` does.
        """
        return self._tracker.command_book.build(self, unit_type, target=target, queued=queued, force=force)

    def research(
        self: OwnUnit[UnitType.Structure], upgrade: UpgradeId, *, queued: bool = False, force: bool = False
    ) -> Command:
        """Command the structure to research `upgrade` and return the `Command`, as `command` gives the upgrade's
        `research_ability`: Stimpack's `BARRACKS_TECH_LAB_RESEARCH_STIMPACK`.

        Raises `ValueError` where nothing researches `upgrade`, and where the structure's type is not one of its
        `researchers`: a barracks's upgrades are its tech lab's. Raises otherwise as `command` does.
        """
        return self._tracker.command_book.research(self, upgrade, queued=queued, force=force)

    @property
    def staged_commands(self) -> tuple[Command, ...]:
        """The commands given to the unit this turn, which go out at its end, in the order they were given. Withdrawn
        ones are left out.

        A handler late in a turn reads this to leave alone a unit an earlier handler has commanded, since only the last
        command a unit is given in a turn goes out.
        """
        return self._tracker.command_book._staged_for(self)

    @property
    def pending_commands(self) -> tuple[Command, ...]:
        """The commands the unit's reported orders and effects may not show yet: those that went out to it in the turns
        of the last two observations, that the game did not refuse and that none sent after replaced, in the order they
        went out, then `staged_commands`. What the unit carries out at once is among them, a stim, a rally or a MULE,
        whose effect, a stim's buff say, may not show yet either.

        Nothing is checked against the observations: a command is pending for as long as it may take to show, the next
        observation in a stepped game and the one after it on the ladder or in realtime. A bot reads this to leave
        alone a unit it has commanded until its orders show the command.
        """
        return self._tracker.command_book._pending_for(self)

    def commands(
        self, abilities: AbilityId | Collection[AbilityId] | None = None, *, since: GameTime
    ) -> tuple[Command, ...]:
        """The commands given to the unit at or after `since`, oldest first: those that went out to it and that the game
        did not refuse, then `staged_commands`. A command replaced since is still among them, and one the game took and
        later gave up on, which `api.action_failures` lists; one not sent to the unit since it was already carrying it
        out is not. A command sent to several units in one action counts as sent to each if the game took it, which it
        does if any of them could.

        With `abilities`, one ability or several, only the commands whose `Command.ability` is among them. That is the
        ability a command was given with, whichever of the game's abilities went out: `STIM` for a bunker's stim, and
        `BARRACKS_TRAIN_MARINE` for a marine `train` has a barracks make. An empty collection gives none.

        Raises `ValueError` for a `since` more than 60 seconds of game time before the last observation, for which the
        commands are no longer kept.
        """
        commands = self._tracker.command_book._commands_since(self, since)
        if abilities is None:
            return commands

        if isinstance(abilities, AbilityId):
            return tuple(command for command in commands if command.ability is abilities)
        return tuple(command for command in commands if command.ability in abilities)

    @property
    def orders(self) -> tuple[Order, ...]:
        """The unit's current order, then its queued orders."""
        update = self._tracker.last_changes.update
        # Read off the snapshot's fields rather than through `at`, to spare a call on the common path.
        if (cached := self._orders).update == update:
            return cached.value
        reported = self._latest_report.orders
        orders = tuple(Order._from_proto(order, self._unit_target_of_order) for order in reported)
        self._orders = _Snapshot(orders, update)
        return orders

    @property
    def current_order(self) -> Order | None:
        """The order the unit is carrying out, the first of `orders`, or `None` for an idle unit."""
        orders = self.orders
        return orders[0] if orders else None

    def _unit_target_of_order(self, order: raw_pb2.UnitOrder) -> Unit[Any] | None:
        """The unit `order` names: the one the game reported under its tag, or, for a tag the game never reports, the
        one this unit's last order of the same ability named under a tag it did; `None` if there is none."""
        unit = self._tracker.unit_tracker.get_by_tag(order.target_unit_tag)
        if unit is None and self._order_targets is not None:
            unit = self._order_targets.get(order.ability_id)
        return unit

    @property
    def is_idle(self) -> bool:
        """Whether the unit has no orders."""
        return not self._latest_report.orders

    def is_doing(self, abilities: AbilityId | Collection[AbilityId]) -> bool:
        """Whether the unit's `current_order` carries out `abilities`, one ability or any of several. False for an idle
        unit."""
        # Read off the report: building `orders` to read the first would read every order and look up its target.
        if not (reported_orders := self._latest_report.orders):
            return False
        ability_id = AbilityId.read(reported_orders[0].ability_id)
        if isinstance(abilities, AbilityId):
            return ability_id == abilities
        return ability_id in abilities

    @property
    def is_moving(self) -> bool:
        """Whether the unit's current order is a move."""
        return self.is_doing(AbilityId.MOVE)

    @property
    def is_attacking(self) -> bool:
        """Whether the unit's current order is an attack, on a unit or a point, an attack-move reading as one."""
        return self.is_doing(AbilityId.ATTACK)

    @property
    def is_gathering(self) -> bool:
        """Whether the unit's current order is a gather."""
        return self.is_doing(AbilityId.GATHER)

    @property
    def is_returning(self) -> bool:
        """Whether the unit's current order is a return of what it carries."""
        return self.is_doing(AbilityId.RETURN)

    @property
    def is_repairing(self) -> bool:
        """Whether the unit's current order is a repair."""
        return self.is_doing(AbilityId.REPAIR)

    @property
    def is_constructing(self) -> bool:
        """Whether the unit builds a structure, or walks to the site of one it was commanded to build: it has a
        `construction`, or its current order's ability places a structure, a barracks building its add-on and a queen
        placing a creep tumor among them."""
        return self.construction is not None or self.is_doing(self._tracker.game_data._placing_abilities)

    @property
    def weapon_cooldown(self) -> GameTime:
        """The time until the unit can attack again, as the game reports it: the cooldown of its last attack, with the
        random delay drawn for it, counting down one step each step. Zero for a unit without a weapon; `weapons` says
        whether it can attack at all.

        It reads 0 too while an attack is under way, for 0 to 6 steps before it by type and up to 8 for an ultralisk,
        and a move commanded 2 steps or more before the attack cancels it, 1 step before it does not (in game). So a
        unit that moves between attacks keeps each by waiting for the cooldown to rise, in the step of the attack.
        `docs/reference/game-behavior/damage-and-buffs.md` has the steps each type reads 0.
        """
        return GameTime(steps=self._latest_report.weapon_cooldown)

    @property
    def buff_duration_max(self) -> GameTime | None:
        """The whole length of the unit's timed life, as a MULE's or a broodling's, or of a timed buff on it, as a
        hatchery's inject timer, as the game reports it; `None` where it reports none, as for a worker or a townhall
        (in game; corpus)."""
        maximum = self._latest_report.buff_duration_max
        return GameTime(steps=maximum) if maximum else None

    @property
    def buff_duration_remaining(self) -> GameTime | None:
        """What is left of `buff_duration_max`, counting down a step at a time; `None` where `buff_duration_max` is.

        It reads zero, not `None`, once run out. It can start above the maximum: a MULE read 1441 and 1443 steps against
        1440, and a broodling up to 132 against 128. A MULE or a broodling is listed last at zero, against its maximum,
        and reported dead the step after (in game).
        `docs/reference/game-behavior/units.md` has the readings.
        """
        report = self._latest_report
        return GameTime(steps=report.buff_duration_remain) if report.buff_duration_max else None

    @property
    def assigned_harvesters(self: OwnUnit[UnitType.Townhall | UnitType.GasBuilding]) -> int:
        """The workers mining a town hall's minerals or a gas building's vespene. 0 for anything else."""
        return self._latest_report.assigned_harvesters

    @property
    def ideal_harvesters(self: OwnUnit[UnitType.Townhall | UnitType.GasBuilding]) -> int:
        """The workers a town hall or gas building can use before another adds nothing: 2 per field, 3 per geyser."""
        return self._latest_report.ideal_harvesters

    @property
    def passengers(self) -> tuple[Passenger, ...]:
        """The units inside the unit."""
        unit_by_tag = self._tracker.unit_tracker.by_tag
        return tuple(Passenger._from_proto(passenger, unit_by_tag) for passenger in self._latest_report.passengers)

    @property
    def cargo_used(self) -> int:
        """The cargo slots the passengers fill."""
        return self._latest_report.cargo_space_taken

    @property
    def cargo_max(self) -> int:
        """The unit's cargo slots. 0 for a unit that carries nothing."""
        return self._latest_report.cargo_space_max

    @property
    def rally_targets(self) -> tuple[RallyTarget, ...]:
        """Where a structure, an egg or a cocoon sends what it makes. Empty for anything else."""
        unit_by_tag = self._tracker.unit_tracker.by_tag
        return tuple(RallyTarget._from_proto(rally, unit_by_tag) for rally in self._latest_report.rally_targets)

    @property
    def is_weapon_ready(self) -> bool:
        """Whether the unit has a weapon and its `weapon_cooldown` is zero: it can attack now, or is under way with an
        attack, whose cooldown reads zero until it fires (in game). Its weapons are its `active_weapons`, which an
        oracle whose beam is off has none of."""
        return bool(self.active_weapons) and not self.weapon_cooldown

    @property
    def has_reactor(self: OwnUnit[UnitType.AnyBarracks | UnitType.AnyFactory | UnitType.AnyStarport]) -> bool:
        """Whether a finished reactor is attached to a barracks, factory or starport."""
        return self._has_add_on_of(UnitType.AnyReactor)

    @property
    def has_tech_lab(self: OwnUnit[UnitType.AnyBarracks | UnitType.AnyFactory | UnitType.AnyStarport]) -> bool:
        """Whether a finished tech lab is attached to a barracks, factory or starport."""
        return self._has_add_on_of(UnitType.AnyTechLab)

    @property
    def production_capacity(self) -> int:
        """How many units the unit trains at once: 2 for a structure with a reactor, 1 for another structure the
        game's tables give as a maker of a unit, and 0 for anything else, an SCV and a larva among them, which make no
        unit from a queue. A warp gate reads 1, though it warps in without one. Whether the structure is finished is
        left out. A reactor counts once finished, since the game names a structure's add-on only then (in game): a
        barracks building its reactor reads 1. Nor does it count while its host still shows the order that built it,
        as in the observation where it first reads finished, since the host refuses a train until then (in game, tool
        `sweep_orders`): fewer `orders` than this leave room for a train."""
        if self.type_id not in self._tracker.game_data._unit_trainers:
            return 0
        return 2 if self._has_add_on_of(UnitType.AnyReactor) and not self.is_doing(AbilityId.BUILD_REACTOR) else 1

    @property
    def add_on(self: OwnUnit[UnitType.AnyBarracks | UnitType.AnyFactory | UnitType.AnyStarport]) -> OwnUnit[Any] | None:
        """The finished add-on of a barracks, factory or starport, or `None`, as while the add-on is built, when it is
        the host's `construction` (in game)."""
        return self._attached_add_on

    @property
    def add_on_position(self: OwnUnit[UnitType.Barracks | UnitType.Factory | UnitType.Starport]) -> Point:
        """Where the add-on of a landed barracks, factory or starport stands, or would stand once built: 2.5 right of
        the structure's center and 0.5 below (in game)."""
        position = self.position
        return Point((position.x + ADD_ON_OFFSET[0], position.y + ADD_ON_OFFSET[1]))

    @property
    def _attached_add_on(self) -> OwnUnit[Any] | None:
        """The unit's add-on, or `None`, whatever its type."""
        tag = self._latest_report.add_on_tag
        # An add-on is its structure's owner's.
        return cast("OwnUnit[Any]", self._tracker.unit_tracker.by_tag(tag)) if tag else None

    def _has_add_on_of(self, add_on_type: type[UnitType.AnyAddOn]) -> bool:
        """Whether an add-on of `add_on_type`, a type or a group, is attached to the unit, whatever its type."""
        add_on = self._attached_add_on
        return add_on is not None and add_on_type.includes(add_on)

    @property
    def engaged_target(self) -> Unit[Any] | None:
        """The unit this unit is attacking, which may be dead or gone out of the observation, or `None`. Also `None` for
        a target no observation listed, such as a unit created and killed within a step (in game)."""
        tag = self._latest_report.engaged_target_tag
        return self._tracker.unit_tracker.get_by_tag(tag) if tag else None

    @property
    def construction(self) -> OwnUnit[Any] | None:
        """The unfinished structure the unit is building, a barracks's, factory's or starport's add-on among them, or
        the one a drone became until it finishes, or `None`, as for a dead unit."""
        return self._tracker.builder_tracker.structure_built_by(self)

    @property
    def builder(self: OwnUnit[UnitType.Structure]) -> OwnUnit[Any] | None:
        """The unit building this structure, an SCV, a queen planting a creep tumor or an add-on's host, or the drone
        that became it; `None` for a structure nobody is building: one halted, one warped in, or one finished."""
        return self._tracker.builder_tracker.builder_of(self)
