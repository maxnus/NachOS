"""Find how the game takes orders: what each ability does to a unit's orders, what the queue flag does to training and
research, what several orders to one unit in one request do, what the game reports it carried out, how precisely it
keeps a point, what re-sending an order costs, which orders fail after the game has accepted them, when a realtime
game shows an order, and what a unit reports of how far a morph has got.

Needs StarCraft II installed. Each sweep plays its own game against the easiest computer, under the cheats it names,
and runs its trials in turn::

    uv run python tools/sweep_orders.py
    uv run python tools/sweep_orders.py keeps-terran requests --out orders.json

- `keeps-terran`, `keeps-protoss` and `keeps-zerg` give every mobile unit type each ability it is offered while it
  moves, unqueued and then queued, except abilities that make, research, build, send it somewhere, gather, load or
  cancel.
- `production-terran`, `production-protoss` and `production-zerg` give structures that are making something more to
  make, research and morph, unqueued and queued, and other orders.
- `requests` sends several orders to one unit in one request, orders to units that cannot take them, odd targets and
  odd points, a camera move, an autocast toggle, and 500 commands at once.
- `repeats` re-sends what a unit is doing every step, or every few, and measures the cost.
- `errors` plays without cheats, so that minerals and supply run short; `spell-errors` has orders fail for want of
  energy, and gives spells and builds to groups.
- `realtime` plays a realtime game and watches for each order.
- `queues` gives structures that are making something each cancel there is, more cancels than they hold, more to
  make or a morph or an add-on after cancels, in the same request and a step later, and more marines than a barracks
  with each add-on holds.
- `refunds` plays without `free`, and has a cancel's refund pay for what follows it, on the same structure or
  another, in the same request and a step later.
- `structure-abilities-terran`, `-protoss` and `-zerg` give each structure that makes something every ability it is
  offered that makes nothing, while it is making something.
- `toggles-terran`, `-protoss` and `-zerg` turn each toggle on while its unit moves, then off; the off half is offered
  only once the on half has taken.
- `supply` plays under a real supply cap, and gives structures more to make than the supply left allows.
- `slots-terran`, `-protoss` and `-zerg` give a structure with a reactor more than it makes at once, a research
  structure every research it has, a larva three morphs and a warp gate two warp-ins.
- `cancels-offered` asks a morph, an add-on, a research, a train and a part-built structure what cancels them, at real
  prices, so that the refund is recorded too: of a supply depot, an engineering bay and a barracks going up.
- `producer-dies` kills what is making something, and reads what the observations after say.
- `one-command-many-makers` plays without `free`, and gives one train, one research and one add-on to several
  structures at once, to find whether each carries it out or only one, and one merge to two high templar, to find what
  an archon is charged. `one-command-each` gives each of several structures the same train, research, add-on, morph
  or MULE, each of two SCVs a depot at one site and at sites of their own, and two flying barracks a landing, two spine
  crawlers a rooting and two warp gates a zealot's warp-in, each at one point, one command each in one request, to
  find what each carries out and what is charged.
- `research-ends` reads a research every step to its end, to find whether its order leaves the structure in the
  observation the upgrade arrives in, which rounding of its progress gives the steps it has left, and what a cancel and
  the structure's death leave.
- `production-times` reads every step a marine with two queued behind, two marines beside a reactor, an SCV, a probe
  with and without a chrono boost, a void ray, a drone's egg and a zerglings' egg, a supply depot, a pylon and a
  spawning pool going up, a tech lab and a reactor, a zealot and a stalker warping in at a pylon among warp gates and
  at one far from any, a zealot beside a phasing warp prism, and every structure morph, to find whether what each
  reports of how far it has got gives the steps it has left, against which time, and how long a warp-in takes.
- `add-on-while-flying` plays without `free`, and tells a flying barracks, factory and starport to build a reactor
  with no point, at ground with room beside it, and at ground whose add-on place a depot fills.
- `add-on-site-held` plays without `free`, and gives a barracks, factory and starport a tech lab or a reactor while an
  enemy drone stands where it goes, then again with the drone gone, 400 steps on, and after the other kind; the same
  aimed at the structure's own position, on a free site, a held one and after a drop; a barracks a tech lab with each
  of several units on its site, an enemy's, a neutral one and its own, idle, holding position and ordered back, with
  no point and aimed at its own position; with an enemy unit at each of several distances from the site; and again
  once it has lifted and landed.
  `add-on-site-held-control-enemy` does the same under `control_enemy`, which changes the answer.
- `queue-cases` plays without `free`, and has an SCV, a probe and a drone build 30 away, an SCV whose site a depot
  fills before it arrives, and a flying command center and barracks land with a morph or a train queued behind.
- `close-enough` walks an SCV and a probe 30 toward a site and orders the build once within each of a few distances,
  or from the start, and records when the structure is first seen.
- `held-orders` gives a unit that holds an order where it stands (a sieged tank, a burrowed lurker, a phasing warp
  prism) the ability that ends that form; a loaded transport, holding a train or a move, each unload; and a bunker
  and a training planetary fortress attack and stop, at an enemy command center in range.
- `liberator-orders` sieges a liberator on a unit of its own and on an enemy's, and attacks it a few steps, a
  while and long after, then unsieges.
- `structure-orders` gives training structures a smart at a point, and a command center and a planetary fortress
  a load-all; has each structure with a weapon attack one enemy and then stop, attack another, or smart at it; and
  gives burrowed units that hold an order unburrow. `producer-orders` is its first part alone, and
  `gateway-orders` the gateway's, without `tech_tree`. `fortress-unload` gives a loaded, training planetary
  fortress each unload, and `burrowed-movers` gives a burrowed roach and infestor an attack they must move for,
  then unburrow; `burrowed-movers-tech-tree` does the same under `tech_tree`, which grants Tunneling Claws.
- `group-verdicts` gives one unload at a point to two medivacs, one loaded and one empty in either order, to two
  empty ones and to one empty one, to find what the game answers a command some of whose units cannot take it now.
- `target-dependent` gives a moving transport a load at a passenger beside it and further off, a moving caster a
  spell at an enemy in reach and out of it, and a training planetary fortress an attack at a point rather than a unit,
  to find whether what an ability does to a unit's orders depends on what it is aimed at.
- `cancels-whole` puts each unit that can be offered a cancel of the generic cancel's family into the state it is
  offered one in -- a structure morphing, building an add-on or going up, a unit in its cocoon or egg, a caster
  channeling or keeping up a spell, an adept and its shade -- reads every cancel it is offered then, and gives it the
  generic cancel, to find whether that one id does every such cancel. `nuke-cancels` is its nuke alone, given the
  generic cancel and the ghost's own.
- `attack-or-scan` gives a high templar, a lurker, an oracle and an adept's shade, each offered both the attack and
  the scan move, and a marine, an attack at a point and at an enemy drone, then each of the two at the point.
  `scan-only` does the same for a medivac, a raven, an observer, a MULE, an infestor and a widow mine, offered the
  scan move and not the attack.
- `unburrow-autocast` sets a burrowed roach's and a burrowed drone's unburrow to autocast, with an enemy drone beside.
- `progress` starts every morph, a larva's drone and an SCV in one request and reads each every 16 steps until it is
  done, to find what a unit reports of how far it has got; then injects a hatchery and reads its buff until its larva
  come.
- `gas-buildings` has an SCV, a probe and a drone each build its race's gas building on a rich geyser and on a plain
  one, and reads the building every step until it is done.
- `warp-gate-cooldown` gives a fresh warp gate a warp-in of each unit type every step, until three are taken, and
  reads each step what the game answered, what was charged, and whether the gate reads active, wears a buff, or is
  offered the warp-in by the abilities query, ignoring costs and counting them.
- `larvae` gives a hatchery a drone's morph itself, and reads what it and its larvae do.
- `group-abilities-terran`, `-protoss` and `-zerg` play without `free`, make two of each unit type and structure, in
  each of its forms, and give both, in one command, each ability they are offered that costs no minerals or vespene,
  moving ones sent off first, to find whether one of them carries it out or both: by the energy each spends, else a
  change of type, else the effects made, else each one's orders, cloak, buffs, position, rally and cargo.
- `cancel-a-middle-item` joins with the interface a player has, and asks the game's own production panel to drop the
  third of five queued, which no raw ability can name. `cancel-a-middle-item-selected` does the same without the
  feature layer, to find whether the selection alone is what the game needs.

The findings are written as JSON, one entry per trial: every verdict the game answered, one list per request sent,
the orders of the units the trial read and when, what the game reported it carried out, every action error, and what
the trial measured. `docs/reference/game-behavior/` holds the conclusions. Measured in game while writing this:

- A unit made out of sight is not found made, so a unit of this player's is made first where it would stand.
- A vital set to 0 by debug command is set to its maximum instead, so a unit is drained to 1 energy.
- Under `tech_tree` a barracks without an add-on trains two marines at once, so the terran and zerg production sweeps
  play without it and build what their orders need.
- A battlecruiser moves by an ability of its own, and a carrier shows its interceptors being built ahead of its move,
  so a unit's move is read from its orders rather than assumed.
- The `gas` cheat hands out no vespene, so `refunds` pays for an SCV and an orbital command, not a research.
- Under `free` a spell spends no energy, so `group-abilities` plays without it and tells a cast by the energy spent;
  under `tech_tree` a medivac regains energy twice as fast as a ghost, so a cast is a drop, not any change, and a
  viper's consume is the one gain. A medivac heals hurt units by itself, spending energy, so its heal is taken off
  autocast first.
- `Sandbox.spawn` observes the game itself, not through `_Game`, so what a sweep spawns before its first trial is
  turned over once more first; otherwise the trial takes it for its own and kills it when done.
"""

import argparse
import json
import math
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from statistics import median
from typing import Self, cast

from _sandbox import NEUTRAL, Cheat, OpenGround, Sandbox, playing, unit_aliases
from loguru import logger
from s2clientprotocol import common_pb2, debug_pb2, error_pb2, raw_pb2, sc2api_pb2, ui_pb2

from sc2nachos.gamedata import Attribute, CommandBehavior, GameData
from sc2nachos.gamedata._footprints import ADD_ON_OFFSET
from sc2nachos.gamemap import GameMap
from sc2nachos.gamemap._image_data import image_tiles
from sc2nachos.geometry import Grid, Point
from sc2nachos.ids import AbilityId, BuffId, UnitTypeId, UpgradeId
from sc2nachos.ids.raw import RawAbilityId
from sc2nachos.match import Race
from sc2nachos.protocol import ProtocolError
from sc2nachos.run import Installation

_OWN = raw_pb2.Alliance.Self
_SNAPSHOT = raw_pb2.DisplayType.Snapshot
_PLACEHOLDER = raw_pb2.DisplayType.Placeholder
# Steps waited after each trial, so a late report or action error is not credited to the next trial.
_SETTLE = 16
# The target kinds of the game's ability table.
_NOTHING, _POINT, _UNIT, _POINT_OR_UNIT, _POINT_OR_NOTHING = 1, 2, 3, 4, 5

type Target = Point | raw_pb2.Unit | int | None
# An ability as a sweep gives it: the curated id, or the game's own id of one unit type where that is what was sent.
type Ability = AbilityId | RawAbilityId
"""What an order is aimed at: a point, a unit, a unit's tag, or nothing."""


@dataclass(slots=True)
class Trial:
    """What one trial did, and what the game answered and reported meanwhile."""

    name: str
    verdicts: list[list[str]] = field(default_factory=list)
    """The game's answer to each request sent, one verdict per action in it."""
    reads: list[dict[str, object]] = field(default_factory=list)
    """Each labeled read of units, with its step."""
    reported: list[dict[str, object]] = field(default_factory=list)
    """What the game reported this player did, with the step it was carried out at and the step it was seen at."""
    errors: list[dict[str, object]] = field(default_factory=list)
    """Each action error, with the step it was seen at."""
    notes: dict[str, object] = field(default_factory=dict)
    """What the trial measured or concluded."""


def _at(unit: raw_pb2.Unit) -> Point:
    return Point((unit.pos.x, unit.pos.y))


def _game_id_of(ability: Ability | int) -> int:
    """The id the game has for `ability`, given as a curated member, a raw catalog member or that id itself."""
    return ability.game_id if isinstance(ability, AbilityId) else int(ability)


def _name(ability: Ability | int) -> str:
    """The curated name of `ability`, or the raw catalog's where it has none of its own: a unit type's own id of an
    action several types perform is named as the game names it, so that what the game reported stays told apart."""
    try:
        return AbilityId(ability).name
    except ValueError:
        pass
    try:
        return RawAbilityId(ability).name
    except ValueError:
        return str(ability)


def _buff_name(buff: int) -> str:
    curated = BuffId.get(buff)
    return curated.name if curated is not None else str(buff)


def _raw_name(ability: int) -> str:
    try:
        return RawAbilityId(ability).name
    except ValueError:
        return str(ability)


def _point(point: common_pb2.Point) -> list[float]:
    return [point.x, point.y]


def _order(order: raw_pb2.UnitOrder) -> dict[str, object]:
    entry: dict[str, object] = {"ability": _name(order.ability_id)}
    match order.WhichOneof("target"):
        case "target_world_space_pos":
            entry["point"] = _point(order.target_world_space_pos)
        case "target_unit_tag":
            entry["unit"] = order.target_unit_tag
    if order.progress:
        entry["progress"] = round(order.progress, 3)
    return entry


def _reported(action: sc2api_pb2.Action, seen: int) -> dict[str, object]:
    entry: dict[str, object] = {"step": action.game_loop, "seen": seen}
    if not action.HasField("action_raw"):
        entry["kind"] = [field.name for field, _ in action.ListFields()]
        return entry
    raw = action.action_raw
    match raw.WhichOneof("action"):
        case "unit_command":
            command = raw.unit_command
            entry |= {"kind": "command", "ability": _name(command.ability_id), "units": list(command.unit_tags)}
            match command.WhichOneof("target"):
                case "target_world_space_pos":
                    entry["point"] = [command.target_world_space_pos.x, command.target_world_space_pos.y]
                case "target_unit_tag":
                    entry["unit"] = command.target_unit_tag
            entry["queued"] = command.queue_command
        case "camera_move":
            entry |= {"kind": "camera", "center": _point(raw.camera_move.center_world_space)}
        case "toggle_autocast":
            toggle = raw.toggle_autocast
            entry |= {"kind": "autocast", "ability": _name(toggle.ability_id), "units": list(toggle.unit_tags)}
        case other:
            entry["kind"] = other
    return entry


def _error(error: sc2api_pb2.ActionError, seen: int) -> dict[str, object]:
    return {
        "seen": seen,
        "unit": error.unit_tag,
        "ability": _name(error.ability_id),
        "result": error_pb2.ActionResult.Name(error.result),
    }


class _Game:
    """A sweep's game, stepped and observed here only, so that nothing the game reports goes unrecorded."""

    def __init__(self, sandbox: Sandbox, *, realtime: bool = False) -> None:
        self.sandbox = sandbox
        self.client = sandbox.client
        self.player = sandbox.player
        self.enemy = 3 - sandbox.player
        self.realtime = realtime
        self.map = GameMap._from_game(self.client.game_info(), self.client.observation())
        raw_data = self.client.game_data()
        self.data = GameData(raw_data)
        self.form_of = unit_aliases(raw_data)
        self.aims = {entry.ability_id: entry.target for entry in raw_data.abilities}
        self.step = 0
        self.units: dict[int, raw_pb2.Unit] = {}
        self.effects: list[raw_pb2.Effect] = []
        self.creep: Grid[bool] | None = None
        self.minerals = 0
        self.vespene = 0
        self.supply = (0, 0)
        self.upgrades: frozenset[int] = frozenset()
        self.running: Trial | None = None
        # Every unit made by debug command, the enemy's included; a trial kills them once done.
        self.made: set[int] = set()
        # Ground the running trial has claimed, given back once it has killed what it made.
        self._claimed: list[Point] = []
        # The computer's fighters: everything with a weapon except workers. They are killed as they come, so they never
        # end a long sweep's game.
        workers = {UnitTypeId.SCV, UnitTypeId.PROBE, UnitTypeId.DRONE}
        self._fighters = frozenset(row.id for row in self.data.units.values() if row.weapons) - workers
        self._guarded_at = 0
        self.observe()
        self.ground = OpenGround(self.map, self.units.values())
        townhalls = (UnitTypeId.COMMAND_CENTER, UnitTypeId.NEXUS, UnitTypeId.HATCHERY)
        self.home = _at(self.own(*townhalls)[0])
        self.middle = self.map.playable_area.center

    # --- Reading the game

    def observe(self, game_loop: int | None = None) -> None:
        """Observe the game, at `game_loop` in a realtime game, and record what it reports into the running trial."""
        response = self.client.observation(game_loop=game_loop)
        observation = response.observation
        self.step = observation.game_loop
        self.units = {unit.tag: unit for unit in observation.raw_data.units}
        self.effects = list(observation.raw_data.effects)
        creep = image_tiles(observation.raw_data.map_state.creep, self.map.playable_area) != 0
        self.creep = Grid(creep, origin=self.map.pathing.origin, outside=False)
        common = observation.player_common
        self.minerals = common.minerals
        self.vespene = common.vespene
        self.supply = (common.food_used, common.food_cap)
        self.upgrades = frozenset(observation.raw_data.player.upgrade_ids)
        if self.running is not None:
            self.running.reported.extend(_reported(action, self.step) for action in response.actions)
            self.running.errors.extend(_error(error, self.step) for error in response.action_errors)

    def turn(self, steps: int = 1) -> None:
        """Let `steps` pass, then observe."""
        if self.realtime:
            self.observe(self.step + steps)
            return
        while steps > 0:
            chunk = min(steps, 64)
            self.client.step(chunk)
            steps -= chunk
        self.observe()
        if self.step - self._guarded_at >= 64:
            self._guarded_at = self.step
            fighters = [
                tag
                for tag, unit in self.units.items()
                if unit.alliance == raw_pb2.Alliance.Enemy
                and UnitTypeId.get(unit.unit_type) in self._fighters
                and tag not in self.made
            ]
            if fighters:
                self.sandbox.kill(fighters)

    def until(self, done: Callable[[], bool], *, steps: int = 1, limit: int = 3000) -> bool:
        """Turn until `done`, for at most `limit` steps, and return whether it did."""
        end = self.step + limit
        while not done():
            if self.step >= end:
                logger.warning("Gave up waiting at step {}", self.step)
                return False
            self.turn(steps)
        return True

    def own(self, *unit_types: UnitTypeId) -> list[raw_pb2.Unit]:
        game_ids = {unit_type.game_id for unit_type in unit_types}
        return [unit for unit in self.units.values() if unit.alliance == _OWN and unit.unit_type in game_ids]

    def unit(self, tag: int) -> raw_pb2.Unit | None:
        return self.units.get(tag)

    def read(self, label: str, units: Iterable[raw_pb2.Unit | int]) -> list[dict[str, object]]:
        """Record each unit's orders under `label`, and return the entries."""
        found: list[dict[str, object]] = []
        for tag in (unit if isinstance(unit, int) else unit.tag for unit in units):
            if (unit := self.units.get(tag)) is None:
                found.append({"tag": tag, "gone": True})
                continue
            entry: dict[str, object] = {
                "tag": tag,
                "type": _type_name(unit.unit_type),
                "at": [round(unit.pos.x, 3), round(unit.pos.y, 3)],
                "orders": [_order(order) for order in unit.orders],
                "life": round(unit.health + unit.shield, 1),
            }
            if unit.energy_max:
                entry["energy"] = round(unit.energy, 1)
            if unit.buff_ids:
                entry["buffs"] = [_buff_name(buff) for buff in unit.buff_ids]
            found.append(entry)
        if self.running is not None:
            self.running.reads.append({"label": label, "step": self.step, "units": found})
        return found

    # --- Acting on it

    def command(
        self,
        ability: Ability | int,
        units: Iterable[raw_pb2.Unit | int],
        target: Target = None,
        *,
        queued: bool = False,
    ) -> sc2api_pb2.Action:
        """The action that orders `ability` on `units` together, aimed at `target`."""
        tags = [unit if isinstance(unit, int) else unit.tag for unit in units]
        ability_id = _game_id_of(ability)
        command = raw_pb2.ActionRawUnitCommand(ability_id=ability_id, unit_tags=tags, queue_command=queued)
        if isinstance(target, Point):
            command.target_world_space_pos.x, command.target_world_space_pos.y = target
        elif isinstance(target, raw_pb2.Unit):
            command.target_unit_tag = target.tag
        elif target is not None:
            command.target_unit_tag = target
        return sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(unit_command=command))

    def act(self, *actions: sc2api_pb2.Action) -> list[str]:
        """Send `actions` in one request, record the verdicts into the running trial, and return them."""
        try:
            results = self.client.act(actions).result
        except ProtocolError as error:
            verdicts = [f"request refused: {error}"]
        else:
            verdicts = [error_pb2.ActionResult.Name(result) for result in results]
        if self.running is not None:
            self.running.verdicts.append(verdicts)
        return verdicts

    def order(
        self,
        ability: Ability | int,
        units: Iterable[raw_pb2.Unit | int],
        target: Target = None,
        *,
        queued: bool = False,
    ) -> str:
        """Order `ability` on `units` together, and return the verdict."""
        verdicts = self.act(self.command(ability, units, target, queued=queued))
        return verdicts[0] if verdicts else "no verdict"

    def camera(self, at: Point) -> list[str]:
        move = raw_pb2.ActionRawCameraMove(center_world_space=common_pb2.Point(x=at.x, y=at.y))
        return self.act(sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(camera_move=move)))

    def create(
        self, unit_type: UnitTypeId, at: Point, *, owner: int | None = None, count: int = 1
    ) -> list[raw_pb2.Unit]:
        """Create `count` of `unit_type` at `at`, this player's unless another `owner` is given, 0 for a neutral
        one."""
        before = set(self.units)
        command = self.sandbox.create(unit_type, self.player if owner is None else owner, at)
        self.sandbox.debug(*([command] * count))
        made: list[raw_pb2.Unit] = []
        # A new unit can show up a few steps late, once vision catches up with it.
        for _ in range(4):
            self.turn(4)
            made = [
                unit for tag, unit in self.units.items() if tag not in before and unit.unit_type == unit_type.game_id
            ]
            if len(made) >= count:
                break
        self.made.update(unit.tag for unit in made)
        if len(made) < count:
            logger.warning("Made {} of the {} {} asked for", len(made), count, unit_type.name)
        return made

    def set_energy(self, value: float, units: Iterable[raw_pb2.Unit]) -> None:
        self.sandbox.set_value(debug_pb2.DebugSetUnitValue.Energy, value, (unit.tag for unit in units))

    def kill(self, units: Iterable[raw_pb2.Unit | int]) -> None:
        self.sandbox.kill(unit if isinstance(unit, int) else unit.tag for unit in units)
        self.turn(2)

    def spot(self, near: Point, half: int) -> Point:
        """Take the free square `2 * half + 1` tiles across nearest to `near`, and return its center.

        Ground claimed during a trial is given back once the trial has killed what it made, so a long sweep does not
        push each trial further out than the last until a structure has no room beside it for an add-on.
        """
        at = self.ground.claim(near, half)
        if self.running is not None:
            self._claimed.append(at)
        return at

    def toward(self, distance: float) -> Point:
        """The point `distance` from home toward the middle of the map."""
        return self.home.towards(self.middle, distance)

    def trial(self, name: str, run: Callable[[Trial], None], *, clear: bool = True) -> Trial:
        """Run `run` as the trial `name`, then kill what it made and give back the ground it claimed if `clear`."""
        logger.info("Trial: {}", name)
        trial = Trial(name)
        before = set(self.units)
        self.running = trial
        self._claimed = []
        try:
            run(trial)
            self.turn(_SETTLE)
        except Exception as error:  # A trial that fails is recorded, and the sweep goes on.
            logger.exception("Trial {} failed", name)
            trial.notes["failed"] = repr(error)
        finally:
            self.running = None
        # Only this player's units and what the trial made: killing what the computer makes has it give up.
        new = [
            tag for tag, unit in self.units.items() if tag not in before and (unit.alliance == _OWN or tag in self.made)
        ]
        if clear and new:
            self.kill(new)
        if clear:
            # Only once nothing of the trial's stands there; a trial whose units stay keeps its ground.
            for at in self._claimed:
                self.ground.release(at)
        self._claimed = []
        logger.info("  verdicts {}, errors {}, notes {}", trial.verdicts, trial.errors, trial.notes)
        return trial


def _type_name(unit_type: int) -> str:
    curated = UnitTypeId.get(unit_type)
    return curated.name if curated is not None else str(unit_type)


# --- 1. What an ability does to the orders a unit has


# Not given to a moving unit: anything that makes, researches or builds, sends the unit somewhere, gathers, loads,
# cancels, halts or lands, each of which dictates what the unit does next.
_NOT_TRIED = ("Train", "Research", "Build", "Move", "Patrol", "Attack", "attack", "Smart", "Rally", "Harvest")
_NOT_TRIED += ("Load", "Unload", "Cancel", "Halt", "Land", "Lift")
# Unit types never given an order of their own here: what the game makes and moves on its own, and what waits.
_NOT_PERFORMERS = frozenset(
    {
        UnitTypeId.LARVA,
        UnitTypeId.EGG,
        UnitTypeId.BANELING_COCOON,
        UnitTypeId.BROOD_LORD_COCOON,
        UnitTypeId.RAVAGER_COCOON,
        UnitTypeId.LURKER_EGG,
        UnitTypeId.OVERLORD_TRANSPORT_COCOON,
        UnitTypeId.INTERCEPTOR,
        UnitTypeId.LOCUST,
        UnitTypeId.LOCUST_FLYING,
        UnitTypeId.BROODLING,
        UnitTypeId.CHANGELING,
        UnitTypeId.MULE,
        UnitTypeId.REAPER_GRENADE,
    }
)
# Targets for a unit's ability: enemies of every kind a spell can ask for, and this player's units, biological and
# mechanical, for what heals or repairs, all close enough that no caster has to walk.
_ENEMY_AIMS = (UnitTypeId.MARAUDER, UnitTypeId.SIEGE_TANK, UnitTypeId.VIKING)
_OWN_AIMS = (UnitTypeId.MARINE, UnitTypeId.SIEGE_TANK)
# How far a unit is sent before its ability, and the steps at which its orders are read after.
_MOVE_DISTANCE = 20
_READS = (1, 6, 48)


def _keeps(game: _Game, race: Race) -> list[Trial]:
    trials: list[Trial] = []
    makers = {row.creation_ability for row in game.data.units.values() if row.id not in game.form_of}
    performers = [
        row.id
        for row in sorted(game.data.units.values(), key=lambda row: row.id.name)
        if row.race is race
        and row.speed > 0
        and Attribute.STRUCTURE not in row.attributes
        and row.id not in game.form_of
        and row.id not in _NOT_PERFORMERS
    ]
    pad = game.spot(game.toward(12), 4)
    for performer in performers:
        made = game.create(performer, pad)
        if not made:
            continue
        offered = game.sandbox.offered([made[0].tag]).get(made[0].tag, [])
        game.kill(made)
        for ability in offered:
            name = _raw_name(ability)
            if any(fragment in name for fragment in _NOT_TRIED) or AbilityId.get(ability) in makers:
                continue
            for queued in (False, True):
                label = f"{performer.name} given {_name(ability)}{' queued' if queued else ''} while moving"
                trials.append(game.trial(label, partial(_cast, game, performer, ability, queued, pad)))
    return trials


def _cast(game: _Game, performer: UnitTypeId, ability: int, queued: bool, pad: Point, trial: Trial) -> None:
    aim_kind = game.aims.get(ability, _NOTHING)
    wants_unit = aim_kind in (_UNIT, _POINT_OR_UNIT)
    requests = [(performer, game.player, pad)]
    if wants_unit:
        requests += [(target, game.enemy, pad + (3, -2 + 2 * index)) for index, target in enumerate(_ENEMY_AIMS)]
        requests += [(target, game.player, pad + (-2, -2 + 4 * index)) for index, target in enumerate(_OWN_AIMS)]
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    game.observe()
    caster = next((unit for unit in made if unit.unit_type == performer.game_id and unit.owner == game.player), None)
    if caster is None:
        trial.notes["class"] = "not made"
        return
    game.set_energy(200, [caster])
    # This player's target units are hurt, so what heals or repairs has something to do.
    helped = [unit.tag for unit in made if unit.owner == game.player and unit.tag != caster.tag]
    game.sandbox.set_value(debug_pb2.DebugSetUnitValue.Life, 20, helped)
    destination = _at(caster).towards(game.middle, _MOVE_DISTANCE)
    game.order(AbilityId.MOVE, [caster], destination)
    game.turn(2)
    game.read("moving", [caster])
    # The move as the unit shows it: a battlecruiser moves by an ability of its own, and a carrier building
    # interceptors shows that first.
    moving = game.unit(caster.tag)
    shown = [_Shown.of(order) for order in moving.orders] if moving is not None else []
    move = next((order for order in shown if "MOVE" in order.ability), None)
    aims: list[Target] = []
    if aim_kind in (_NOTHING, _POINT_OR_NOTHING):
        aims.append(None)
    if wants_unit:
        aims += [unit.tag for unit in made if unit.tag != caster.tag]
    if aim_kind in (_POINT, _POINT_OR_UNIT, _POINT_OR_NOTHING):
        # Off to the side of its path, so a unit sent there is seen to leave it.
        aims.append(_at(game.units.get(caster.tag, caster)) + (0, 3))
    verdict = "no aim"
    for aim in aims:
        verdict = game.order(ability, [caster], aim, queued=queued)
        if verdict == "Success":
            trial.notes["aim"] = "nothing" if aim is None else "point" if isinstance(aim, Point) else "unit"
            break
    orders: list[list[_Shown] | None] = []
    distances: list[float | None] = []
    last = 0
    for at in _READS:
        game.turn(at - last)
        last = at
        game.read(f"{at} after", [caster])
        unit = game.unit(caster.tag)
        orders.append(None if unit is None else [_Shown.of(order) for order in unit.orders])
        distances.append(None if unit is None else round(_at(unit).distance_to(destination), 1))
    trial.notes["class"] = _class(verdict, move, orders)
    trial.notes["distance left"] = distances


@dataclass(frozen=True, slots=True)
class _Shown:
    """An order as a unit shows it: its ability, and the point it is aimed at, if any."""

    ability: str
    point: tuple[float, float] | None

    @classmethod
    def of(cls, order: raw_pb2.UnitOrder) -> Self:
        at = order.target_world_space_pos if order.HasField("target_world_space_pos") else None
        return cls(_name(order.ability_id), None if at is None else (at.x, at.y))


def _class(verdict: str, move: _Shown | None, orders: Sequence[list[_Shown] | None]) -> str:
    """How an ability given to a moving unit left its `move`, from the unit's orders read after it."""
    if verdict != "Success":
        return f"refused: {verdict}"
    first = orders[0]
    if first is None:
        return "gone"
    if move not in first:
        later = any(shown is not None and move in shown for shown in orders[1:])
        return "replaces, then resumes" if later else "replaces"
    if first.index(move) == 0:
        return "keeps" if len(first) == 1 else "keeps, the ability behind it"
    return "goes first, then resumes"


# --- 2. Production and the queue flag


def _terran_production(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    (center,) = game.own(UnitTypeId.COMMAND_CENTER)[:1]
    train_scv = AbilityId.COMMAND_CENTER_TRAIN_SCV

    def trains(trial: Trial) -> None:
        game.order(train_scv, [center])
        game.turn(2)
        game.read("one SCV", [center])
        game.order(train_scv, [center])
        game.turn(2)
        game.read("then one unqueued", [center])
        game.order(train_scv, [center], queued=True)
        game.turn(2)
        game.read("then one queued", [center])
        game.act(game.command(train_scv, [center]), game.command(train_scv, [center]))
        game.turn(2)
        game.read("then two unqueued in one request", [center])
        game.order(train_scv, [center])
        game.turn(2)
        game.read("then a sixth", [center])
        game.act(*(game.command(AbilityId.CANCEL_LAST, [center]) for _ in range(5)))

    trials.append(game.trial("a command center training an SCV given more to train", trains))

    def reactor(trial: Trial) -> None:
        (plain,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 4))
        (paired,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 4))
        game.order(RawAbilityId.Build_Reactor_Barracks, [paired])
        game.until(lambda: _add_on_finished(game, paired.tag), steps=16, limit=2400)
        marine = AbilityId.BARRACKS_TRAIN_MARINE
        # A barracks is offered no marine in the step its add-on first reads finished.
        game.until(lambda: marine.game_id in game.sandbox.offered([paired.tag])[paired.tag], limit=64)
        trial.notes["add-ons"] = {
            label: _type_name(add_on.unit_type) if (add_on := _add_on(game, barracks.tag)) is not None else None
            for barracks, label in ((paired, "paired"), (plain, "plain"))
        }
        for barracks, label in ((paired, "with a reactor"), (plain, "without an add-on")):
            game.act(game.command(marine, [barracks]), game.command(marine, [barracks]))
            game.turn(2)
            game.read(f"two marines unqueued in one request, {label}", [barracks])
            game.act(game.command(marine, [barracks]), game.command(marine, [barracks]))
            game.turn(2)
            game.read(f"two more, {label}", [barracks])
        before = {unit.tag for unit in game.own(UnitTypeId.MARINE)}
        game.turn(420)
        game.read("420 steps later, a marine's time up", [paired, plain])
        trial.notes["marines made by both"] = sum(1 for u in game.own(UnitTypeId.MARINE) if u.tag not in before)

    trials.append(game.trial("barracks given two marines in one request", reactor))

    def research(trial: Trial) -> None:
        bays = [game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(8), 2))[0] for _ in range(2)]
        game.order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, [bays[0]])
        game.order(AbilityId.ENGINEERING_BAY_RESEARCH_BUILDING_ARMOR, [bays[1]])
        game.turn(2)
        game.read("researching weapons and building armor", bays)
        game.order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_ARMOR_1, [bays[0]])
        game.order(AbilityId.ENGINEERING_BAY_RESEARCH_HISEC_AUTO_TRACKING, [bays[1]], queued=True)
        game.turn(2)
        game.read("infantry armor given the first unqueued, hi-sec the second queued", bays)
        (third,) = game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(8), 2))
        game.order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, [third])
        game.turn(2)
        game.read("a third bay given the research the first is doing", [third])

    trials.append(game.trial("engineering bays researching given another research", research))

    def morphs(trial: Trial) -> None:
        # What an orbital command and a planetary fortress need.
        game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 3))
        game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(8), 2))
        centers = [game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(10), 3))[0] for _ in range(5)]
        for each in centers[:4]:
            game.order(train_scv, [each])
        game.turn(2)
        orbital = AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND
        planetary = AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS
        given = ["orbital unqueued", "orbital queued", "planetary unqueued", "planetary queued", "orbital to one idle"]
        trial.notes["given"] = given
        game.order(orbital, [centers[0]])
        game.order(orbital, [centers[1]], queued=True)
        game.order(planetary, [centers[2]])
        game.order(planetary, [centers[3]], queued=True)
        game.order(orbital, [centers[4]])
        game.turn(2)
        game.read("just after", centers)
        game.turn(300)
        game.read("300 steps later, the SCV's time up", centers)

    trials.append(game.trial("command centers training an SCV given a morph", morphs))

    def busy(trial: Trial) -> None:
        marine = AbilityId.BARRACKS_TRAIN_MARINE
        cases = ("rally", "lift", "stop", "cancel last", "move", "hold position")
        barracks = [game.create(UnitTypeId.BARRACKS, game.spot(game.toward(14), 3))[0] for _ in cases]
        for each in barracks:
            game.act(game.command(marine, [each]), game.command(marine, [each]))
        game.turn(2)
        game.read("each training two marines", barracks)
        offered = game.sandbox.offered([barracks[0].tag])[barracks[0].tag]
        rally = next(ability for ability in offered if "Rally" in _raw_name(ability))
        trial.notes["given"] = list(cases)
        trial.notes["rally"] = _name(rally)
        game.order(rally, [barracks[0]], game.toward(20))
        game.order(RawAbilityId.Lift_Barracks, [barracks[1]])
        game.order(AbilityId.STOP, [barracks[2]])
        game.order(AbilityId.CANCEL_LAST, [barracks[3]])
        game.order(AbilityId.MOVE, [barracks[4]], game.toward(20))
        game.order(AbilityId.HOLD_POSITION, [barracks[5]])
        game.turn(2)
        game.read("each given its order", barracks)

    trials.append(game.trial("barracks training given other orders", busy))
    return trials


def _add_on(game: _Game, tag: int) -> raw_pb2.Unit | None:
    structure = game.unit(tag)
    return game.unit(structure.add_on_tag) if structure is not None and structure.add_on_tag else None


def _add_on_finished(game: _Game, tag: int) -> bool:
    add_on = _add_on(game, tag)
    return add_on is not None and add_on.build_progress == 1.0


def _zerg_production(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    (hatchery,) = game.own(UnitTypeId.HATCHERY)[:1]
    queen = AbilityId.HATCHERY_TRAIN_QUEEN

    def queens(trial: Trial) -> None:
        game.create(UnitTypeId.SPAWNING_POOL, game.spot(game.toward(8), 2))
        game.order(queen, [hatchery])
        game.turn(2)
        game.read("one queen", [hatchery])
        game.order(queen, [hatchery])
        game.turn(2)
        game.read("then one unqueued", [hatchery])
        game.order(queen, [hatchery], queued=True)
        game.turn(2)
        game.read("then one queued", [hatchery])
        game.act(*(game.command(AbilityId.CANCEL_LAST, [hatchery]) for _ in range(3)))

    trials.append(game.trial("a hatchery training a queen given more queens", queens))

    def lairs(trial: Trial) -> None:
        game.create(UnitTypeId.SPAWNING_POOL, game.spot(game.toward(8), 2))
        hatcheries = [game.create(UnitTypeId.HATCHERY, game.spot(game.toward(12), 3))[0] for _ in range(2)]
        for each in hatcheries:
            game.order(queen, [each])
        game.turn(2)
        game.order(AbilityId.HATCHERY_MORPH_LAIR, [hatcheries[0]])
        game.order(AbilityId.HATCHERY_MORPH_LAIR, [hatcheries[1]], queued=True)
        trial.notes["given"] = ["lair unqueued", "lair queued"]
        game.turn(2)
        game.read("just after", hatcheries)
        game.turn(820)
        game.read("820 steps later, the queen's time up", hatcheries)

    trials.append(game.trial("hatcheries training a queen given a lair", lairs))

    def inject(trial: Trial) -> None:
        game.create(UnitTypeId.SPAWNING_POOL, game.spot(game.toward(8), 2))
        (other,) = game.create(UnitTypeId.HATCHERY, game.spot(game.toward(12), 3))
        game.order(queen, [other])
        (injector,) = game.create(UnitTypeId.QUEEN, _at(other) + (3, 0))
        game.set_energy(200, [injector])
        game.turn(2)
        game.order(AbilityId.QUEEN_INJECT, [injector], other)
        game.turn(16)
        game.read("inject given", [other, injector])

    trials.append(game.trial("a hatchery training a queen injected", inject))

    def larvae(trial: Trial) -> None:
        (larva,) = game.own(UnitTypeId.LARVA)[:1]
        drone = RawAbilityId.LarvaTrain_Drone
        game.act(game.command(drone, [larva]), game.command(drone, [larva]))
        game.turn(2)
        game.read("a larva given two drones in one request", [larva])
        trial.notes["drones and eggs"] = len(game.own(UnitTypeId.DRONE)), len(game.own(UnitTypeId.EGG))

    trials.append(game.trial("a larva given two drones", larvae, clear=False))

    def research(trial: Trial) -> None:
        chambers = [game.create(UnitTypeId.EVOLUTION_CHAMBER, game.spot(game.toward(8), 2))[0] for _ in range(2)]
        game.order(AbilityId.EVOLUTION_CHAMBER_RESEARCH_MELEE_WEAPONS_1, [chambers[0]])
        game.order(AbilityId.EVOLUTION_CHAMBER_RESEARCH_RANGE_WEAPONS_1, [chambers[1]])
        game.turn(2)
        game.order(AbilityId.EVOLUTION_CHAMBER_RESEARCH_GROUND_ARMOR_1, [chambers[0]])
        game.order(AbilityId.EVOLUTION_CHAMBER_RESEARCH_RANGE_WEAPONS_2, [chambers[1]], queued=True)
        game.turn(2)
        game.read("armor given the first unqueued and the second queued", chambers)

    trials.append(game.trial("evolution chambers researching given another research", research))
    return trials


def _protoss_production(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    (nexus,) = game.own(UnitTypeId.NEXUS)[:1]
    probe = AbilityId.NEXUS_TRAIN_PROBE

    def probes(trial: Trial) -> None:
        game.order(probe, [nexus])
        game.turn(2)
        game.read("one probe", [nexus])
        game.order(probe, [nexus])
        game.turn(2)
        game.read("then one unqueued", [nexus])
        game.order(probe, [nexus], queued=True)
        game.turn(2)
        game.read("then one queued", [nexus])
        game.set_energy(200, [nexus])
        game.turn(1)
        game.order(AbilityId.NEXUS_CHRONO_BOOST, [nexus], nexus)
        game.turn(2)
        game.read("then chrono boosted by itself", [nexus])
        game.act(*(game.command(AbilityId.CANCEL_LAST, [nexus]) for _ in range(3)))

    trials.append(game.trial("a nexus training a probe given more probes and chrono boost", probes))

    def powered(unit_type: UnitTypeId, count: int) -> list[raw_pb2.Unit]:
        spot = game.spot(game.toward(12), 1)
        game.create(UnitTypeId.PYLON, spot)
        return [game.create(unit_type, game.spot(spot, 2))[0] for _ in range(count)]

    def gateways(trial: Trial) -> None:
        gates = powered(UnitTypeId.GATEWAY, 2)
        for gate in gates:
            game.order(AbilityId.GATEWAY_TRAIN_ZEALOT, [gate])
        game.turn(2)
        game.order(AbilityId.GATEWAY_MORPH_WARP_GATE, [gates[0]])
        game.order(AbilityId.GATEWAY_MORPH_WARP_GATE, [gates[1]], queued=True)
        trial.notes["given"] = ["warp gate unqueued", "warp gate queued"]
        game.turn(2)
        game.read("just after", gates)
        game.turn(620)
        game.read("620 steps later, the zealot's time up", gates)

    trials.append(game.trial("gateways training a zealot given the warp gate morph", gateways))

    def research(trial: Trial) -> None:
        forges = powered(UnitTypeId.FORGE, 2)
        game.order(AbilityId.FORGE_RESEARCH_GROUND_WEAPONS_1, [forges[0]])
        game.order(AbilityId.FORGE_RESEARCH_SHIELDS_1, [forges[1]])
        game.turn(2)
        game.order(AbilityId.FORGE_RESEARCH_GROUND_ARMOR_1, [forges[0]])
        game.order(AbilityId.FORGE_RESEARCH_SHIELDS_2, [forges[1]], queued=True)
        game.turn(2)
        game.read("armor given the first unqueued and the second queued", forges)

    trials.append(game.trial("forges researching given another research", research))
    return trials


# --- 3, 4, 5 and 9. Requests, reports, points, the camera, autocast and a request's size


def _requests(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    start = game.toward(8)
    far, near, aside = game.toward(24), game.toward(16), start.towards(game.home, 6)
    move = AbilityId.MOVE

    def marine() -> raw_pb2.Unit:
        return game.create(UnitTypeId.MARINE, start)[0]

    def two_moves(trial: Trial) -> None:
        unit = marine()
        game.act(game.command(move, [unit], far), game.command(move, [unit], near))
        game.turn(1)
        game.read("after moves to far, then near", [unit])

    trials.append(game.trial("two unqueued moves to one marine in one request", two_moves))

    def then_queued(trial: Trial) -> None:
        unit = marine()
        game.act(game.command(move, [unit], far), game.command(move, [unit], near, queued=True))
        game.turn(1)
        game.read("after a move to far, then one to near queued", [unit])

    trials.append(game.trial("an unqueued move, then a queued one, in one request", then_queued))

    def queued_first(trial: Trial) -> None:
        unit = marine()
        game.order(move, [unit], aside)
        game.turn(2)
        game.act(game.command(move, [unit], far, queued=True), game.command(move, [unit], near))
        game.turn(1)
        game.read("moving aside, after a move to far queued, then one to near", [unit])

    trials.append(game.trial("a queued move, then an unqueued one, in one request", queued_first))

    def stims(trial: Trial) -> None:
        first, second = marine(), marine()
        game.act(game.command(RawAbilityId.Effect_Stim_Marine, [first]), game.command(move, [first], far))
        game.act(game.command(move, [second], far), game.command(RawAbilityId.Effect_Stim_Marine, [second]))
        game.turn(1)
        game.read("the first stimmed, then moved; the second moved, then stimmed", [first, second])

    trials.append(game.trial("stim and a move in one request, each way round", stims))

    def same_tag(trial: Trial) -> None:
        unit = marine()
        game.act(game.command(move, [unit.tag, unit.tag], far))
        game.turn(1)
        game.read("after one move naming it twice", [unit])

    trials.append(game.trial("one command naming the same marine twice", same_tag))

    def mixed_group(trial: Trial) -> None:
        marines = game.create(UnitTypeId.MARINE, start, count=3)
        (depot,) = game.create(UnitTypeId.SUPPLY_DEPOT, game.spot(game.toward(12), 1))
        game.order(move, [*marines, depot], far)
        game.turn(1)
        game.read("after one move to all four", [*marines, depot])

    trials.append(game.trial("three marines and a supply depot given one move", mixed_group))

    def cannot(trial: Trial) -> None:
        dead = marine()
        game.kill([dead])
        (enemy,) = game.create(UnitTypeId.SCV, start + (3, 0), owner=game.enemy)
        trial.notes["given"] = ["a dead marine's tag", "an enemy SCV's tag", "a tag never used"]
        game.order(move, [dead.tag], far)
        game.order(move, [enemy.tag], far)
        game.order(move, [(1 << 32) + 12345], far)
        live = marine()
        game.act(game.command(move, [dead.tag, live.tag], far))
        trial.notes["then"] = "the dead marine and a live one given one move"
        game.turn(1)
        game.read("after", [live, enemy])

    trials.append(game.trial("moves given to units that cannot take them", cannot))

    def fogged(trial: Trial) -> None:
        site = game.toward(40)
        # The pylon is made where a marine of this player's can see it, since only what is seen is found made.
        (scout,) = game.create(UnitTypeId.MARINE, site + (0, -4))
        (pylon,) = game.create(UnitTypeId.PYLON, site, owner=game.enemy)
        seen = game.unit(pylon.tag)
        trial.notes["seen tag"] = pylon.tag
        trial.notes["seen as"] = None if seen is None else raw_pb2.DisplayType.Name(seen.display_type)
        game.kill([scout])
        game.until(lambda: pylon.tag not in game.units or game.units[pylon.tag].display_type == _SNAPSHOT, limit=200)
        snapshot = next(
            (
                unit
                for unit in game.units.values()
                if unit.display_type == _SNAPSHOT and _at(unit).distance_to(_at(pylon)) < 0.5
            ),
            None,
        )
        trial.notes["snapshot tag"] = None if snapshot is None else snapshot.tag
        by_seen, by_snapshot = marine(), marine()
        trial.notes["given"] = ["attack by the tag seen", "attack by the snapshot's tag"]
        game.order(AbilityId.ATTACK, [by_seen], pylon.tag)
        game.order(AbilityId.ATTACK, [by_snapshot], snapshot.tag if snapshot is not None else 0)
        game.turn(1)
        game.read("after", [by_seen, by_snapshot])
        game.turn(48)
        game.read("48 steps later", [by_seen, by_snapshot])
        game.kill([pylon.tag, *([snapshot.tag] if snapshot is not None else [])])

    trials.append(game.trial("attacks at an enemy pylon out of sight", fogged))

    def odd_targets(trial: Trial) -> None:
        stop, walk, stim = marine(), marine(), marine()
        (scv,) = game.own(UnitTypeId.SCV)[:1]
        trial.notes["given"] = ["stop at a point", "move at nothing", "stim at a point", "build a depot at a unit"]
        game.order(AbilityId.STOP, [stop], far)
        game.order(move, [walk])
        game.order(RawAbilityId.Effect_Stim_Marine, [stim], far)
        game.order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [scv], stop)
        game.turn(1)
        game.read("after", [stop, walk, stim, scv])

    trials.append(game.trial("orders with the wrong kind of target", odd_targets))

    def again(trial: Trial) -> None:
        unit, idle = marine(), marine()
        game.order(move, [unit], far)
        game.turn(4)
        game.read("moving", [unit])
        trial.notes["given"] = ["the same move again", "stop to an idle marine", "hold position twice"]
        game.order(move, [unit], far)
        game.order(AbilityId.STOP, [idle])
        game.turn(1)
        game.read("after", [unit, idle])
        game.order(AbilityId.HOLD_POSITION, [idle])
        game.turn(2)
        game.order(AbilityId.HOLD_POSITION, [idle])
        game.turn(1)
        game.read("after hold position twice", [idle])

    trials.append(game.trial("orders that change nothing", again))

    def nearly(trial: Trial) -> None:
        units = [marine() for _ in range(4)]
        for unit in units:
            game.order(move, [unit], far)
        game.turn(4)
        trial.notes["given"] = [
            "the move 1/4096 off",
            "the move 1/2048 off",
            "the move again, queued",
            "Move_Move",
        ]
        game.order(move, [units[0]], far + (1 / 4096, 0))
        game.order(move, [units[1]], far + (1 / 2048, 0))
        game.order(move, [units[2]], far, queued=True)
        game.order(RawAbilityId.Move_Move, [units[3]], far)
        game.turn(1)
        game.read("after", units)

    trials.append(game.trial("moves nearly the same as the one a marine has", nearly))

    def attack_again(trial: Trial) -> None:
        site = game.spot(game.toward(14), 1)
        (unit,) = game.create(UnitTypeId.MARINE, site.towards(game.home, 4))
        (pylon,) = game.create(UnitTypeId.PYLON, site, owner=game.enemy)
        game.order(AbilityId.ATTACK, [unit], pylon)
        game.turn(8)
        game.order(AbilityId.ATTACK, [unit], pylon)
        game.turn(1)
        game.read("after the same attack again", [unit])

    trials.append(game.trial("a marine attacking a pylon given the same attack again", attack_again))

    def second_again(trial: Trial) -> None:
        unit = marine()
        game.act(game.command(move, [unit], near), game.command(move, [unit], far, queued=True))
        game.turn(2)
        game.read("with two moves", [unit])
        game.order(move, [unit], far)
        game.turn(1)
        game.read("given its second, unqueued", [unit])

    trials.append(game.trial("a marine with a queued move given that move unqueued", second_again))

    def queue_lost(trial: Trial) -> None:
        unit = marine()
        game.act(
            game.command(move, [unit], near),
            game.command(move, [unit], far, queued=True),
            game.command(move, [unit], aside, queued=True),
        )
        game.turn(2)
        game.read("with three moves", [unit])
        game.order(move, [unit], near)
        game.turn(1)
        game.read("given the first again, unqueued", [unit])

    trials.append(game.trial("a marine with queued moves given its first again", queue_lost))

    def points(trial: Trial) -> None:
        unit = marine()
        fine = Point((int(far.x) + 0.123456, int(far.y) + 0.987654))
        close = Point((fine.x + 0.001, fine.y))
        trial.notes["asked"] = [[fine.x, fine.y], [close.x, close.y]]
        game.order(move, [unit], fine)
        game.turn(2)
        game.read("sent to the fine point", [unit])
        game.order(move, [unit], close)
        game.turn(2)
        game.read("sent 0.001 further", [unit])
        # A depot's footprint is even and a barracks' odd, each asked for off the grid.
        builders = game.own(UnitTypeId.SCV)[:2]
        asked: dict[str, list[float]] = {}
        for builder, (label, ability, half) in zip(
            builders,
            (("depot", AbilityId.SCV_BUILD_SUPPLY_DEPOT, 1), ("barracks", AbilityId.SCV_BUILD_SUPPLY_DEPOT, 2)),
            strict=True,
        ):
            tile = game.spot(game.toward(18), half)
            off_grid = Point((int(tile.x) + 0.3, int(tile.y) + 0.7))
            asked[label] = [off_grid.x, off_grid.y]
            game.order(ability, [builder], off_grid)
        trial.notes["structures asked at"] = asked
        game.turn(2)
        game.read("SCVs sent to build a depot and a barracks off the grid", builders)
        game.order(AbilityId.STOP, builders)

    trials.append(game.trial("points kept to what precision", points))

    def camera(trial: Trial) -> None:
        game.camera(game.toward(20))
        game.turn(2)
        game.camera(game.home)
        game.turn(2)

    trials.append(game.trial("the camera moved away and back", camera))

    def autocast(trial: Trial) -> None:
        (scv,) = game.own(UnitTypeId.SCV)[:1]
        toggle = raw_pb2.ActionRawToggleAutocast(ability_id=RawAbilityId.Effect_Repair_SCV, unit_tags=[scv.tag])
        game.act(sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(toggle_autocast=toggle)))
        game.turn(2)
        game.read("after", [scv])

    trials.append(game.trial("an SCV's repair set to autocast", autocast))

    def many(trial: Trial) -> None:
        marines = game.create(UnitTypeId.MARINE, start, count=50)
        commands = [game.command(move, [unit], far if i % 2 else near) for i in range(10) for unit in marines]
        verdicts = game.act(*commands)
        trial.verdicts[-1] = [f"{len(verdicts)} verdicts", *sorted(set(verdicts))]
        trial.notes["sent"] = len(commands)
        game.turn(1)
        trial.notes["reported"] = sum(1 for entry in trial.reported if entry.get("kind") == "command")
        trial.reported.clear()

    trials.append(game.trial("500 commands in one request", many))
    return trials


# --- 6. What re-sending an order costs

# How often an order is re-sent: never, every step, and every few.
_CADENCES: tuple[tuple[str, int | None], ...] = (("once", None), ("every step", 1), ("every 4 steps", 4))


def _repeats(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    attack_cadences = (*_CADENCES, ("every 16 steps", 16))

    sites = [game.spot(game.toward(14 + 6 * index), 1) for index, _ in enumerate(attack_cadences)]

    def attacks(trial: Trial) -> None:
        # Each cadence stands at each site once, so a marine's position is told apart from its cadence.
        damage: dict[str, list[float]] = {label: [] for label, _ in attack_cadences}
        reports: dict[str, int] = dict.fromkeys(damage, 0)
        for turn in range(len(sites)):
            placed = [sites[(index + turn) % len(sites)] for index in range(len(attack_cadences))]
            # Each marine is made first, so it sees its pylon made; the pylons are made in one request, so every marine
            # opens fire in the same step.
            marines = [game.create(UnitTypeId.MARINE, site.towards(game.home, 4))[0] for site in placed]
            pylons = _made_together(game, UnitTypeId.PYLON, placed, owner=game.enemy)
            life = {pylon.tag: pylon.health + pylon.shield for pylon in pylons}
            reported = len(trial.reported)
            for unit, pylon in zip(marines, pylons, strict=True):
                game.order(AbilityId.ATTACK, [unit], pylon)
            for step in range(1, 897):
                game.turn(1)
                for unit, pylon, (_, every) in zip(marines, pylons, attack_cadences, strict=True):
                    if every and step % every == 0:
                        game.order(AbilityId.ATTACK, [unit], pylon)
            for unit, pylon, (label, _) in zip(marines, pylons, attack_cadences, strict=True):
                damage[label].append(round(life[pylon.tag] - _life(game, pylon.tag), 1))
                reports[label] += sum(
                    1
                    for entry in trial.reported[reported:]
                    if entry.get("ability") == "attack_Attack" and unit.tag in entry.get("units", [])  # type: ignore[operator]
                )
            game.kill([*marines, *pylons])
        trial.notes["damage over 896 steps, at each site in turn"] = damage
        trial.notes["damage in all"] = {label: round(sum(dealt), 1) for label, dealt in damage.items()}
        trial.notes["attacks reported"] = reports
        _summarize(trial)

    trials.append(game.trial("marines attacking pylons, their attacks re-sent, each cadence at each site", attacks))

    def moves(trial: Trial) -> None:
        covered: dict[str, float] = {}
        for label, every in _CADENCES:
            (unit,) = game.create(UnitTypeId.MARINE, game.toward(6))
            origin = _at(unit)
            destination = origin.towards(game.middle, 40)
            game.order(AbilityId.MOVE, [unit], destination)
            for step in range(1, 113):
                game.turn(1)
                if every and step % every == 0:
                    game.order(AbilityId.MOVE, [unit], destination)
            covered[label] = round(_at(game.units[unit.tag]).distance_to(origin), 2)
            game.kill([unit])
        trial.notes["distance over 112 steps"] = covered
        _summarize(trial)

    trials.append(game.trial("a marine moving, its move re-sent", moves))

    def gathers(trial: Trial) -> None:
        scvs = game.own(UnitTypeId.SCV)
        field = _nearest_field(game)
        worker, others = scvs[0], scvs[1:]
        game.order(AbilityId.MOVE, others, game.home.towards(_at(field), -10))

        def doing(name: str) -> bool:
            unit = game.unit(worker.tag)
            return unit is not None and bool(unit.orders) and _name(unit.orders[0].ability_id) == name

        cadences: tuple[tuple[str, int | None, Callable[[], bool]], ...] = (
            ("once", None, lambda: True),
            ("every step", 1, lambda: True),
            ("every 16 steps", 16, lambda: True),
            ("every step while it gathers", 1, lambda: doing("Harvest_Gather_SCV")),
            ("every step while it returns cargo", 1, lambda: doing("Harvest_Return_SCV")),
        )
        mined: dict[str, int] = {}
        reports: dict[str, str] = {}
        for label, every, when in cadences:
            game.order(RawAbilityId.Harvest_Gather_SCV, [worker], field)
            game.turn(224)
            before, reported = game.minerals, len(trial.reported)
            sent = 0
            for step in range(1, 1345):
                game.turn(1)
                if every and step % every == 0 and when():
                    game.order(RawAbilityId.Harvest_Gather_SCV, [worker], field)
                    sent += 1
            mined[label] = game.minerals - before
            reports[label] = f"{len(trial.reported) - reported} of {sent} re-sent"
        trial.notes["minerals over 1344 steps"] = mined
        trial.notes["reports"] = reports
        _summarize(trial)

    trials.append(game.trial("an SCV mining, its gather re-sent", gathers, clear=False))
    return trials


def _made_together(game: _Game, unit_type: UnitTypeId, sites: Sequence[Point], *, owner: int) -> list[raw_pb2.Unit]:
    """One `unit_type` for `owner` at each of `sites`, all made in one request, in the order of `sites`."""
    before = set(game.units)
    game.sandbox.debug(*(game.sandbox.create(unit_type, owner, site) for site in sites))

    def made() -> list[raw_pb2.Unit]:
        return [unit for tag, unit in game.units.items() if tag not in before and unit.unit_type == unit_type.game_id]

    game.until(lambda: len(made()) >= len(sites), limit=32)
    game.made.update(unit.tag for unit in made())
    return [min(made(), key=lambda unit: _at(unit).distance_to(site)) for site in sites]


def _summarize(trial: Trial) -> None:
    """Shorten a long trial's record to its distinct verdicts and its first few reports."""
    trial.verdicts = [sorted({verdict for verdicts in trial.verdicts for verdict in verdicts})]
    trial.reported = trial.reported[:6]


def _depot_site(game: _Game, trial: Trial) -> Point:
    """A far-off site the game says a depot can go up on now, so only the minerals are in question."""
    site = _placeable_site(game, AbilityId.SCV_BUILD_SUPPLY_DEPOT, game.toward(32))
    trial.notes["site"] = [site.x, site.y]
    return site


def _placeable_site(game: _Game, build: AbilityId, near: Point) -> Point:
    """A site nearest `near` that the game says the 2 by 2 structure `build` puts up can go up on now."""
    site = game.spot(near, 1) + (0.5, 0.5)
    while not game.sandbox.placeable(build.game_id, [site])[0]:
        site = game.spot(near, 1) + (0.5, 0.5)
    return site


def _watch_build(game: _Game, trial: Trial, builder: raw_pb2.Unit, site: Point, *, mining: bool) -> None:
    """Every 16 steps for 608, record the minerals, `builder`'s distance from `site`, its orders, and the progress of a
    depot there. Unless `mining`, every other SCV that takes up work is stopped, so no minerals come in."""
    watched: list[tuple[int, int, float, list[str], float | None]] = []
    for _ in range(38):
        game.turn(16)
        if not mining and (busy := [u for u in game.own(UnitTypeId.SCV) if u.tag != builder.tag and u.orders]):
            game.order(AbilityId.STOP, busy)
        unit = game.units[builder.tag]
        there = next((u for u in game.own(UnitTypeId.SUPPLY_DEPOT) if _at(u).distance_to(site) < 1), None)
        progress = None if there is None else round(there.build_progress, 2)
        orders = [_name(order.ability_id) for order in unit.orders]
        watched.append((game.step, game.minerals, round(_at(unit).distance_to(site), 1), orders, progress))
    trial.notes["step, minerals, builder's distance, its orders, depot"] = watched
    game.read("608 steps later", [builder])


def _nearest_field(game: _Game) -> raw_pb2.Unit:
    fields = [unit for unit in game.units.values() if "MINERAL_FIELD" in _type_name(unit.unit_type)]
    return min(fields, key=lambda unit: _at(unit).distance_to(game.home))


def _life(game: _Game, tag: int) -> float:
    unit = game.unit(tag)
    return 0.0 if unit is None else unit.health + unit.shield


# --- 7. Action errors


def _errors(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    (center,) = game.own(UnitTypeId.COMMAND_CENTER)[:1]
    train_scv = AbilityId.COMMAND_CENTER_TRAIN_SCV
    depot = AbilityId.SCV_BUILD_SUPPLY_DEPOT

    def minerals_short(trial: Trial) -> None:
        trial.notes["minerals"] = game.minerals
        game.order(train_scv, [center])
        game.order(train_scv, [center])
        game.order(train_scv, [center], queued=True)
        trial.notes["given"] = ["an SCV", "another unqueued", "another queued"]
        game.turn(2)
        game.read("after", [center])
        game.turn(300)
        game.read("300 steps later", [center])

    trials.append(game.trial("SCVs ordered with the 50 minerals the game starts with", minerals_short, clear=False))

    def paid(trial: Trial) -> None:
        game.until(lambda: game.minerals >= 100, steps=16, limit=6000)
        builder, *others = game.own(UnitTypeId.SCV)
        site = _depot_site(game, trial)
        # The rest stop mining, so that no minerals come in meanwhile.
        game.order(AbilityId.STOP, others)
        trial.notes["minerals before the depot"] = game.minerals
        game.order(depot, [builder], site)
        game.order(train_scv, [center])
        _watch_build(game, trial, builder, site, mining=False)
        game.order(RawAbilityId.Harvest_Gather_SCV, others, _nearest_field(game))

    trials.append(game.trial("a depot ordered far off, then an SCV with the minerals left", paid, clear=False))

    def queued_build(trial: Trial, *, short: bool) -> None:
        game.until(lambda: game.minerals >= 100, steps=16, limit=6000)
        builder, *others = game.own(UnitTypeId.SCV)
        site = _depot_site(game, trial)
        game.order(AbilityId.STOP, others)
        if short:
            # SCVs are queued until fewer minerals are left than a depot costs.
            while game.minerals >= 100 and len(game.units[center.tag].orders) < 5:
                game.order(train_scv, [center])
                game.turn(1)
        trial.notes["minerals before the orders"] = game.minerals
        # Behind the command center first, so the builder takes a while to reach the site.
        waypoint = game.home.towards(game.middle, -10)
        game.act(game.command(AbilityId.MOVE, [builder], waypoint), game.command(depot, [builder], site, queued=True))
        if short:
            # The rest mine again, so that minerals come in while the builder is on its way.
            game.order(RawAbilityId.Harvest_Gather_SCV, others, _nearest_field(game))
        _watch_build(game, trial, builder, site, mining=short)
        if not short:
            game.order(RawAbilityId.Harvest_Gather_SCV, others, _nearest_field(game))

    trials.append(
        game.trial(
            "a move, then a depot queued behind it, with the minerals for it",
            lambda t: queued_build(t, short=False),
            clear=False,
        )
    )
    trials.append(
        game.trial(
            "a move, then a depot queued behind it, with too few minerals, and mining meanwhile",
            lambda t: queued_build(t, short=True),
            clear=False,
        )
    )

    def supply_short(trial: Trial) -> None:
        # Every depot is killed, so the command center's 15 is the cap.
        game.kill(game.own(UnitTypeId.SUPPLY_DEPOT, UnitTypeId.SUPPLY_DEPOT_LOWERED))
        game.until(lambda: game.minerals >= 300, steps=16, limit=6000)
        trial.notes["supply"] = list(game.supply)
        game.act(*(game.command(train_scv, [center], queued=True) for _ in range(5)))
        game.turn(2)
        game.read("5 SCVs queued", [center])
        game.turn(1500)
        game.read("1500 steps later", [center])

    trials.append(game.trial("5 SCVs queued with too little supply left", supply_short, clear=False))

    def blocked(trial: Trial, blocker: UnitTypeId, owner: int) -> None:
        game.until(lambda: game.minerals >= 100, steps=16, limit=6000)
        site = game.spot(game.toward(18), 1) + (0.5, 0.5)
        (builder,) = game.own(UnitTypeId.SCV)[:1]
        game.order(depot, [builder], site)
        game.until(lambda: _at(game.units[builder.tag]).distance_to(site) < 4, limit=600)
        (standing,) = game.create(blocker, site, owner=owner)
        if owner == game.player:
            game.order(AbilityId.HOLD_POSITION, [standing])
        game.turn(48)
        game.read("48 steps after the blocker came", [builder, standing])
        game.turn(192)
        game.read("240 steps after", [builder, standing])
        game.kill([standing])

    trials.append(
        game.trial(
            "a depot's site stood on by an enemy SCV", lambda t: blocked(t, UnitTypeId.SCV, game.enemy), clear=False
        )
    )
    trials.append(
        game.trial(
            "a depot's site stood on by a marine of this player's, holding position",
            lambda t: blocked(t, UnitTypeId.MARINE, game.player),
            clear=False,
        )
    )

    return trials


def _spell_errors(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    storm = AbilityId.HIGH_TEMPLAR_STORM
    start = game.toward(10)

    def drained(trial: Trial) -> None:
        (templar,) = game.create(UnitTypeId.HIGH_TEMPLAR, start)
        game.set_energy(75, [templar])
        game.turn(2)
        destination = start.towards(game.middle, 8)
        game.order(AbilityId.MOVE, [templar], destination)
        game.order(storm, [templar], destination.towards(game.middle, 4), queued=True)
        # Not 0, which a debug command reads as the maximum.
        game.set_energy(1, [templar])
        game.turn(2)
        game.read("moving, a storm queued, its energy gone", [templar])
        game.until(lambda: not game.units[templar.tag].orders, limit=400)
        game.read("done", [templar])

    trials.append(game.trial("a storm queued behind a move, the energy gone meanwhile", drained))

    def group(trial: Trial, energies: tuple[float, float]) -> None:
        templars = game.create(UnitTypeId.HIGH_TEMPLAR, start, count=2)
        for templar, energy in zip(templars, energies, strict=True):
            game.set_energy(energy, [templar])
        game.turn(2)
        game.read("before", templars)
        game.order(storm, templars, start.towards(game.middle, 5))
        game.turn(2)
        game.read("just after", templars)
        game.turn(48)
        game.read("48 steps later", templars)

    trials.append(game.trial("two templar given one storm", lambda t: group(t, (75, 75))))
    trials.append(game.trial("two templar given one storm, one of them without energy", lambda t: group(t, (1, 75))))
    trials.append(game.trial("two templar given one storm, the second with more energy", lambda t: group(t, (75, 150))))

    def group_build(trial: Trial) -> None:
        probes = game.create(UnitTypeId.PROBE, start, count=2)
        site = game.spot(game.toward(16), 1)
        game.order(AbilityId.PROBE_BUILD_PYLON, probes, site)
        game.turn(2)
        game.read("just after", probes)
        game.turn(120)
        game.read("120 steps later", probes)
        trial.notes["pylons at the site"] = sum(
            1 for unit in game.own(UnitTypeId.PYLON) if _at(unit).distance_to(site) < 1.5
        )

    trials.append(game.trial("two probes given one pylon to build", group_build))
    return trials


# --- 8. Realtime


def _realtime(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    (center,) = game.own(UnitTypeId.COMMAND_CENTER)[:1]
    (scv,) = game.own(UnitTypeId.SCV)[:1]

    def watch(trial: Trial, give: Callable[[], None], shows: Callable[[], bool]) -> None:
        for attempt in range(5):
            game.turn(8)
            sent = game.step
            reported = len(trial.reported)
            give()
            seen: list[dict[str, object]] = []
            for _ in range(10):
                game.turn(1)
                new = trial.reported[reported:]
                reported = len(trial.reported)
                seen.append({"step": game.step, "shows": shows(), "reported": [entry["step"] for entry in new]})
            trial.notes[f"attempt {attempt}, sent after step {sent}"] = seen

    def moves(trial: Trial) -> None:
        points = [game.toward(6), game.home.towards(game.middle, -6)]
        index = [0]

        def give() -> None:
            index[0] += 1
            game.order(AbilityId.MOVE, [scv], points[index[0] % 2])

        def shows() -> bool:
            unit = game.unit(scv.tag)
            target = points[index[0] % 2]
            return unit is not None and any(
                order.ability_id == RawAbilityId.Move_Move
                and Point((order.target_world_space_pos.x, order.target_world_space_pos.y)).distance_to(target) < 0.1
                for order in unit.orders
            )

        watch(trial, give, shows)

    trials.append(game.trial("an SCV moved, in a realtime game", moves, clear=False))

    def trains(trial: Trial) -> None:
        count = [0]

        def give() -> None:
            count[0] = len(game.units[center.tag].orders)
            game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [center])

        def shows() -> bool:
            return len(game.units[center.tag].orders) > count[0]

        watch(trial, give, shows)

    trials.append(game.trial("an SCV trained, in a realtime game", trains, clear=False))
    return trials


# --- 9. Cancels, add-ons and how much a structure holds

_CANCEL_LAST = AbilityId.CANCEL_LAST
_TRAIN_SCV = AbilityId.COMMAND_CENTER_TRAIN_SCV
_MARINE = AbilityId.BARRACKS_TRAIN_MARINE
_REAPER = AbilityId.BARRACKS_TRAIN_REAPER
_ORBITAL = AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND


def _cancels(game: _Game, tag: int, count: int) -> list[sc2api_pb2.Action]:
    return [game.command(_CANCEL_LAST, [tag]) for _ in range(count)]


def _queues(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    # What an orbital command needs.
    game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 3))
    tech_lab = RawAbilityId.Build_TechLab_Barracks

    def barracks(count: int) -> list[raw_pb2.Unit]:
        # Room on the right for an add-on.
        return [game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 4))[0] for _ in range(count)]

    def ready(each: raw_pb2.Unit) -> list[list[object]]:
        """From the step `each`'s add-on reads finished, a marine each step until one is taken, then cancelled."""
        game.until(lambda: _add_on_finished(game, each.tag), limit=2400)
        watched: list[list[object]] = []
        for _ in range(32):
            trains = [_raw_name(a) for a in game.sandbox.offered([each.tag])[each.tag] if "Train" in _raw_name(a)]
            orders = [_order(order) for order in game.units[each.tag].orders]
            verdict = game.order(_MARINE, [each])
            watched.append([game.step, orders, trains, verdict])
            game.turn(1)
            if verdict == "Success":
                break
        game.order(_CANCEL_LAST, [each])
        game.turn(2)
        return watched

    def limits(trial: Trial) -> None:
        paired, labbed, plain = barracks(3)
        game.order(RawAbilityId.Build_Reactor_Barracks, [paired])
        game.order(tech_lab, [labbed])
        # The tech lab finishes first.
        for each, label in ((labbed, "with a tech lab"), (paired, "with a reactor")):
            trial.notes[f"{label}: step, orders, trains offered and a marine's verdict, from its add-on finished"] = (
                ready(each)
            )
        cases = ((paired, "with a reactor"), (labbed, "with a tech lab"), (plain, "without an add-on"))
        offered = game.sandbox.offered(each.tag for each, _ in cases)
        for each, label in cases:
            add_on = _add_on(game, each.tag)
            trial.notes[f"{label}: its add-on, and the trains it is offered"] = [
                None if add_on is None else [_type_name(add_on.unit_type), add_on.build_progress],
                [_raw_name(ability) for ability in offered[each.tag] if "Train" in _raw_name(ability)],
            ]
            trial.notes[f"{label}: 10 marines in one step"] = [game.order(_MARINE, [each]) for _ in range(10)]
            game.turn(2)
            game.read(f"{label}, 10 marines given in one step", [each])
            game.act(*_cancels(game, each.tag, 10))
            game.turn(2)
            stepped: list[str] = []
            for _ in range(10):
                stepped.append(game.order(_MARINE, [each]))
                game.turn(1)
            trial.notes[f"{label}: 10 marines one a step"] = stepped
            game.read(f"{label}, 10 marines given one a step", [each])
            game.act(*_cancels(game, each.tag, 10))
        (center,) = game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(12), 3))
        game.act(*(game.command(_TRAIN_SCV, [center]) for _ in range(7)))
        game.turn(2)
        game.read("a command center given 7 SCVs in one request", [center])

    # First, while there is room near the main base.
    trials.append(
        game.trial("barracks watched from their add-on finished, given 10 marines, and a command center 7 SCVs", limits)
    )

    def offered(trial: Trial) -> None:
        (each,) = barracks(1)
        (center,) = game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(12), 3))
        (bay,) = game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(8), 2))
        structures = [each, center, bay]
        game.order(_MARINE, [each])
        game.order(_TRAIN_SCV, [center])
        game.order(AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, [bay])
        game.turn(2)
        game.read("each making something", structures)
        trial.notes["cancels offered"] = {
            _type_name(game.units[tag].unit_type): [_raw_name(a) for a in abilities if "ancel" in _raw_name(a)]
            for tag, abilities in game.sandbox.offered(unit.tag for unit in structures).items()
        }

    trials.append(
        game.trial("the cancels a barracks, a command center and a bay making something are offered", offered)
    )

    def which(trial: Trial) -> None:
        tried = (
            RawAbilityId.Cancel_Last,
            RawAbilityId.Cancel_Slot,
            RawAbilityId.Cancel_Queue5,
            RawAbilityId.CancelSlot_Queue5,
            RawAbilityId.Cancel_QueueCancelToSelection,
            RawAbilityId.CancelSlot_QueueCancelToSelection,
            RawAbilityId.Cancel,
        )
        pattern = (_MARINE, _REAPER, _MARINE, _REAPER, _MARINE)
        trial.notes["queued"] = [_name(ability) for ability in pattern]
        for ability, each in zip(tried, barracks(len(tried)), strict=True):
            game.act(*(game.command(train, [each]) for train in pattern))
            game.turn(2)
            game.read(f"before {_raw_name(ability)}", [each])
            game.order(ability, [each])
            game.turn(2)
            game.read(f"given {_raw_name(ability)}", [each])

    trials.append(
        game.trial("barracks with a marine, a reaper, a marine, a reaper and a marine given each cancel", which)
    )

    def beyond(trial: Trial) -> None:
        busy, idle = barracks(2)
        game.act(game.command(_MARINE, [busy]), game.command(_MARINE, [busy]))
        game.turn(2)
        trial.notes["given"] = [
            "three cancels in one request to a barracks training two marines",
            "a cancel to an idle one",
        ]
        game.act(*_cancels(game, busy.tag, 3))
        game.order(_CANCEL_LAST, [idle])
        game.turn(2)
        game.read("after", [busy, idle])

    trials.append(game.trial("more cancels than a barracks has marines", beyond))

    def full(trial: Trial) -> None:
        each, roomy = barracks(2)
        game.act(*(game.command(_MARINE, [each]) for _ in range(5)))
        game.act(*(game.command(_MARINE, [roomy]) for _ in range(4)))
        game.turn(2)
        game.read("5 marines and 4", [each, roomy])
        trial.notes["given"] = [
            "a cancel, then a marine, in one request to the one with 5",
            "a cancel, then a reaper, in one request to the one with 4",
            "a marine to the one with 5, a step later",
        ]
        game.act(game.command(_CANCEL_LAST, [each]), game.command(_MARINE, [each]))
        game.act(game.command(_CANCEL_LAST, [roomy]), game.command(_REAPER, [roomy]))
        game.turn(1)
        game.read("after the requests", [each, roomy])
        game.order(_MARINE, [each])
        game.turn(1)
        game.read("a marine a step later", [each])

    trials.append(game.trial("barracks with 5 marines and with 4 given a cancel and one more", full))

    def morph_after(trial: Trial) -> None:
        centers = [game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(12), 3))[0] for _ in range(3)]
        for each in centers:
            game.act(game.command(_TRAIN_SCV, [each]), game.command(_TRAIN_SCV, [each]))
        game.turn(2)
        game.read("each training two SCVs", centers)
        first, second, third = centers
        trial.notes["given"] = [
            "two cancels, then the orbital",
            "one cancel, then the orbital",
            "the orbital, then two cancels",
            "then the orbital again to each, a step later",
        ]
        game.act(*_cancels(game, first.tag, 2), game.command(_ORBITAL, [first]))
        game.act(*_cancels(game, second.tag, 1), game.command(_ORBITAL, [second]))
        game.act(game.command(_ORBITAL, [third]), *_cancels(game, third.tag, 2))
        game.turn(1)
        game.read("after the requests", centers)
        for each in centers:
            game.order(_ORBITAL, [each])
        game.turn(2)
        game.read("the orbital again, a step later", centers)

    trials.append(
        game.trial("command centers training two SCVs given cancels and an orbital in one request", morph_after)
    )

    def add_ons(trial: Trial) -> None:
        busy, queued, idle, cleared = barracks(4)
        for each in (busy, queued, cleared):
            game.order(_MARINE, [each])
        game.turn(2)
        trial.notes["given"] = [
            "a tech lab to one training a marine",
            "a tech lab queued to one training a marine",
            "a tech lab to an idle one",
            "a cancel, then a tech lab, in one request to one training a marine",
            "then a tech lab to that one again, a step later",
        ]
        game.order(tech_lab, [busy])
        game.order(tech_lab, [queued], queued=True)
        game.order(tech_lab, [idle])
        game.act(game.command(_CANCEL_LAST, [cleared]), game.command(tech_lab, [cleared]))
        game.turn(1)
        game.read("after the requests", [busy, queued, idle, cleared])
        game.order(tech_lab, [cleared])
        game.turn(2)
        game.read("a tech lab again, a step later", [cleared])
        game.turn(420)
        game.read("420 steps later, a marine's time up", [busy, queued, idle, cleared])
        trial.notes["add-ons"] = [
            _type_name(add_on.unit_type) if (add_on := _add_on(game, each.tag)) is not None else None
            for each in (busy, queued, idle, cleared)
        ]

    trials.append(game.trial("barracks given a tech lab", add_ons))
    return trials


def _refunds(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    (center,) = game.own(UnitTypeId.COMMAND_CENTER)[:1]
    # What an orbital command needs.
    game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 3))
    # Command centers whose SCVs soak up leftover minerals, so a trial starts with as few as it asks for.
    sinks = [game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(14), 3))[0] for _ in range(3)]

    def mine_until(amount: int) -> None:
        """Mine until there are `amount` minerals, then stop, so that no more come in."""
        game.order(RawAbilityId.Harvest_Gather_SCV, game.own(UnitTypeId.SCV), _nearest_field(game))
        game.until(lambda: game.minerals >= amount, steps=4, limit=6000)
        game.order(AbilityId.STOP, game.own(UnitTypeId.SCV))
        game.turn(2)

    def spend_below(amount: int) -> None:
        """Queue SCVs in the sinks until fewer than `amount` minerals are left."""
        while game.minerals >= amount:
            sink = next(sink for sink in sinks if len(game.units[sink.tag].orders) < 5)
            game.order(_TRAIN_SCV, [sink])
            game.turn(1)

    def emptied(run: Callable[[Trial], None]) -> Callable[[Trial], None]:
        """`run`, then the sinks and the command center emptied, their minerals back."""

        def then_emptied(trial: Trial) -> None:
            run(trial)
            game.act(*(action for each in (*sinks, center) for action in _cancels(game, each.tag, 5)))

        return then_emptied

    def refund(trial: Trial) -> None:
        mine_until(100)
        game.act(game.command(_TRAIN_SCV, [center]), game.command(_TRAIN_SCV, [center]))
        game.turn(136)
        watched = [(game.step, game.minerals, [_order(order) for order in game.units[center.tag].orders])]
        for _ in range(2):
            game.order(_CANCEL_LAST, [center])
            for _ in range(2):
                game.turn(1)
                watched.append((game.step, game.minerals, [_order(o) for o in game.units[center.tag].orders]))
        trial.notes["step, minerals, orders; a cancel sent after the first and after the third"] = watched

    trials.append(game.trial("two SCVs cancelled, the first half made", emptied(refund), clear=False))

    def train_after(trial: Trial) -> None:
        mine_until(200)
        game.act(*(game.command(_TRAIN_SCV, [center]) for _ in range(4)))
        game.turn(2)
        spend_below(50)
        game.read("4 SCVs queued", [center])
        trial.notes["given"] = ["a cancel, then an SCV, in one request", "an SCV, a step later"]
        minerals = [game.minerals]
        game.act(game.command(_CANCEL_LAST, [center]), game.command(_TRAIN_SCV, [center]))
        game.turn(1)
        minerals.append(game.minerals)
        game.read("after the request", [center])
        game.order(_TRAIN_SCV, [center])
        game.turn(1)
        minerals.append(game.minerals)
        game.read("an SCV a step later", [center])
        trial.notes["minerals before, after the request, a step later"] = minerals

    trials.append(
        game.trial(
            "a command center with 4 SCVs and too few minerals for another given a cancel and one",
            emptied(train_after),
            clear=False,
        )
    )

    def orbital_after(trial: Trial) -> None:
        (idle,) = game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(14), 3))
        mine_until(250)
        game.act(*(game.command(_TRAIN_SCV, [center]) for _ in range(5)))
        game.turn(2)
        spend_below(50)
        game.read("5 SCVs queued, and an idle command center", [center, idle])
        trial.notes["given"] = [
            "5 cancels to the one training, then the orbital to the idle one, in one request",
            "the orbital, a step later",
        ]
        minerals = [game.minerals]
        game.act(*_cancels(game, center.tag, 5), game.command(_ORBITAL, [idle]))
        game.turn(1)
        minerals.append(game.minerals)
        game.read("after the request", [center, idle])
        game.order(_ORBITAL, [idle])
        game.turn(1)
        minerals.append(game.minerals)
        game.read("the orbital a step later", [idle])
        trial.notes["minerals before, after the request, a step later"] = minerals

    trials.append(
        game.trial(
            "an idle command center given an orbital with too few minerals, after 5 cancels to another, in one request",
            emptied(orbital_after),
        )
    )
    return trials


# --- 10. What a producer's other abilities do to what it is making


# Not given to a structure making something: what makes something, which the production sweeps measured; a cancel,
# which removes the work by design; and the right-click, which stands for whatever the game picks.
_NOT_BESIDE = ("Smart", "Cancel")
# What stands beside a structure put to work, so nothing it is given has to walk or look far: a worker, a caster for
# what only a unit with energy takes, and a structure of the race, the target of a supply drop or a Chrono Boost, which
# also powers a protoss structure.
_BESIDE_AIMS = {
    Race.TERRAN: (UnitTypeId.SCV, UnitTypeId.GHOST, UnitTypeId.SUPPLY_DEPOT),
    Race.PROTOSS: (UnitTypeId.PROBE, UnitTypeId.SENTRY, UnitTypeId.PYLON),
    Race.ZERG: (UnitTypeId.DRONE, UnitTypeId.QUEEN, UnitTypeId.SPAWNING_POOL),
}


def _puts_to_work(game: _Game, structure: UnitTypeId) -> AbilityId | None:
    """The ability that sets `structure` making something, or `None` where it makes nothing.

    The first by name: a ghost for a barracks, a mothership for a nexus. The sweep plays under `tech_tree` for this;
    without it the structure is offered neither and the trial records that it made nothing.
    """
    works = sorted(
        row.id.name
        for row in game.data.abilities.values()
        if structure in row.performers and row.command_behavior is CommandBehavior.QUEUES
    )
    return AbilityId[works[0]] if works else None


def _structure_abilities(game: _Game, race: Race) -> list[Trial]:
    """Give each structure of `race` that makes something every ability it is offered that makes nothing, while it is
    making something. NachOS treats all of these as leaving a structure's orders alone, having seen only two."""
    trials: list[Trial] = []
    structures = [
        row.id
        for row in sorted(game.data.units.values(), key=lambda row: row.id.name)
        if row.race is race and Attribute.STRUCTURE in row.attributes and row.id not in game.form_of
    ]
    for structure in structures:
        work = _puts_to_work(game, structure)
        if work is None:
            continue
        pad = game.spot(game.toward(12), 5)
        made = game.create(structure, pad)
        if not made:
            continue
        offered = game.sandbox.offered([made[0].tag]).get(made[0].tag, [])
        game.kill(made)
        for ability in offered:
            curated = AbilityId.get(ability)
            row = game.data.abilities.get(curated) if curated is not None else None
            if row is None or row.products or any(part in _raw_name(ability) for part in _NOT_BESIDE):
                continue
            label = f"{structure.name} making something given {_name(ability)}"
            trials.append(game.trial(label, partial(_beside, game, structure, work, ability, pad, race=race)))
    return trials


def _beside(
    game: _Game, structure: UnitTypeId, work: AbilityId, ability: int, pad: Point, trial: Trial, *, race: Race
) -> None:
    """Set `structure` working with `work`, give it `ability` on top, and read what became of its work."""
    aim_kind = game.aims.get(ability, _NOTHING)
    wants_unit = aim_kind in (_UNIT, _POINT_OR_UNIT)
    # Beside it, whatever it may be given: targets for aimed abilities, and what an untargeted one finds for itself,
    # such as the units a command center loads.
    requests = [(structure, game.player, pad)]
    requests += [(kind, game.player, pad + (3, -3 + 3 * index)) for index, kind in enumerate(_BESIDE_AIMS[race])]
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    # A step for the pylon's power to reach the structure; a gateway is offered nothing without it.
    game.turn(2)
    maker = next((unit for unit in made if unit.unit_type == structure.game_id), None)
    if maker is None:
        trial.notes["class"] = "not made"
        return
    game.set_energy(200, [maker])
    trial.notes["put to work by"] = work.name
    if (started := game.order(work, [maker])) != "Success":
        trial.notes["class"] = f"made nothing: {started}"
        return
    game.turn(2)
    before = game.read("making", [maker])[0]
    aims: list[Target] = []
    if aim_kind in (_NOTHING, _POINT_OR_NOTHING):
        aims.append(None)
    if wants_unit:
        aims += [unit.tag for unit in made if unit.tag != maker.tag]
    if aim_kind in (_POINT, _POINT_OR_UNIT, _POINT_OR_NOTHING):
        aims.append(_at(maker) + (0, 4))
    verdict = "no aim"
    for aim in aims:
        verdict = game.order(ability, [maker], aim)
        if verdict == "Success":
            trial.notes["aim"] = "nothing" if aim is None else "point" if isinstance(aim, Point) else "unit"
            break
    after: list[dict[str, object]] = []
    last = 0
    for at in _READS:
        game.turn(at - last)
        last = at
        after.append(game.read(f"{at} after", [maker])[0])
    trial.notes["class"] = _still_making(verdict, before, after)


def _making(read: dict[str, object], work: str) -> tuple[int, float | None] | None:
    """The position of `work` in the read unit's orders and its progress, or `None` where the unit is not carrying it
    out. Progress is `None` where the order has not started, which the game leaves out."""
    orders = read.get("orders")
    if not isinstance(orders, list):
        return None
    for place, order in enumerate(orders):
        if not isinstance(order, dict) or order.get("ability") != work:
            continue
        progress = order.get("progress")
        return place, float(progress) if isinstance(progress, int | float) else None
    return None


def _still_making(verdict: str, before: dict[str, object], after: Sequence[dict[str, object]]) -> str:
    """What an ability left of a structure's work, from the reads before and after it.

    Every read is checked, so an ability that goes ahead of the work is told from one that removes it: the first says
    so, and whether the work survived behind it.
    """
    if verdict != "Success":
        return f"refused: {verdict}"
    orders = before.get("orders")
    if not isinstance(orders, list) or not orders or not isinstance(first := orders[0], dict):
        return "was making nothing"
    work = str(first.get("ability"))
    was = _making(before, work)
    assert was is not None
    ahead = False
    for read in after:
        if read.get("gone"):
            return "gone"
        now = _making(read, work)
        if now is None:
            return "goes first, and the work is gone" if ahead else "stops making"
        if was[1] is not None and (now[1] is None or now[1] + 1e-6 < was[1]):
            return "starts over"
        ahead = ahead or now[0] > was[0]
    return "goes first, and the work goes on" if ahead else "goes on making"


# --- 11. The half of a toggle that turns one off


# Each toggle a mobile unit is offered: the on half, which #42 saw the unit keep moving through, and the off half,
# offered only once the on half has taken.
_TOGGLES = (
    (UnitTypeId.BANELING, AbilityId.BANELING_ATTACK_STRUCTURES_ON, AbilityId.BANELING_ATTACK_STRUCTURES_OFF),
    (UnitTypeId.BANSHEE, RawAbilityId.Behavior_CloakOn_Banshee, RawAbilityId.Behavior_CloakOff_Banshee),
    (UnitTypeId.GHOST, RawAbilityId.Behavior_CloakOn_Ghost, RawAbilityId.Behavior_CloakOff_Ghost),
    (UnitTypeId.GHOST, RawAbilityId.Behavior_HoldFireOn_Ghost, RawAbilityId.Behavior_HoldFireOff_Ghost),
    (UnitTypeId.ORACLE, AbilityId.ORACLE_PULSAR_BEAM_ON, AbilityId.ORACLE_PULSAR_BEAM_OFF),
    (UnitTypeId.OVERLORD, AbilityId.OVERLORD_CREEP_ON, AbilityId.OVERLORD_CREEP_OFF),
)


def _toggles_off(game: _Game, race: Race) -> list[Trial]:
    """Turn each of `race`'s toggles on while its unit moves, then off, and read what its move became."""
    trials: list[Trial] = []
    for performer, on, off in _TOGGLES:
        if game.data.units[performer].race is not race:
            continue
        pad = game.spot(game.toward(12), 4)
        label = f"{performer.name} moving given {off.name} after {on.name}"
        trials.append(game.trial(label, partial(_toggled, game, performer, on, off, pad)))
    return trials


def _toggled(game: _Game, performer: UnitTypeId, on: Ability, off: Ability, pad: Point, trial: Trial) -> None:
    """Send `performer` off, turn `on` while it moves, then turn it `off`, and class what each half left of its move.

    Both halves are classed, not only the off one: some toggles' on half is offered under a name the `keeps` sweep
    skips, such as the baneling's attack on structures.
    """
    made = game.create(performer, pad)
    if not made:
        trial.notes["class"] = "not made"
        return
    mover = made[0]
    game.set_energy(200, [mover])
    destination = _at(mover).towards(game.middle, _MOVE_DISTANCE)
    game.order(AbilityId.MOVE, [mover], destination)
    game.turn(2)
    game.read("moving", [mover])
    moving = game.unit(mover.tag)
    shown = [_Shown.of(order) for order in moving.orders] if moving is not None else []
    move = next((order for order in shown if "MOVE" in order.ability), None)

    def given(half: Ability, label: str) -> tuple[str, list[float | None]]:
        """Give `half` and return how it left the move, and the distance left at each read."""
        verdict = game.order(half, [mover])
        orders: list[list[_Shown] | None] = []
        distances: list[float | None] = []
        last = 0
        for at in _READS:
            game.turn(at - last)
            last = at
            game.read(f"{at} after {label}", [mover])
            seen = game.unit(mover.tag)
            orders.append(None if seen is None else [_Shown.of(order) for order in seen.orders])
            distances.append(None if seen is None else round(_at(seen).distance_to(destination), 1))
        return _class(verdict, move, orders), distances

    trial.notes["on: class"], trial.notes["on: distance left"] = given(on, on.name)
    offered = game.sandbox.offered([mover.tag]).get(mover.tag, [])
    trial.notes["the off half is offered"] = _game_id_of(off) in offered
    trial.notes["class"], trial.notes["distance left"] = given(off, off.name)


# --- 12. When supply is charged


def _supply(game: _Game) -> list[Trial]:
    """Play under a real supply cap, and find when the game takes supply for what it is asked to make."""
    trials: list[Trial] = []

    def watched(tag: int, steps: int, *, every: int = 1) -> list[list[object]]:
        """The supply and what the structure `tag` is making, at each read."""
        seen: list[list[object]] = []
        for _ in range(steps):
            unit = game.unit(tag)
            seen.append([game.step, *game.supply, None if unit is None else [_order(o) for o in unit.orders]])
            game.turn(every)
        return seen

    def crowd(trial: Trial, leaving: int) -> None:
        """Fill the supply with marines made by debug command until `leaving` is left under the cap."""
        used, cap = game.supply
        wanted = int(cap - used) - leaving
        if wanted > 0:
            game.create(UnitTypeId.MARINE, game.spot(game.toward(16), 3), count=wanted)
        trial.notes["supply filled to"] = list(game.supply)

    def queued(trial: Trial) -> None:
        # The barracks stands before the supply is filled, so the supply left under the cap is what it will be when the
        # marines are ordered.
        (each,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 4))
        crowd(trial, leaving=2)
        used, cap = game.supply
        trial.notes["supply before"] = [used, cap]
        trial.notes["marines given"] = [game.order(_MARINE, [each]) for _ in range(5)]
        game.read("given five marines with two supply left", [each])
        trial.notes["step, used, cap, orders"] = watched(each.tag, 64, every=8)

    trials.append(game.trial("a barracks given five marines with two supply left", queued))

    def full(trial: Trial) -> None:
        (each,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 4))
        crowd(trial, leaving=0)
        used, cap = game.supply
        trial.notes["supply before"] = [used, cap]
        trial.notes["marines given"] = [game.order(_MARINE, [each]) for _ in range(3)]
        game.read("given three marines with none left", [each])
        trial.notes["step, used, cap, orders"] = watched(each.tag, 48, every=8)

    trials.append(game.trial("a barracks given three marines with no supply left", full))

    def cancelled(trial: Trial) -> None:
        (each,) = game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(12), 3))
        before = list(game.supply)
        game.act(game.command(_TRAIN_SCV, [each]), game.command(_TRAIN_SCV, [each]))
        game.turn(4)
        training = list(game.supply)
        game.read("training two SCVs", [each])
        game.order(_CANCEL_LAST, [each])
        game.turn(4)
        game.read("one cancelled", [each])
        trial.notes["supply before, training two, after a cancel"] = [before, training, list(game.supply)]

    trials.append(game.trial("two SCVs trained and one cancelled, and the supply each took", cancelled))
    return trials


# --- 13. How much a structure holds, and what makes without a queue


def _terran_slots(game: _Game) -> list[Trial]:
    """How many of a reactored structure's queue are made at once, and how deep a research structure's queue goes."""
    trials: list[Trial] = []
    # What a factory and a starport need, built rather than waived with `tech_tree`, which has a barracks without an
    # add-on train two at once.
    game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 3))
    game.create(UnitTypeId.FACTORY, game.spot(game.toward(8), 3))

    def paired(structure: UnitTypeId, add_on: Ability, train: Ability) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            (each,) = game.create(structure, game.spot(game.toward(12), 6))
            game.order(add_on, [each])
            # A structure with no room beside it lifts off to build its add-on elsewhere, which takes a while.
            game.until(lambda: _add_on_finished(game, each.tag), steps=16, limit=4800)
            game.until(lambda: _game_id_of(train) in game.sandbox.offered([each.tag])[each.tag], limit=64)
            trial.notes["10 given in one step"] = [game.order(train, [each]) for _ in range(10)]
            game.turn(2)
            game.read("10 given in one step", [each])
            seen: list[list[object]] = []
            for _ in range(48):
                unit = game.unit(each.tag)
                seen.append([game.step, None if unit is None else [_order(order) for order in unit.orders]])
                game.turn(8)
            trial.notes["step and orders, eight steps apart"] = seen

        return run

    for structure, add_on, train in (
        (UnitTypeId.BARRACKS, RawAbilityId.Build_Reactor_Barracks, _MARINE),
        (UnitTypeId.FACTORY, RawAbilityId.Build_Reactor_Factory, AbilityId.FACTORY_TRAIN_HELLION),
        (UnitTypeId.STARPORT, RawAbilityId.Build_Reactor_Starport, AbilityId.STARPORT_TRAIN_VIKING),
    ):
        label = f"a {structure.name.lower()} with a reactor given 10 to make, watched until they are made"
        trials.append(game.trial(label, paired(structure, add_on, train)))

    trials.append(
        game.trial(
            "an engineering bay given five researches at once",
            partial(
                _research_depth,
                game,
                UnitTypeId.ENGINEERING_BAY,
                (
                    AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1,
                    AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_ARMOR_1,
                    AbilityId.ENGINEERING_BAY_RESEARCH_BUILDING_ARMOR,
                    AbilityId.ENGINEERING_BAY_RESEARCH_HISEC_AUTO_TRACKING,
                    AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_2,
                ),
            ),
        )
    )
    return trials


def _research_depth(game: _Game, structure: UnitTypeId, researches: Sequence[AbilityId], trial: Trial) -> None:
    """Give `structure` every research at once, and read how many of them it takes."""
    at = game.spot(game.toward(8), 3)
    requests = [(structure, game.player, at)]
    if game.data.units[structure].needs_power:
        requests.append((UnitTypeId.PYLON, game.player, at + (0, 4)))
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    game.turn(4)
    each = next((unit for unit in made if unit.unit_type == structure.game_id), None)
    if each is None:
        trial.notes["class"] = "not made"
        return
    trial.notes["given"] = {ability.name: game.order(ability, [each]) for ability in researches}
    game.turn(2)
    game.read("given every research at once", [each])
    offered = game.sandbox.offered([each.tag]).get(each.tag, [])
    trial.notes["researches offered after"] = [_raw_name(a) for a in offered if "Research" in _raw_name(a)]


def _zerg_slots(game: _Game) -> list[Trial]:
    """What a larva takes instead of a queue, and how deep an evolution chamber goes."""
    trials: list[Trial] = []
    (hatchery,) = game.own(UnitTypeId.HATCHERY)[:1]

    def larva(trial: Trial) -> None:
        if not game.until(lambda: bool(game.own(UnitTypeId.LARVA)), limit=400):
            trial.notes["class"] = "no larva"
            return
        one = game.own(UnitTypeId.LARVA)[0]
        trial.notes["offered"] = [
            _raw_name(a) for a in game.sandbox.offered([one.tag]).get(one.tag, []) if "Train" in _raw_name(a)
        ]
        trial.notes["three morphs in one request"] = game.act(
            game.command(AbilityId.LARVA_MORPH_DRONE, [one]),
            game.command(AbilityId.LARVA_MORPH_OVERLORD, [one]),
            game.command(AbilityId.LARVA_MORPH_DRONE, [one]),
        )
        game.turn(2)
        game.read("the larva given three morphs at once", [one])
        game.turn(16)
        game.read("16 steps later", [one])

    def spread(trial: Trial) -> None:
        if not game.until(lambda: len(game.own(UnitTypeId.LARVA)) >= 3, limit=800):
            trial.notes["class"] = "too few larvae"
        larvae = game.own(UnitTypeId.LARVA)
        trial.notes["larvae"] = len(larvae)
        trial.notes["a drone to each, and two over"] = [
            game.order(AbilityId.LARVA_MORPH_DRONE, [each]) for each in (*larvae, *larvae[:2])
        ]
        game.turn(2)
        game.read("a drone to each larva, and two over", [*larvae, hatchery])

    # Before the trial that spends a larva, since a hatchery regrows them slowly.
    trials.append(game.trial("a drone ordered on every larva, and two more", spread, clear=False))
    trials.append(game.trial("one larva given three morphs in one request", larva, clear=False))

    trials.append(
        game.trial(
            "an evolution chamber given every research at once",
            partial(
                _research_depth,
                game,
                UnitTypeId.EVOLUTION_CHAMBER,
                (
                    AbilityId.EVOLUTION_CHAMBER_RESEARCH_MELEE_WEAPONS_1,
                    AbilityId.EVOLUTION_CHAMBER_RESEARCH_RANGE_WEAPONS_1,
                    AbilityId.EVOLUTION_CHAMBER_RESEARCH_GROUND_ARMOR_1,
                    AbilityId.EVOLUTION_CHAMBER_RESEARCH_MELEE_WEAPONS_2,
                ),
            ),
        )
    )
    return trials


def _protoss_slots(game: _Game) -> list[Trial]:
    """What a warp gate takes instead of a queue, and how deep a forge goes."""
    trials: list[Trial] = []

    def warping(trial: Trial) -> None:
        pad = game.spot(game.toward(12), 4)
        made = game.sandbox.spawn(
            [(UnitTypeId.PYLON, game.player, pad + (0, 5)), (UnitTypeId.WARP_GATE, game.player, pad)]
        )
        game.made.update(unit.tag for unit in made)
        game.turn(4)
        gate = next((unit for unit in made if unit.unit_type == UnitTypeId.WARP_GATE.game_id), None)
        if gate is None:
            trial.notes["class"] = "not made"
            return
        offered = game.sandbox.offered([gate.tag]).get(gate.tag, [])
        trial.notes["warp-ins offered"] = [_raw_name(a) for a in offered if "Warp" in _raw_name(a)]
        zealot = AbilityId.WARP_GATE_WARP_IN_ZEALOT
        trial.notes["two warp-ins in one request"] = game.act(
            game.command(zealot, [gate], pad + (2, 0)), game.command(zealot, [gate], pad + (-2, 0))
        )
        game.turn(2)
        game.read("a warp gate given two warp-ins", [gate])
        game.turn(16)
        game.read("16 steps later", [gate])

    trials.append(game.trial("a warp gate given two warp-ins in one request", warping))

    trials.append(
        game.trial(
            "a forge given every research at once",
            partial(
                _research_depth,
                game,
                UnitTypeId.FORGE,
                (
                    AbilityId.FORGE_RESEARCH_GROUND_WEAPONS_1,
                    AbilityId.FORGE_RESEARCH_GROUND_ARMOR_1,
                    AbilityId.FORGE_RESEARCH_SHIELDS_1,
                    AbilityId.FORGE_RESEARCH_GROUND_WEAPONS_2,
                ),
            ),
        )
    )
    return trials


# --- A warp gate's wait, and a larva's morph given to its hatchery


_WARP_INS = (
    (AbilityId.WARP_GATE_WARP_IN_ZEALOT, UnitTypeId.ZEALOT),
    (AbilityId.WARP_GATE_WARP_IN_STALKER, UnitTypeId.STALKER),
    (AbilityId.WARP_GATE_WARP_IN_ADEPT, UnitTypeId.ADEPT),
    (AbilityId.WARP_GATE_WARP_IN_SENTRY, UnitTypeId.SENTRY),
    (AbilityId.WARP_GATE_WARP_IN_HIGH_TEMPLAR, UnitTypeId.HIGH_TEMPLAR),
    (AbilityId.WARP_GATE_WARP_IN_DARK_TEMPLAR, UnitTypeId.DARK_TEMPLAR),
)
# Where a warp-in goes, from the pylon that powers it.
_WARP_SPOTS = ((3.5, 0.0), (-3.5, 0.0), (3.5, -3.0))


def _warp_gate_cooldown(game: _Game) -> list[Trial]:
    """How long a warp gate waits between warp-ins, what the game answers a warp-in during the wait and whether it
    charges for one, and whether anything a bot can read shows the gate ready."""
    for requirement in (UnitTypeId.CYBERNETICS_CORE, UnitTypeId.TEMPLAR_ARCHIVE, UnitTypeId.DARK_SHRINE):
        pad = game.spot(game.toward(8), 3)
        made = game.sandbox.spawn([(UnitTypeId.PYLON, game.player, pad + (0, 3)), (requirement, game.player, pad)])
        game.made.update(unit.tag for unit in made)
    # Observed before the first trial, which would otherwise take them for its own and kill them once done.
    game.turn(4)
    return [
        game.trial(f"a warp gate warping in {unit_type.name} every step", partial(_warping, game, ability, unit_type))
        for ability, unit_type in _WARP_INS
    ]


def _warping(game: _Game, ability: AbilityId, unit_type: UnitTypeId, trial: Trial) -> None:
    """Give a fresh warp gate a warp-in of `unit_type` every step until three are taken, reading the gate each step."""
    pad = game.spot(game.toward(16), 4)
    made = game.sandbox.spawn([(UnitTypeId.WARP_GATE, game.player, pad), (UnitTypeId.PYLON, game.player, pad + (0, 5))])
    game.made.update(unit.tag for unit in made)
    game.turn(4)
    gate = next((unit for unit in made if unit.unit_type == UnitTypeId.WARP_GATE.game_id), None)
    pylon = next((unit for unit in made if unit.unit_type == UnitTypeId.PYLON.game_id), None)
    if gate is None or pylon is None:
        trial.notes["class"] = "not made"
        return
    spots = [_at(pylon) + offset for offset in _WARP_SPOTS]
    taken: list[int] = []
    rows: list[list[object]] = []
    end = game.step + 2400
    while len(taken) < len(spots) and game.step < end:
        given_at, purse = game.step, game.minerals
        before = {unit.tag for unit in game.own(unit_type)}
        verdict = game.order(ability, [gate], spots[len(taken)])
        game.turn(1)
        new = [unit for unit in game.own(unit_type) if unit.tag not in before]
        now = game.unit(gate.tag)
        ignoring = game.sandbox.offered([gate.tag]).get(gate.tag, [])
        counting = game.sandbox.offered([gate.tag], ignoring_costs=False).get(gate.tag, [])
        rows.append(
            [
                given_at,
                verdict,
                game.minerals - purse,
                bool(new),
                None if now is None else now.is_active,
                [] if now is None else [_buff_name(buff) for buff in now.buff_ids],
                ability.game_id in ignoring,
                ability.game_id in counting,
            ]
        )
        if new:
            taken.append(given_at)
    trial.notes["taken at"] = taken
    trial.notes["steps between"] = [later - earlier for earlier, later in zip(taken, taken[1:], strict=False)]
    trial.notes["answers while waiting"] = sorted({str(row[1]) for row in rows if not row[3]})
    trial.notes["charged while waiting"] = sorted({int(str(row[2])) for row in rows if not row[3]})
    trial.notes[
        "rows (given at, verdict, purse change, taken, active, buffs, offered ignoring costs, counting them)"
    ] = rows


def _larvae(game: _Game) -> list[Trial]:
    """What the game does with a larva's morph given to the hatchery itself."""
    (home,) = game.own(UnitTypeId.HATCHERY)[:1]

    def to_the_hatchery(trial: Trial) -> None:
        larvae = game.own(UnitTypeId.LARVA)
        trial.notes["larvae before"] = len(larvae)
        trial.notes["a drone given to the hatchery"] = game.order(AbilityId.LARVA_MORPH_DRONE, [home])
        game.turn(2)
        game.read("the hatchery and its larvae after", [home, *larvae])
        trial.notes["eggs after"] = len(game.own(UnitTypeId.EGG))

    return [game.trial("a drone's morph given to a hatchery", to_the_hatchery)]


# --- 14. Which cancel a structure part way through something is offered


def _cancels_offered(game: _Game) -> list[Trial]:
    """Ask what each structure part way through something is offered to cancel it, and cancel with that.

    It plays at real prices and records the purse each step, which shows the refund. The refund is the game's own
    rule -- three quarters of a morph, an add-on or a structure going up, and all of a train or a research -- so the
    numbers are a check on it rather than the finding.
    """
    trials: list[Trial] = []
    # What an orbital command and a planetary fortress need.
    game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 3))
    game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(8), 2))

    def purse() -> list[int]:
        return [game.step, game.minerals, game.vespene]

    def cancelling(start: Callable[[], raw_pb2.Unit | None], ability: Ability, wait: int) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            each = start()
            if each is None:
                trial.notes["class"] = "not made"
                return
            spent = [purse()]
            trial.notes["ordered"] = game.order(ability, [each])
            game.turn(1)
            spent.append(purse())
            game.turn(wait)
            spent.append(purse())
            game.read("part way through", [each])
            # The cancel the structure is offered, rather than the one it ought to be.
            offered = game.sandbox.offered([each.tag]).get(each.tag, [])
            cancels = [a for a in offered if "ancel" in _raw_name(a)]
            trial.notes["cancels offered"] = [_raw_name(a) for a in cancels]
            given: dict[str, str] = {}
            for cancel in cancels or [_CANCEL_LAST.game_id]:
                given[_raw_name(cancel)] = verdict = game.order(cancel, [each])
                if verdict == "Success":
                    break
            trial.notes["cancelled"] = given
            for _ in range(4):
                game.turn(1)
                spent.append(purse())
            game.read("after the cancel", [each])
            trial.notes[
                "step, minerals and vespene: before, after the order, part way, then each step after the cancel"
            ] = spent

        return run

    def a(unit_type: UnitTypeId, half: int = 3) -> Callable[[], raw_pb2.Unit | None]:
        def make() -> raw_pb2.Unit | None:
            made = game.create(unit_type, game.spot(game.toward(12), half))
            return made[0] if made else None

        return make

    for label, start, ability, wait in (
        ("a command center morphing into an orbital", a(UnitTypeId.COMMAND_CENTER), _ORBITAL, 40),
        (
            "a command center morphing into a planetary fortress",
            a(UnitTypeId.COMMAND_CENTER),
            AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS,
            40,
        ),
        ("a barracks building a tech lab", a(UnitTypeId.BARRACKS, 4), RawAbilityId.Build_TechLab_Barracks, 40),
        (
            "an engineering bay researching infantry weapons",
            a(UnitTypeId.ENGINEERING_BAY, 2),
            AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1,
            40,
        ),
        ("a command center training an SCV", a(UnitTypeId.COMMAND_CENTER), _TRAIN_SCV, 40),
        # The same morph cancelled most of the way through, to find whether the refund depends on how far it got.
        ("a command center most of the way into an orbital", a(UnitTypeId.COMMAND_CENTER), _ORBITAL, 400),
        ("a command center most of the way through an SCV", a(UnitTypeId.COMMAND_CENTER), _TRAIN_SCV, 240),
    ):
        trials.append(game.trial(f"{label}, cancelled part way through", cancelling(start, ability, wait)))

    def building(
        structure_type: UnitTypeId, build_ability: AbilityId, threshold: float, *, needs_supply_depot: bool = False
    ) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            if needs_supply_depot:
                game.create(UnitTypeId.SUPPLY_DEPOT, game.spot(game.toward(12), 3))
            _part_built(game, purse, structure_type, build_ability, threshold, trial)

        return run

    for threshold, label in ((0.0, "as it starts"), (0.5, "half way up")):
        run_depot = building(UnitTypeId.SUPPLY_DEPOT, AbilityId.SCV_BUILD_SUPPLY_DEPOT, threshold)
        trials.append(game.trial(f"a supply depot cancelled {label}", run_depot))
    # Structures whose three quarters are no whole number, to find which way the refund is rounded: 125 and 150.
    run_engineering_bay = building(UnitTypeId.ENGINEERING_BAY, AbilityId.SCV_BUILD_ENGINEERING_BAY, 0.0)
    trials.append(game.trial("an engineering bay cancelled as it starts", run_engineering_bay))
    run_barracks = building(UnitTypeId.BARRACKS, AbilityId.SCV_BUILD_BARRACKS, 0.0, needs_supply_depot=True)
    trials.append(game.trial("a barracks cancelled as it starts", run_barracks))
    return trials


def _part_built(
    game: _Game,
    purse: Callable[[], list[int]],
    structure_type: UnitTypeId,
    build_ability: AbilityId,
    threshold: float,
    trial: Trial,
) -> None:
    """Have an SCV put up a `structure_type` with `build_ability`, and cancel it once it stands `threshold` of the way
    up."""
    scv = next(iter(game.own(UnitTypeId.SCV)), None)
    if scv is None:
        trial.notes["class"] = "no SCV"
        return

    def standing() -> raw_pb2.Unit | None:
        """The structure going up, once its progress is at least `threshold` and it is not finished."""
        return next(
            (
                unit
                for unit in game.units.values()
                if unit.alliance == _OWN
                and unit.unit_type == structure_type.game_id
                and 0 < unit.build_progress < 1
                and unit.build_progress >= threshold
            ),
            None,
        )

    spent = [purse()]
    given: list[str] = []
    # The game answers `Success` to a placement it will not take and refuses it by action error a step later, so spots
    # are tried until one is built on.
    for attempt in range(3):
        given.append(game.order(build_ability, [scv], game.spot(game.toward(12 + 4 * attempt), 3)))
        if attempt == 0:
            game.turn(2)
            spent.append(purse())
        if game.until(lambda: standing() is not None, steps=8, limit=600):
            break
    trial.notes["ordered"] = given
    under = standing()
    if under is None:
        trial.notes["class"] = "never got there"
        return
    spent.append(purse())
    trial.notes["progress when cancelled"] = round(under.build_progress, 3)
    game.read("part built", [under])
    trial.notes["cancelled"] = game.order(RawAbilityId.Cancel_BuildInProgress, [under])
    for _ in range(4):
        game.turn(1)
        spent.append(purse())
    trial.notes["step, minerals and vespene: before, after the order, part built, then each step after"] = spent


# --- 15. What the game says when a structure making something dies


def _producer_dies(game: _Game) -> list[Trial]:
    """Kill what is making something, and read what the observations after say about what it was making."""
    trials: list[Trial] = []

    def training(trial: Trial) -> None:
        (each,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 3))
        trial.notes["given"] = [game.order(_MARINE, [each]) for _ in range(3)]
        game.turn(8)
        game.read("training three marines", [each])
        game.sandbox.kill([each.tag])
        for at in (1, 2, 8):
            game.turn(at)
            game.read(f"{at} after it died", [each])

    trials.append(game.trial("a barracks training three marines, killed", training))

    def builder(trial: Trial) -> None:
        scv = next((unit for unit in game.own(UnitTypeId.SCV)), None)
        if scv is None:
            trial.notes["class"] = "no SCV"
            return
        at = game.spot(game.toward(16), 3)
        trial.notes["ordered"] = game.order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [scv], at)
        game.turn(2)
        game.read("on its way", [scv])
        game.sandbox.kill([scv.tag])
        for step in (1, 2, 8):
            game.turn(step)
            game.read(f"{step} after it died", [scv])

    trials.append(game.trial("an SCV killed on its way to build", builder))

    # Steps the game took to give up on a build whose site was held. The next trial kills its builder that many steps
    # in, to see whether the error and the death can land in one observation.
    gave_up_after: list[int] = []

    def build_blocked(trial: Trial) -> None:
        """When the game gives up on a build whose site one of this player's units holds position on: the only action
        error a builder has been seen to get (tool `sweep_orders`)."""
        scv = next((unit for unit in game.own(UnitTypeId.SCV)), None)
        if scv is None:
            trial.notes["class"] = "no SCV"
            return
        # Near enough that the builder arrives well inside the watch: an SCV covers about 0.18 a step, so 24 away is
        # 130 steps of walking.
        at = game.spot(game.toward(10), 3)
        (guard,) = game.create(UnitTypeId.MARINE, at)
        game.order(AbilityId.HOLD_POSITION, [guard])
        given = game.step
        trial.notes["ordered"] = game.order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [scv], at)
        for _ in range(60):
            game.turn(4)
            if trial.errors:
                break
        walker = game.unit(scv.tag)
        trial.notes["where it got to"] = None if walker is None else [walker.pos.x, walker.pos.y]
        trial.notes["site"] = [at.x, at.y]
        seen_at = [int(str(error["seen"])) - given for error in trial.errors]
        trial.notes["steps to the error"] = seen_at
        gave_up_after.extend(seen_at)
        game.read("once the game had given up", [scv])

    trials.append(game.trial("an SCV whose site a marine of its own holds", build_blocked))

    def errored_and_killed(trial: Trial) -> None:
        """Whether the game reports an action error for an order whose unit is gone by the same observation."""
        scv = next((unit for unit in game.own(UnitTypeId.SCV)), None)
        if scv is None or not gave_up_after:
            trial.notes["class"] = "no SCV" if scv is None else "the game gave up on nothing to time this by"
            return
        at = game.spot(game.toward(14), 3)
        (guard,) = game.create(UnitTypeId.MARINE, at)
        game.order(AbilityId.HOLD_POSITION, [guard])
        given = game.step
        waiting = max(gave_up_after[0] - 2, 0)
        trial.notes["ordered"] = game.order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [scv], at)
        trial.notes["killed after"] = waiting
        game.turn(waiting)
        game.sandbox.kill([scv.tag])
        seen: list[list[object]] = []
        for _ in range(12):
            game.turn(1)
            alive = any(unit.tag == scv.tag for unit in game.units.values())
            errors = [int(str(error["seen"])) - given for error in trial.errors]
            seen.append([game.step - given, alive, errors])
        trial.notes["step, still listed, errors so far"] = seen

    trials.append(game.trial("an SCV killed as the game gives up on its build", errored_and_killed))
    return trials


# --- 16. Whether the item in the middle of a queue can be cancelled at all


# The interfaces joined with here. The raw interface NachOS plays on has no way to name a queue slot, so the production
# panel is asked instead; `raw_affects_selection` puts an ordered structure into the selection the panel shows. One
# asks for the feature layer and the other does not, to find which the game needs.
_UI_INTERFACE = sc2api_pb2.InterfaceOptions(
    raw=True,
    score=True,
    raw_affects_selection=True,
    feature_layer=sc2api_pb2.SpatialCameraSetup(
        width=24,
        resolution=common_pb2.Size2DI(x=84, y=84),
        minimap_resolution=common_pb2.Size2DI(x=64, y=64),
    ),
)
_SELECTING_INTERFACE = sc2api_pb2.InterfaceOptions(raw=True, score=True, raw_affects_selection=True)
# The slot cancels the game offers no structure; a selection might be all they need.
_SLOT_CANCELS = (
    RawAbilityId.Cancel_Slot,
    RawAbilityId.CancelSlot_Queue5,
    RawAbilityId.CancelSlot_QueueCancelToSelection,
)


def _middle_item(game: _Game, *, panels: bool) -> list[Trial]:
    """Ask the game's production panel to drop the item in the middle of a queue, which no raw ability names.

    The panel is read only when joined with `panels`, since a game joined without the feature layer carries no
    `ui_data`; what a structure is making is read from the structure either way.
    """
    trials: list[Trial] = []

    def panel() -> dict[str, object] | None:
        """What the production panel shows for the selection; only a UI interface carries it."""
        if not panels:
            return None
        ui = game.client.observation().observation.ui_data
        return {
            "building": _type_name(ui.production.unit.unit_type) if ui.production.HasField("unit") else None,
            "queue": [_type_name(unit.unit_type) for unit in ui.production.build_queue],
        }

    def fill(trial: Trial) -> raw_pb2.Unit:
        """A barracks holding five, selected by a rally, which leaves its work untouched."""
        (each,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 3))
        pattern = (_MARINE, _REAPER, _MARINE, _REAPER, _MARINE)
        trial.notes["queued"] = [_name(ability) for ability in pattern]
        trial.notes["given"] = game.act(*(game.command(train, [each]) for train in pattern))
        game.turn(2)
        game.read("five queued", [each])
        trial.notes["selected by a rally"] = game.order(RawAbilityId.Rally_Building, [each], _at(each) + (0, 5))
        game.turn(2)
        return each

    def which(trial: Trial) -> None:
        each = fill(trial)
        trial.notes["the panel before"] = panel()
        remove = ui_pb2.ActionProductionPanelRemoveFromQueue(unit_index=2)
        action = sc2api_pb2.Action(action_ui=ui_pb2.ActionUI(production_panel=remove))
        trial.notes["the third asked to go"] = game.act(action)
        game.turn(2)
        game.read("after the third was asked to go", [each])
        trial.notes["the panel after"] = panel()

    trials.append(game.trial("a barracks holding five, asked through the panel to drop the third", which))

    def selected(trial: Trial) -> None:
        each = fill(trial)
        trial.notes["the panel before"] = panel()
        for ability in _SLOT_CANCELS:
            trial.notes[f"{_raw_name(ability)} to the selected barracks"] = game.order(ability, [each])
            game.turn(2)
            game.read(f"after {_raw_name(ability)}", [each])
        trial.notes["the panel after"] = panel()

    trials.append(game.trial("a barracks holding five, selected, given each slot cancel raw", selected))
    return trials


# --- What an ability does to the order of a unit that cannot move, a transport's, a bunker's and a fortress's


# Each form that holds an order without moving: the unit it is made from, the ability that makes it, and the abilities
# tried on it while it holds one.
_FORMS = (
    (
        UnitTypeId.SIEGE_TANK,
        RawAbilityId.SiegeMode_SiegeMode,
        UnitTypeId.SIEGE_TANK_SIEGED,
        (RawAbilityId.Unsiege_Unsiege,),
    ),
    (
        UnitTypeId.LIBERATOR,
        RawAbilityId.Morph_LiberatorAGMode,
        UnitTypeId.LIBERATOR_SIEGED,
        (RawAbilityId.Morph_LiberatorAAMode,),
    ),
    (
        UnitTypeId.LURKER,
        RawAbilityId.BurrowDown_Lurker,
        UnitTypeId.LURKER_BURROWED,
        (RawAbilityId.BurrowUp_Lurker, RawAbilityId.Behavior_HoldFireOn_Lurker, AbilityId.HOLD_FIRE_ON),
    ),
    (
        UnitTypeId.OBSERVER,
        RawAbilityId.Morph_SurveillanceMode,
        UnitTypeId.OBSERVER_SIEGED,
        (RawAbilityId.Morph_ObserverMode,),
    ),
    (
        UnitTypeId.OVERSEER,
        RawAbilityId.Morph_OversightMode,
        UnitTypeId.OVERSEER_SIEGED,
        (RawAbilityId.Morph_OverseerMode,),
    ),
    (
        UnitTypeId.WARP_PRISM,
        AbilityId.WARP_PRISM_PHASING_MODE,
        UnitTypeId.WARP_PRISM_PHASING,
        (AbilityId.WARP_PRISM_TRANSPORT_MODE,),
    ),
    (
        UnitTypeId.WIDOW_MINE,
        RawAbilityId.BurrowDown_WidowMine,
        UnitTypeId.WIDOW_MINE_BURROWED,
        (RawAbilityId.BurrowUp_WidowMine,),
    ),
)
# The orders a unit is given to hold, in the order tried, until one shows: at the enemy target, or a point off to the
# side.
_HELD = (AbilityId.ATTACK, AbilityId.MOVE, AbilityId.PATROL, AbilityId.HOLD_POSITION)
# Each transport, its passenger, and whether it holds a train rather than a move.
_TRANSPORTS = (
    (
        UnitTypeId.COMMAND_CENTER,
        UnitTypeId.SCV,
        RawAbilityId.UnloadAll_CommandCenter,
        RawAbilityId.CommandCenterTransport_414,
    ),
    (UnitTypeId.MEDIVAC, UnitTypeId.MARINE, RawAbilityId.Unload_Medivac, RawAbilityId.UnloadAllAt_Medivac),
    (UnitTypeId.WARP_PRISM, UnitTypeId.ZEALOT, RawAbilityId.UnloadAll_WarpPrism, RawAbilityId.UnloadAllAt_WarpPrism),
    (
        UnitTypeId.OVERLORD_TRANSPORT,
        UnitTypeId.ZERGLING,
        RawAbilityId.OverlordTransport,
        RawAbilityId.UnloadAllAt_Overlord,
    ),
)


def _held_orders(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for base, morph, form, abilities in _FORMS:
        for ability in abilities:
            label = f"{form.name} holding an order, given {ability.name}"
            trials.append(game.trial(label, partial(_on_a_form, game, base, morph, form, ability)))
    for transport, passenger, unload, unload_at in _TRANSPORTS:
        found = game.trial(
            f"{transport.name} carrying a {passenger.name}: offered",
            partial(_offered_unloads, game, transport, passenger),
        )
        trials.append(found)
        offered = found.notes.get("unloads")
        tried: list[int] = [unload, unload_at, AbilityId.UNLOAD.game_id, AbilityId.UNLOAD_AT.game_id]
        if isinstance(offered, list):
            tried += [ability for ability in offered if isinstance(ability, int) and ability not in tried]
        for ability in tried:
            # An unload at a unit is aimed at the transport itself, which unloads where it is, and else at a point.
            for aim in ("itself", "a point") if game.aims.get(ability) == _POINT_OR_UNIT else ("",):
                label = f"{transport.name} carrying a {passenger.name} and holding an order, given {_name(ability)}"
                label += f" at {aim}" if aim else ""
                trials.append(game.trial(label, partial(_unloading, game, transport, passenger, ability, aim)))
    for first, then in (
        (AbilityId.ATTACK, None),
        (AbilityId.ATTACK, AbilityId.STOP),
        (AbilityId.STOP, None),
    ):
        steps = first.name + (f" then {then.name}" if then is not None else "")
        trials.append(game.trial(f"BUNKER with a MARINE, given {steps}", partial(_bunker, game, first, then)))
        trials.append(game.trial(f"PLANETARY_FORTRESS training, given {steps}", partial(_fortress, game, first, then)))
    return trials


def _aim(game: _Game, ability: Ability | int, unit: Target, point: Point) -> Target:
    """What `ability` is aimed at: `unit` if it takes one, else `point` if it takes one, else nothing."""
    kind = game.aims.get(_game_id_of(ability), _NOTHING)
    if kind == _UNIT:
        return unit
    if kind in (_POINT, _POINT_OR_UNIT):
        return unit if kind == _POINT_OR_UNIT and unit is not None else point
    return None


def _held(game: _Game, tag: int, enemy: int, trial: Trial) -> _Shown | None:
    """Give the unit `tag` each of `_HELD` until a new order shows in its orders, and return that order as shown. A
    sieged or burrowed form shows the ability that made it as its first order throughout, so the new order is found
    as the one that was not there before."""
    for ability in _HELD:
        unit = game.unit(tag)
        if unit is None:
            return None
        before = {_Shown.of(order) for order in unit.orders}
        verdict = game.order(ability, [tag], _aim(game, ability, enemy, _at(unit) + (0, 6)))
        game.turn(2)
        read = game.unit(tag)
        new = [] if read is None else [_Shown.of(order) for order in read.orders if _Shown.of(order) not in before]
        if verdict == "Success" and new:
            trial.notes["held"] = ability.name
            game.read("holding", [tag, enemy])
            return new[0]
    trial.notes["held"] = "nothing shows"
    game.read("holding", [tag, enemy])
    return None


def _kept(verdict: str, held: _Shown | None, orders: Sequence[list[_Shown] | None]) -> str:
    """What an ability left of the `held` order, from the unit's orders read after it."""
    if verdict != "Success":
        return f"refused: {verdict}"
    if held is None:
        return "holds nothing shown"
    if orders[0] is None:
        return "gone"
    if held in orders[0]:
        return "keeps"
    later = any(shown is not None and held in shown for shown in orders[1:])
    return "replaces, then resumes" if later else "replaces"


def _after(
    game: _Game,
    ability: Ability | int,
    tag: int,
    aim: Target,
    held: _Shown | None,
    watched: Sequence[int],
    trial: Trial,
) -> None:
    """Give `ability` to the unit `tag`, read it and `watched` at each of `_READS`, and say what it left of `held`."""
    verdict = game.order(ability, [tag], aim)
    trial.notes["verdict"] = verdict
    orders: list[list[_Shown] | None] = []
    last = 0
    for at in _READS:
        game.turn(at - last)
        last = at
        game.read(f"{at} after", [tag, *watched])
        unit = game.unit(tag)
        orders.append(None if unit is None else [_Shown.of(order) for order in unit.orders])
    trial.notes["class"] = _kept(verdict, held, orders)


def _on_a_form(game: _Game, base: UnitTypeId, morph: Ability, form: UnitTypeId, ability: Ability, trial: Trial) -> None:
    pad = game.spot(game.toward(14), 8)
    # A liberator fires only at ground units in its zone, so its target is an ultralisk of this player's, which
    # stays where it is put, close enough to siege on where the liberator stands; the rest fire at an enemy command
    # center, which fires back at nothing, beyond a sieged tank's least range.
    if form is UnitTypeId.LIBERATOR_SIEGED:
        target_type, owner, offset = UnitTypeId.ULTRALISK, game.player, (4.5, 0)
    else:
        target_type, owner, offset = UnitTypeId.COMMAND_CENTER, game.enemy, (7.5, 0)
    made = game.sandbox.spawn([(base, game.player, pad - (3, 0)), (target_type, owner, pad - (3, 0) + offset)])
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.unit_type == base.game_id), None)
    enemy = next((unit for unit in made if unit.unit_type == target_type.game_id), None)
    if unit is None or enemy is None:
        trial.notes["class"] = "not made"
        return
    game.set_energy(200, [unit])
    trial.notes["morph"] = game.order(morph, [unit], _aim(game, morph, None, _at(enemy)))
    if not game.until(lambda: (now := game.unit(unit.tag)) is not None and now.unit_type == form.game_id, limit=600):
        trial.notes["class"] = f"never became {form.name}"
        return
    game.turn(8)
    held = _held(game, unit.tag, enemy.tag, trial)
    _after(game, ability, unit.tag, _aim(game, ability, enemy.tag, _at(unit) + (0, 3)), held, [enemy.tag], trial)


def _cargo(game: _Game, tag: int) -> int:
    unit = game.unit(tag)
    return unit.cargo_space_taken if unit is not None else -1


def _loaded(game: _Game, transport: UnitTypeId, passenger: UnitTypeId, trial: Trial) -> tuple[int, int] | None:
    """A `transport` of this player's carrying a `passenger`, by their tags, or `None` if it could not be loaded."""
    pad = game.spot(game.toward(12), 4)
    made = game.sandbox.spawn([(transport, game.player, pad), (passenger, game.player, pad + (0, -4))])
    game.made.update(unit.tag for unit in made)
    game.observe()
    carrier = next((unit for unit in made if unit.unit_type == transport.game_id), None)
    rider = next((unit for unit in made if unit.unit_type == passenger.game_id), None)
    if carrier is None or rider is None:
        trial.notes["class"] = "not made"
        return None
    # A command center loads the workers around it; the rest load the unit they are aimed at.
    for ability, units, aim in (
        (AbilityId.LOAD, [carrier], rider),
        (RawAbilityId.LoadAll_CommandCenter, [carrier], None),
        (AbilityId.SMART, [rider], carrier),
    ):
        trial.notes[f"load by {ability.name}"] = game.order(ability, units, aim)
        if game.until(lambda: _cargo(game, carrier.tag) > 0, limit=300):
            return carrier.tag, rider.tag
    trial.notes["class"] = "never loaded"
    return None


def _hold(game: _Game, transport: UnitTypeId, tag: int, trial: Trial) -> _Shown | None:
    """Have the loaded transport `tag` train, if it is a command center or fortress, or move, and return that order as
    shown."""
    if transport in (UnitTypeId.COMMAND_CENTER, UnitTypeId.PLANETARY_FORTRESS):
        trial.notes["holds"] = game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [tag])
        game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [tag], queued=True)
    else:
        unit = game.units[tag]
        trial.notes["holds"] = game.order(AbilityId.MOVE, [tag], _at(unit).towards(game.middle, _MOVE_DISTANCE))
    game.turn(2)
    game.read("holding", [tag])
    now = game.unit(tag)
    return _Shown.of(now.orders[0]) if now is not None and now.orders else None


def _offered_unloads(game: _Game, transport: UnitTypeId, passenger: UnitTypeId, trial: Trial) -> None:
    if (loaded := _loaded(game, transport, passenger, trial)) is None:
        return
    carrier, _ = loaded
    unloads: list[int] = []
    for state in ("standing", "holding"):
        if state == "holding":
            _hold(game, transport, carrier, trial)
        offered = game.sandbox.offered([carrier]).get(carrier, [])
        trial.notes[f"offered {state}"] = [_raw_name(ability) for ability in offered]
        unloads += [ability for ability in offered if "Unload" in _raw_name(ability) and ability not in unloads]
    trial.notes["unloads"] = unloads


def _unloading(
    game: _Game, transport: UnitTypeId, passenger: UnitTypeId, ability: Ability | int, aim: str, trial: Trial
) -> None:
    if (loaded := _loaded(game, transport, passenger, trial)) is None:
        return
    carrier, rider = loaded
    held = _hold(game, transport, carrier, trial)
    trial.notes["cargo before"] = _cargo(game, carrier)
    beside = _at(game.units[carrier]) + (4, 0)
    target = carrier if aim == "itself" else None if aim == "a point" else rider
    _after(game, ability, carrier, _aim(game, ability, target, beside), held, [], trial)
    trial.notes["cargo after"] = _cargo(game, carrier)


def _armed(game: _Game, structure: UnitTypeId, apart: float, trial: Trial) -> tuple[raw_pb2.Unit, raw_pb2.Unit] | None:
    """`structure` of this player's, and `apart` from it an enemy command center, which fires back at nothing."""
    pad = game.spot(game.toward(14), 8)
    own_at, enemy_at = pad - (apart / 2, 0), pad + (apart / 2, 0)
    made = game.sandbox.spawn([(structure, game.player, own_at), (UnitTypeId.COMMAND_CENTER, game.enemy, enemy_at)])
    game.made.update(unit.tag for unit in made)
    game.observe()
    own = next((unit for unit in made if unit.unit_type == structure.game_id and unit.owner == game.player), None)
    enemy = next((unit for unit in made if unit.owner == game.enemy), None)
    trial.notes["made"] = [_type_name(unit.unit_type) for unit in made]
    if own is None or enemy is None:
        trial.notes["class"] = "not made"
        return None
    trial.notes["apart"] = round(_at(own).distance_to(_at(enemy)), 1)
    return own, enemy


def _bunker(game: _Game, first: AbilityId, then: AbilityId | None, trial: Trial) -> None:
    if (armed := _armed(game, UnitTypeId.BUNKER, 7.5, trial)) is None:
        return
    bunker, enemy = armed
    marines = game.create(UnitTypeId.MARINE, _at(bunker) - (3, 0))
    if not marines:
        trial.notes["class"] = "not made"
        return
    trial.notes["load"] = game.order(RawAbilityId.Load_Bunker, [bunker], marines[0])
    if not game.until(lambda: _cargo(game, bunker.tag) > 0, limit=400):
        trial.notes["class"] = "never loaded"
        return
    _two_steps(game, bunker.tag, enemy.tag, first, then, trial)


def _fortress(game: _Game, first: AbilityId, then: AbilityId | None, trial: Trial) -> None:
    if (armed := _armed(game, UnitTypeId.PLANETARY_FORTRESS, 8, trial)) is None:
        return
    fortress, enemy = armed
    trial.notes["trains"] = game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [fortress])
    game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [fortress], queued=True)
    game.turn(2)
    _two_steps(game, fortress.tag, enemy.tag, first, then, trial)


def _two_steps(game: _Game, tag: int, enemy: int, first: AbilityId, then: AbilityId | None, trial: Trial) -> None:
    """Give `first`, then `then` a while later, at `enemy` if they take a unit, reading both units throughout."""
    game.read("before", [tag, enemy])
    for label, ability in (("first", first), ("then", then)):
        if ability is None:
            continue
        trial.notes[label] = game.order(ability, [tag], _aim(game, ability, enemy, _at(game.units[tag])))
        last = 0
        for at in _READS:
            game.turn(at - last)
            last = at
            game.read(f"{at} after {ability.name}", [tag, enemy])


# --- A sieged liberator's order, and what structures and burrowed units do with theirs


def _liberator_orders(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for target, owner in ((UnitTypeId.ULTRALISK, "own"), (UnitTypeId.SIEGE_TANK_SIEGED, "enemy")):
        for wait in (8, 64, 224):
            label = f"LIBERATOR_SIEGED, {wait} steps after sieging, given an attack on an {owner} {target.name}"
            trials.append(game.trial(label, partial(_liberator, game, target, owner == "own", wait)))
    return trials


def _liberator(game: _Game, target_type: UnitTypeId, own: bool, wait: int, trial: Trial) -> None:
    """Siege a liberator on `target_type`, wait `wait` steps, attack it, then unsiege, reading the liberator, the
    target and whatever else stands within 8 throughout."""
    pad = game.spot(game.toward(14), 8)
    made = game.sandbox.spawn(
        [
            (UnitTypeId.LIBERATOR, game.player, pad - (3, 0)),
            (target_type, game.player if own else game.enemy, pad + (1, 0)),
        ]
    )
    game.made.update(unit.tag for unit in made)
    game.observe()
    liberator = next((unit for unit in made if unit.unit_type == UnitTypeId.LIBERATOR.game_id), None)
    target = next((unit for unit in made if unit.unit_type == target_type.game_id), None)
    if liberator is None or target is None:
        trial.notes["class"] = "not made"
        return
    trial.notes["siege"] = game.order(RawAbilityId.Morph_LiberatorAGMode, [liberator], _at(target))
    if not game.until(
        lambda: (now := game.unit(liberator.tag)) is not None and now.unit_type == UnitTypeId.LIBERATOR_SIEGED.game_id,
        limit=600,
    ):
        trial.notes["class"] = "never sieged"
        return
    game.turn(wait)
    near = [tag for tag, unit in game.units.items() if _at(unit).distance_to(pad) < 8 and tag != liberator.tag]
    game.read("sieged", [liberator.tag, *near])
    trial.notes["near"] = [_type_name(game.units[tag].unit_type) for tag in near]
    trial.notes["attack"] = game.order(AbilityId.ATTACK, [liberator], target)
    game.turn(2)
    unit = game.unit(liberator.tag)
    before = [] if unit is None else [_Shown.of(order) for order in unit.orders]
    game.read("attacking", [liberator.tag, target.tag])
    held = next((order for order in before if "ATTACK" in order.ability), None)
    _after(game, RawAbilityId.Morph_LiberatorAAMode, liberator.tag, None, held, [target.tag], trial)


# Structures that make something, what each trains, and whether it needs a pylon beside it.
# Not a gateway: under `tech_tree` it turns itself into a warp gate at once.
_PRODUCERS = (
    (UnitTypeId.BARRACKS, AbilityId.BARRACKS_TRAIN_MARINE, False),
    (UnitTypeId.FACTORY, AbilityId.FACTORY_TRAIN_HELLION, False),
    (UnitTypeId.STARPORT, AbilityId.STARPORT_TRAIN_MEDIVAC, False),
    (UnitTypeId.COMMAND_CENTER, AbilityId.COMMAND_CENTER_TRAIN_SCV, False),
    (UnitTypeId.ORBITAL_COMMAND, AbilityId.COMMAND_CENTER_TRAIN_SCV, False),
    (UnitTypeId.PLANETARY_FORTRESS, AbilityId.COMMAND_CENTER_TRAIN_SCV, False),
    (UnitTypeId.NEXUS, AbilityId.NEXUS_TRAIN_PROBE, False),
    (UnitTypeId.ROBOTICS_FACILITY, AbilityId.ROBOTICS_FACILITY_TRAIN_OBSERVER, True),
    (UnitTypeId.STARGATE, AbilityId.STARGATE_TRAIN_PHOENIX, True),
    (UnitTypeId.HATCHERY, AbilityId.HATCHERY_TRAIN_QUEEN, False),
    (UnitTypeId.LAIR, AbilityId.HATCHERY_TRAIN_QUEEN, False),
    (UnitTypeId.HIVE, AbilityId.HATCHERY_TRAIN_QUEEN, False),
)
# The town halls, whose smart at a mineral field sends what they make to mine it.
_TOWN_HALLS = (UnitTypeId.COMMAND_CENTER, UnitTypeId.NEXUS, UnitTypeId.HATCHERY)
# Structures with a weapon, what they fire at, and whether they need a pylon beside them.
_ARMED = (
    (UnitTypeId.MISSILE_TURRET, UnitTypeId.OVERLORD, False),
    (UnitTypeId.SPORE_CRAWLER, UnitTypeId.OVERLORD, False),
    (UnitTypeId.PHOTON_CANNON, UnitTypeId.COMMAND_CENTER, True),
    (UnitTypeId.SPINE_CRAWLER, UnitTypeId.COMMAND_CENTER, False),
    (UnitTypeId.AUTO_TURRET, UnitTypeId.COMMAND_CENTER, False),
    (UnitTypeId.PLANETARY_FORTRESS, UnitTypeId.COMMAND_CENTER, False),
)
_BURROWED = (
    UnitTypeId.ZERGLING_BURROWED,
    UnitTypeId.ROACH_BURROWED,
    UnitTypeId.INFESTOR_BURROWED,
    UnitTypeId.SWARM_HOST_BURROWED,
)


def _structure_orders(game: _Game) -> list[Trial]:
    return _producer_orders(game) + _armed_orders(game)


def _producer_orders(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    smart = AbilityId.SMART
    for structure, train, powered in _PRODUCERS:
        label = f"{structure.name} training, given SMART at a point"
        trials.append(game.trial(label, partial(_busy_given, game, structure, train, powered, smart)))
        if structure in _TOWN_HALLS:
            label = f"{structure.name} training, given SMART at a mineral field"
            trials.append(game.trial(label, partial(_busy_given, game, structure, train, powered, smart, field=True)))
    for structure in (UnitTypeId.COMMAND_CENTER, UnitTypeId.PLANETARY_FORTRESS):
        label = f"{structure.name} training, given LoadAll_CommandCenter with an SCV beside it"
        load = RawAbilityId.LoadAll_CommandCenter
        trials.append(
            game.trial(label, partial(_busy_given, game, structure, AbilityId.COMMAND_CENTER_TRAIN_SCV, False, load))
        )
    return trials


def _gateway_orders(game: _Game) -> list[Trial]:
    label = "GATEWAY training, given SMART at a point"
    smart = AbilityId.SMART
    return [
        game.trial(label, partial(_busy_given, game, UnitTypeId.GATEWAY, AbilityId.GATEWAY_TRAIN_ZEALOT, True, smart))
    ]


def _fortress_unload(game: _Game) -> list[Trial]:
    fortress, scv = UnitTypeId.PLANETARY_FORTRESS, UnitTypeId.SCV
    trials = [game.trial("PLANETARY_FORTRESS carrying a SCV: offered", partial(_offered_unloads, game, fortress, scv))]
    for ability in (RawAbilityId.UnloadAll_CommandCenter, AbilityId.UNLOAD):
        label = f"PLANETARY_FORTRESS carrying a SCV and training, given {ability.name}"
        trials.append(game.trial(label, partial(_unloading, game, fortress, scv, ability, "")))
    return trials


def _burrowed_movers(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for burrowed in (UnitTypeId.ROACH_BURROWED, UnitTypeId.INFESTOR_BURROWED):
        label = f"{burrowed.name} given an attack, a while later, then UNBURROW"
        trials.append(game.trial(label, partial(_burrowed_attacks, game, burrowed)))
    return trials


def _burrowed_attacks(game: _Game, burrowed: UnitTypeId, trial: Trial) -> None:
    """Give a burrowed unit an attack on a command center beyond its range, watch whether it moves, then unburrow
    it. Whether Tunneling Claws is researched is recorded: the `tech_tree` cheat grants it."""
    upgrades = game.client.observation().observation.raw_data.player.upgrade_ids
    trial.notes["tunneling claws"] = UpgradeId.TUNNELING_CLAWS.game_id in upgrades
    pad = game.spot(game.toward(14), 8)
    made = game.sandbox.spawn(
        [(burrowed, game.player, pad - (3, 0)), (UnitTypeId.COMMAND_CENTER, game.enemy, pad + (4.5, 0))]
    )
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.owner == game.player), None)
    enemy = next((unit for unit in made if unit.owner == game.enemy), None)
    if unit is None or enemy is None:
        trial.notes["class"] = "not made"
        return
    held = _held(game, unit.tag, enemy.tag, trial)
    game.turn(46)
    game.read("48 steps on", [unit.tag])
    now = game.unit(unit.tag)
    trial.notes["moved"] = None if now is None else round(_at(now).distance_to(_at(unit)), 2)
    _after(game, AbilityId.UNBURROW, unit.tag, None, held, [], trial)


def _armed_orders(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for structure, target, powered in _ARMED:
        for then in (AbilityId.STOP, AbilityId.ATTACK, AbilityId.SMART):
            label = f"{structure.name} attacking a {target.name}, given {then.name}"
            trials.append(game.trial(label, partial(_armed_given, game, structure, target, powered, then)))
    for burrowed in _BURROWED:
        label = f"{burrowed.name} holding an order, given UNBURROW"
        trials.append(game.trial(label, partial(_burrowed_given, game, burrowed)))
    return trials


def _busy_given(
    game: _Game,
    structure: UnitTypeId,
    train: Ability,
    powered: bool,
    ability: Ability,
    trial: Trial,
    *,
    field: bool = False,
) -> None:
    """Have `structure` train two, give it `ability` unqueued, at the nearest mineral field if `field`, and read
    whether it trains on."""
    pad = game.spot(game.toward(14), 6)
    requests = [(structure, game.player, pad)]
    if powered:
        requests.append((UnitTypeId.PYLON, game.player, pad + (0, -4)))
    if ability is RawAbilityId.LoadAll_CommandCenter:
        requests.append((UnitTypeId.SCV, game.player, pad + (0, 4)))
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    game.turn(8)
    busy = next((unit for unit in made if unit.unit_type == structure.game_id), None)
    if busy is None:
        trial.notes["class"] = "not made"
        return
    trial.notes["trains"] = [game.order(train, [busy]), game.order(train, [busy], queued=True)]
    game.turn(2)
    game.read("training", [busy.tag])
    now = game.unit(busy.tag)
    held = _Shown.of(now.orders[0]) if now is not None and now.orders else None
    trial.notes["cargo before"] = _cargo(game, busy.tag)
    aim = _aim(game, ability, _nearest_field(game) if field else None, pad + (6, 6))
    _after(game, ability, busy.tag, aim, held, [], trial)
    trial.notes["cargo after"] = _cargo(game, busy.tag)
    # The rally a smart sets, if any: what the structure is making rallies there.
    if (now := game.unit(busy.tag)) is not None:
        trial.notes["rally"] = [[*_point(rally.point), rally.tag] for rally in now.rally_targets]


def _armed_given(
    game: _Game, structure: UnitTypeId, target: UnitTypeId, powered: bool, then: AbilityId, trial: Trial
) -> None:
    """Have `structure` attack one enemy `target`, then give it `then`, at a second one if it takes a unit."""
    pad = game.spot(game.toward(14), 8)
    own_at = pad - (4, 0)
    requests = [
        (structure, game.player, own_at),
        (target, game.enemy, own_at + (7, 2)),
        (target, game.enemy, own_at + (7, -4)),
    ]
    if powered:
        requests.append((UnitTypeId.PYLON, game.player, own_at + (-3, 0)))
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    game.turn(8)
    armed = next((unit for unit in made if unit.unit_type == structure.game_id and unit.owner == game.player), None)
    enemies = [unit.tag for unit in made if unit.owner == game.enemy and unit.unit_type == target.game_id]
    if armed is None or len(enemies) < 2:
        trial.notes["class"] = "not made"
        return
    trial.notes["attack"] = game.order(AbilityId.ATTACK, [armed], enemies[0])
    game.turn(2)
    game.read("attacking", [armed.tag, *enemies])
    now = game.unit(armed.tag)
    held = _Shown.of(now.orders[0]) if now is not None and now.orders else None
    if now is not None and held is not None and held.ability.startswith("COMMAND_CENTER_TRAIN"):
        # A fortress shows its attack behind its trains.
        held = next((_Shown.of(order) for order in now.orders if "ATTACK" in _name(order.ability_id)), None)
    _after(game, then, armed.tag, _aim(game, then, enemies[1], own_at + (0, 6)), held, enemies, trial)


def _burrowed_given(game: _Game, burrowed: UnitTypeId, trial: Trial) -> None:
    pad = game.spot(game.toward(14), 8)
    made = game.sandbox.spawn(
        [(burrowed, game.player, pad - (3, 0)), (UnitTypeId.COMMAND_CENTER, game.enemy, pad + (4.5, 0))]
    )
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.owner == game.player), None)
    enemy = next((unit for unit in made if unit.owner == game.enemy), None)
    trial.notes["made"] = [_type_name(unit.unit_type) for unit in made]
    if unit is None or enemy is None:
        trial.notes["class"] = "not made"
        return
    held = _held(game, unit.tag, enemy.tag, trial)
    _after(game, AbilityId.UNBURROW, unit.tag, None, held, [], trial)


# --- Whether an ability does something else to a unit's orders depending on what it is aimed at


# Each transport and the passenger it is given a load at.
_LOADERS = (
    (UnitTypeId.MEDIVAC, UnitTypeId.MARINE),
    (UnitTypeId.WARP_PRISM, UnitTypeId.ZEALOT),
    (UnitTypeId.OVERLORD_TRANSPORT, UnitTypeId.ZERGLING),
)
# Each caster and a spell it aims at an enemy siege tank, which it reaches from where it stands (4 away) or not (16).
_CASTERS = (
    (UnitTypeId.RAVEN, AbilityId.RAVEN_ANTI_ARMOR_MISSILE),
    (UnitTypeId.RAVEN, AbilityId.RAVEN_INTERFERENCE_MATRIX),
    (UnitTypeId.BATTLECRUISER, AbilityId.BATTLECRUISER_YAMATO),
)


def _target_dependent(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for transport, passenger in _LOADERS:
        for apart in (1, 8):
            label = f"{transport.name} moving, given LOAD at a {passenger.name} {apart} away"
            trials.append(game.trial(label, partial(_loading_on_the_move, game, transport, passenger, apart)))
    for caster, spell in _CASTERS:
        for apart in (4, 16):
            label = f"{caster.name} moving, given {spell.name} at an enemy SIEGE_TANK {apart} away"
            trials.append(game.trial(label, partial(_casting_on_the_move, game, caster, spell, apart)))
    label = "PLANETARY_FORTRESS training, given ATTACK at the point of an enemy COMMAND_CENTER in range"
    trials.append(game.trial(label, partial(_fortress_at_a_point, game)))
    return trials


def _moving(game: _Game, tag: int, trial: Trial) -> _Shown | None:
    """Move the unit `tag` sideways and return the move as it shows it."""
    unit = game.units[tag]
    trial.notes["moves"] = game.order(AbilityId.MOVE, [tag], _at(unit) + (0, _MOVE_DISTANCE))
    game.turn(2)
    game.read("moving", [tag])
    now = game.unit(tag)
    return _Shown.of(now.orders[0]) if now is not None and now.orders else None


def _loading_on_the_move(game: _Game, transport: UnitTypeId, passenger: UnitTypeId, apart: float, trial: Trial) -> None:
    pad = game.spot(game.toward(12), 6)
    made = game.sandbox.spawn([(transport, game.player, pad), (passenger, game.player, pad + (apart, 0))])
    game.made.update(unit.tag for unit in made)
    game.observe()
    carrier = next((unit for unit in made if unit.unit_type == transport.game_id), None)
    rider = next((unit for unit in made if unit.unit_type == passenger.game_id), None)
    if carrier is None or rider is None:
        trial.notes["class"] = "not made"
        return
    move = _moving(game, carrier.tag, trial)
    _after(game, AbilityId.LOAD, carrier.tag, rider.tag, move, [rider.tag], trial)
    trial.notes["cargo after"] = _cargo(game, carrier.tag)


def _casting_on_the_move(game: _Game, caster: UnitTypeId, spell: AbilityId, apart: float, trial: Trial) -> None:
    pad = game.spot(game.toward(16), 10)
    made = game.sandbox.spawn(
        [(caster, game.player, pad - (apart / 2, 0)), (UnitTypeId.SIEGE_TANK, game.enemy, pad + (apart / 2, 0))]
    )
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.owner == game.player), None)
    enemy = next((unit for unit in made if unit.owner == game.enemy), None)
    if unit is None or enemy is None:
        trial.notes["class"] = "not made"
        return
    game.set_energy(200, [unit])
    move = _moving(game, unit.tag, trial)
    _after(game, spell, unit.tag, enemy.tag, move, [enemy.tag], trial)


def _fortress_at_a_point(game: _Game, trial: Trial) -> None:
    if (armed := _armed(game, UnitTypeId.PLANETARY_FORTRESS, 8, trial)) is None:
        return
    fortress, enemy = armed
    trial.notes["trains"] = game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [fortress])
    game.order(AbilityId.COMMAND_CENTER_TRAIN_SCV, [fortress], queued=True)
    game.turn(2)
    game.read("training", [fortress.tag])
    now = game.unit(fortress.tag)
    held = _Shown.of(now.orders[0]) if now is not None and now.orders else None
    _after(game, AbilityId.ATTACK, fortress.tag, _at(enemy), held, [enemy.tag], trial)


# --- What the game answers one command naming several units, some of which cannot take it now


# Which medivacs of the group carry a marine, in the order the command names them. The single empty medivac is the
# answer the others are read against.
_GROUP_CARGO = ((True, False), (False, True), (False, False), (False,))


def _group_verdicts(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for cargo in _GROUP_CARGO:
        named = ", ".join("loaded" if full else "empty" for full in cargo)
        label = f"one UNLOAD_AT at a point naming medivacs: {named}"
        trials.append(game.trial(label, partial(_group_unload, game, cargo)))
    return trials


def _group_unload(game: _Game, cargo: tuple[bool, ...], trial: Trial) -> None:
    tags: list[int] = []
    for full in cargo:
        if full:
            if (loaded := _loaded(game, UnitTypeId.MEDIVAC, UnitTypeId.MARINE, trial)) is None:
                return
            tags.append(loaded[0])
        else:
            made = game.create(UnitTypeId.MEDIVAC, game.spot(game.toward(12), 4))
            if not made:
                trial.notes["class"] = "not made"
                return
            tags.append(made[0].tag)
    trial.notes["cargo before"] = [_cargo(game, tag) for tag in tags]
    point = _at(game.units[tags[0]]) + (0, 4)
    trial.notes["verdict"] = game.order(AbilityId.UNLOAD_AT, tags, point)
    last = 0
    for at in (*_READS, 200):
        game.turn(at - last)
        last = at
        game.read(f"{at} after", tags)
        trial.notes[f"cargo {at} after"] = [_cargo(game, tag) for tag in tags]


# --- Whether the generic cancel cancels whatever a unit is offered a cancel for


# Each structure that morphs or builds an add-on, the ability it is given, and the half-width of the ground it needs.
_STRUCTURE_WORK = (
    (UnitTypeId.COMMAND_CENTER, AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND, 3),
    (UnitTypeId.COMMAND_CENTER, AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS, 3),
    (UnitTypeId.BARRACKS, RawAbilityId.Build_TechLab_Barracks, 4),
    (UnitTypeId.FACTORY, RawAbilityId.Build_Reactor_Factory, 4),
    (UnitTypeId.STARPORT, RawAbilityId.Build_TechLab_Starport, 4),
    (UnitTypeId.HATCHERY, AbilityId.HATCHERY_MORPH_LAIR, 3),
    (UnitTypeId.LAIR, AbilityId.LAIR_MORPH_HIVE, 3),
    (UnitTypeId.SPIRE, AbilityId.SPIRE_MORPH_GREATER_SPIRE, 2),
)
# Each unit that morphs inside a cocoon or an egg, the morph, and what it is while it morphs.
_UNIT_MORPHS = (
    (UnitTypeId.ZERGLING, AbilityId.ZERGLING_MORPH_BANELING, UnitTypeId.BANELING_COCOON),
    (UnitTypeId.ROACH, AbilityId.ROACH_MORPH_RAVAGER, UnitTypeId.RAVAGER_COCOON),
    (UnitTypeId.HYDRALISK, AbilityId.HYDRALISK_MORPH_LURKER, UnitTypeId.LURKER_EGG),
    (UnitTypeId.OVERLORD, AbilityId.OVERLORD_MORPH_OVERSEER, UnitTypeId.OVERLORD_COCOON),
    (UnitTypeId.OVERLORD, AbilityId.OVERLORD_MORPH_OVERLORD_TRANSPORT, UnitTypeId.OVERLORD_TRANSPORT_COCOON),
    (UnitTypeId.CORRUPTOR, AbilityId.CORRUPTOR_MORPH_BROOD_LORD, UnitTypeId.BROOD_LORD_COCOON),
)
# Each caster, the spell it channels or keeps up, and whether the spell is aimed at an enemy marine beside it.
_CHANNELS = (
    (UnitTypeId.GHOST, AbilityId.GHOST_SNIPE, True),
    (UnitTypeId.INFESTOR, AbilityId.INFESTOR_NEURAL_PARASITE, True),
    (UnitTypeId.PHOENIX, AbilityId.PHOENIX_GRAVITON_BEAM, True),
    (UnitTypeId.VOID_RAY, AbilityId.VOID_RAY_PRISMATIC_ALIGNMENT, False),
)


def _cancels_whole(game: _Game) -> list[Trial]:
    """Put each unit that can be offered a cancel of the `CANCEL` family into the state it is offered one in,
    read every cancel it is offered then, and give it `CANCEL`."""
    trials: list[Trial] = []
    for structure, ability, half in _STRUCTURE_WORK:
        label = f"{structure.name} given {ability.name}, then CANCEL"
        trials.append(game.trial(label, partial(_cancelling, game, partial(_working, game, structure, ability, half))))
    label = "a SUPPLY_DEPOT going up, given CANCEL"
    trials.append(game.trial(label, partial(_cancelling, game, partial(_going_up, game))))
    for unit_type, ability, morphing in _UNIT_MORPHS:
        label = f"{unit_type.name} given {ability.name}, its {morphing.name} then given CANCEL"
        start = partial(_morphing, game, unit_type, ability, morphing)
        trials.append(game.trial(label, partial(_cancelling, game, start)))
    for caster, spell, aimed in _CHANNELS:
        label = f"{caster.name} given {spell.name}, then CANCEL"
        trials.append(game.trial(label, partial(_cancelling, game, partial(_channeling, game, caster, spell, aimed))))
    for shade in (False, True):
        label = f"an ADEPT given ADEPT_SHADE, then {'its shade' if shade else 'the adept'} given CANCEL"
        trials.append(game.trial(label, partial(_cancelling, game, partial(_shading, game, shade))))
    return [*trials, *_nuke_cancels(game)]


def _nuke_cancels(game: _Game) -> list[Trial]:
    """A ghost's nuke given the generic cancel, and given its own, to read the two against each other."""
    trials: list[Trial] = []
    for cancel in (AbilityId.CANCEL, RawAbilityId.Cancel_Nuke):
        label = f"a GHOST given GHOST_TACTICAL_NUKE, then {cancel.name}"
        trials.append(game.trial(label, partial(_cancelling, game, partial(_nuking, game), cancel=cancel)))
    return trials


def _cancelling(
    game: _Game, start: Callable[[Trial], int | None], trial: Trial, *, cancel: Ability = AbilityId.CANCEL
) -> None:
    """Start what `start` starts, then read the cancels the unit it returns is offered and give it `cancel`."""
    tag = start(trial)
    if tag is None or (unit := game.unit(tag)) is None:
        trial.notes.setdefault("class", "not started")
        return
    game.read("before the cancel", [tag])
    offered = game.sandbox.offered([tag]).get(tag, [])
    trial.notes["type before"] = _type_name(unit.unit_type)
    trial.notes["cancels offered"] = [_raw_name(ability) for ability in offered if "ancel" in _raw_name(ability)]
    trial.notes["verdict"] = game.order(cancel, [tag])
    game.turn(6)
    game.read("after the cancel", [tag])
    game.turn(42)
    game.read("48 steps after the cancel", [tag])
    now = game.unit(tag)
    trial.notes["type after"] = "gone" if now is None else _type_name(now.unit_type)
    trial.notes["orders after"] = [] if now is None else [_name(order.ability_id) for order in now.orders]


def _working(game: _Game, structure: UnitTypeId, ability: Ability, half: int, trial: Trial) -> int | None:
    made = game.create(structure, game.spot(game.toward(12), half))
    if not made:
        return None
    trial.notes["ordered"] = game.order(ability, made)
    game.turn(8)
    return made[0].tag


def _going_up(game: _Game, trial: Trial) -> int | None:
    scv = next(iter(game.own(UnitTypeId.SCV)), None)
    if scv is None:
        return None

    def going_up() -> raw_pb2.Unit | None:
        return next(
            (
                unit
                for unit in game.units.values()
                if unit.alliance == _OWN
                and unit.unit_type == UnitTypeId.SUPPLY_DEPOT.game_id
                and 0 < unit.build_progress < 1
            ),
            None,
        )

    # The game answers `Success` to a placement it will not take, so spots are tried until one is built on.
    for attempt in range(3):
        trial.notes[f"ordered {attempt}"] = game.order(
            AbilityId.SCV_BUILD_SUPPLY_DEPOT, [scv], game.spot(game.toward(12 + 4 * attempt), 3)
        )
        if game.until(lambda: going_up() is not None, steps=8, limit=600):
            break
    depot = going_up()
    return None if depot is None else depot.tag


def _morphing(game: _Game, unit_type: UnitTypeId, ability: AbilityId, morphing: UnitTypeId, trial: Trial) -> int | None:
    made = game.create(unit_type, game.spot(game.toward(12), 2))
    if not made:
        return None
    trial.notes["ordered"] = game.order(ability, made)
    game.turn(8)
    same = game.unit(made[0].tag)
    trial.notes["same tag morphing"] = same is not None and same.unit_type == morphing.game_id
    if same is not None:
        return same.tag
    cocoon = next(iter(game.own(morphing)), None)
    return None if cocoon is None else cocoon.tag


def _channeling(game: _Game, caster: UnitTypeId, spell: AbilityId, aimed: bool, trial: Trial) -> int | None:
    pad = game.spot(game.toward(14), 6)
    requests = [(caster, game.player, pad - (2, 0))]
    if aimed:
        requests.append((UnitTypeId.MARINE, game.enemy, pad + (2, 0)))
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.owner == game.player), None)
    enemy = next((unit for unit in made if unit.owner == game.enemy), None)
    if unit is None or (aimed and enemy is None):
        return None
    game.set_energy(200, [unit])
    game.turn(1)
    trial.notes["ordered"] = game.order(spell, [unit], enemy)
    game.turn(4)
    return unit.tag


def _shading(game: _Game, shade: bool, trial: Trial) -> int | None:
    made = game.create(UnitTypeId.ADEPT, game.spot(game.toward(12), 2))
    if not made:
        return None
    trial.notes["ordered"] = game.order(AbilityId.ADEPT_SHADE, made, _at(made[0]) + (6, 0))
    game.turn(4)
    if not shade:
        return made[0].tag
    shadow = next(iter(game.own(UnitTypeId.ADEPT_SHADE)), None)
    return None if shadow is None else shadow.tag


def _nuking(game: _Game, trial: Trial) -> int | None:
    academy = game.create(UnitTypeId.GHOST_ACADEMY, game.spot(game.toward(10), 2))
    ghost = game.create(UnitTypeId.GHOST, game.spot(game.toward(14), 1))
    if not academy or not ghost:
        return None
    trial.notes["arming"] = game.order(AbilityId.GHOST_ACADEMY_BUILD_NUKE, academy)
    game.turn(2)
    armed = game.until(lambda: not (now := game.unit(academy[0].tag)) or not now.orders, steps=32, limit=1400)
    trial.notes["armed"] = armed
    trial.notes["ordered"] = game.order(AbilityId.GHOST_TACTICAL_NUKE, ghost, _at(ghost[0]) + (8, 0))
    game.turn(8)
    return ghost[0].tag


# --- What an attack runs for a unit offered both the attack and the scan move


# Each unit offered both, the marine, which is offered the attack alone, and units offered the scan move alone.
_ATTACKERS = (UnitTypeId.HIGH_TEMPLAR, UnitTypeId.LURKER, UnitTypeId.ORACLE, UnitTypeId.ADEPT_SHADE, UnitTypeId.MARINE)
_SCANNERS = (
    UnitTypeId.MEDIVAC,
    UnitTypeId.RAVEN,
    UnitTypeId.OBSERVER,
    UnitTypeId.MULE,
    UnitTypeId.INFESTOR,
    UnitTypeId.WIDOW_MINE,
)


def _attack_or_scan(game: _Game) -> list[Trial]:
    return _attack_trials(game, _ATTACKERS)


def _scan_only(game: _Game) -> list[Trial]:
    return _attack_trials(game, _SCANNERS)


def _attack_trials(game: _Game, unit_types: Sequence[UnitTypeId]) -> list[Trial]:
    return [
        game.trial(f"{unit_type.name} given each attack", partial(_attacks, game, unit_type))
        for unit_type in unit_types
    ]


def _attacks(game: _Game, unit_type: UnitTypeId, trial: Trial) -> None:
    """Give the unit `ATTACK` at a point and at an enemy drone, then each of the two it runs as at the point,
    reading what it shows after each."""
    pad = game.spot(game.toward(14), 8)
    maker = UnitTypeId.ADEPT if unit_type is UnitTypeId.ADEPT_SHADE else unit_type
    made = game.sandbox.spawn([(maker, game.player, pad - (4, 0)), (UnitTypeId.DRONE, game.enemy, pad + (2, 0))])
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.owner == game.player), None)
    drone = next((unit for unit in made if unit.owner == game.enemy), None)
    if unit is None or drone is None:
        trial.notes["class"] = "not made"
        return
    if unit_type is UnitTypeId.ADEPT_SHADE:
        trial.notes["shaded"] = game.order(AbilityId.ADEPT_SHADE, [unit], _at(unit) + (0, 2))
        game.turn(4)
        unit = next(iter(game.own(UnitTypeId.ADEPT_SHADE)), None)
        if unit is None:
            trial.notes["class"] = "no shade"
            return
    offered = game.sandbox.offered([unit.tag]).get(unit.tag, [])
    trial.notes["offered"] = [
        _raw_name(ability) for ability in offered if "ttack" in _raw_name(ability) or "Scan" in _raw_name(ability)
    ]
    point = _at(unit) + (0, 8)
    for label, ability, target in (
        ("ATTACK at a point", AbilityId.ATTACK, point),
        ("ATTACK at the drone", AbilityId.ATTACK, drone),
        ("attack_Attack at a point", RawAbilityId.attack_Attack, point),
        ("SCAN_MOVE at a point", RawAbilityId.Scan_Move, point),
    ):
        verdict = game.order(ability, [unit], target)
        game.turn(2)
        game.read(label, [unit])
        now = game.unit(unit.tag)
        shown = [] if now is None else [_name(order.ability_id) for order in now.orders]
        trial.notes[label] = {"verdict": verdict, "shows": shown}
        game.order(AbilityId.STOP, [unit])
        game.turn(2)


# --- Whether a burrowed unit's unburrow can be set to autocast


# Each burrowed type, and the unburrows its autocast is switched for: the table allows it for the roach's and not
# for the drone's.
_AUTOCAST_UNBURROWS = (
    (UnitTypeId.ROACH_BURROWED, (RawAbilityId.BurrowUp_Roach, RawAbilityId.BurrowUp_Drone, AbilityId.UNBURROW)),
    (UnitTypeId.DRONE_BURROWED, (RawAbilityId.BurrowUp_Drone, RawAbilityId.BurrowUp_Roach)),
)


def _unburrow_autocast(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for burrowed, unburrows in _AUTOCAST_UNBURROWS:
        for unburrow in unburrows:
            label = f"a {burrowed.name}'s {unburrow.name} set to autocast, an enemy drone beside it"
            trials.append(game.trial(label, partial(_autocast_unburrow, game, burrowed, unburrow)))
    return trials


def _autocast_unburrow(game: _Game, burrowed: UnitTypeId, unburrow: Ability, trial: Trial) -> None:
    pad = game.spot(game.toward(14), 6)
    made = game.sandbox.spawn([(burrowed, game.player, pad - (1, 0)), (UnitTypeId.DRONE, game.enemy, pad + (1, 0))])
    game.made.update(unit.tag for unit in made)
    game.observe()
    unit = next((unit for unit in made if unit.owner == game.player), None)
    if unit is None:
        trial.notes["class"] = "not made"
        return
    toggle = raw_pb2.ActionRawToggleAutocast(ability_id=_game_id_of(unburrow), unit_tags=[unit.tag])
    trial.notes["verdict"] = game.act(sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(toggle_autocast=toggle)))
    for at in (2, 48):
        game.turn(at)
        game.read(f"{at} on", [unit.tag])
    now = game.unit(unit.tag)
    trial.notes["type after"] = "gone" if now is None else _type_name(now.unit_type)


# --- What a unit reports of how far a morph has got, and an injected hatchery of when its larva come

# What every morph in `_STRUCTURE_WORK` and `_UNIT_MORPHS` needs standing, and the half width each is given.
_MORPH_NEEDS = (
    (UnitTypeId.BARRACKS, 4),
    (UnitTypeId.ENGINEERING_BAY, 3),
    (UnitTypeId.SPAWNING_POOL, 2),
    (UnitTypeId.BANELING_NEST, 2),
    (UnitTypeId.ROACH_WARREN, 2),
    (UnitTypeId.HIVE, 3),
    (UnitTypeId.INFESTATION_PIT, 2),
    (UnitTypeId.LURKER_DEN, 2),
    (UnitTypeId.GREATER_SPIRE, 2),
)
# How often, and for how long at most, a unit at work is read: a hive and a greater spire take 1600 steps.
_PROGRESS_EVERY = 16
_PROGRESS_LIMIT = 1800

# One read of a unit: the step, then its type, build progress and orders, or nothing more once it is gone.
type _ProgressRead = list[object]


def _progress(game: _Game) -> list[Trial]:
    """Start every morph, a larva's drone and an SCV in one request and read each every 16 steps until it is done;
    then inject a hatchery and read its buff until its larva come."""
    for needed, half in _MORPH_NEEDS:
        game.create(needed, game.spot(game.toward(10), half))
    return [
        game.trial("every morph, a drone and an SCV, read until done", partial(_morphs_read, game)),
        game.trial("a hatchery injected, read until its larva come", partial(_inject_read, game)),
    ]


def _morphs_read(game: _Game, trial: Trial) -> None:
    started: dict[str, tuple[raw_pb2.Unit, Ability]] = {}
    # Further out than `_MORPH_NEEDS`: 16 from home, a factory's reactor was answered `Success` and never started.
    for structure, ability, half in _STRUCTURE_WORK:
        for unit in game.create(structure, game.spot(game.toward(32), half)):
            started[f"{structure.name} given {ability.name}"] = (unit, ability)
    for unit_type, ability, _ in _UNIT_MORPHS:
        for unit in game.create(unit_type, game.spot(game.toward(16), 2)):
            started[f"{unit_type.name} given {ability.name}"] = (unit, ability)
    for unit in game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(16), 3)):
        started["COMMAND_CENTER given COMMAND_CENTER_TRAIN_SCV"] = (unit, _TRAIN_SCV)
    for unit in game.own(UnitTypeId.LARVA)[:1]:
        started["LARVA given LARVA_MORPH_DRONE"] = (unit, AbilityId.LARVA_MORPH_DRONE)
    eggs_before = {unit.tag for unit in game.own(UnitTypeId.EGG)}
    ordered_at = game.step
    verdicts = game.act(*(game.command(ability, [unit]) for unit, ability in started.values()))
    trial.notes["ordered at"] = ordered_at
    trial.notes["verdicts"] = dict(zip(started, verdicts, strict=False))
    game.turn(2)
    tags = {label: unit.tag for label, (unit, _) in started.items()}
    # The game hands a larva's order to a larva of its choosing, so the egg is found rather than assumed.
    if egg := next((unit for unit in game.own(UnitTypeId.EGG) if unit.tag not in eggs_before), None):
        tags["LARVA given LARVA_MORPH_DRONE"] = egg.tag
    reads: dict[str, list[_ProgressRead]] = {label: [] for label in tags}
    while game.step < ordered_at + _PROGRESS_LIMIT:
        for label, tag in tags.items():
            unit = game.unit(tag)
            read: _ProgressRead = [game.step]
            if unit is not None:
                read += [_type_name(unit.unit_type), round(unit.build_progress, 4), [_order(o) for o in unit.orders]]
            reads[label].append(read)
        if all((unit := game.unit(tag)) is None or not unit.orders for tag in tags.values()):
            break
        game.turn(_PROGRESS_EVERY)
    trial.notes["each, read"] = {
        label: _progress_summary(reads[label], ordered_at, _build_steps(game, ability, unit.unit_type))
        for label, (unit, ability) in started.items()
    }
    trial.notes["each, every read: step, type, build progress, orders"] = reads


def _build_steps(game: _Game, ability: Ability, performer: int) -> float | None:
    """The build time in the game's table of what `ability` makes of a `performer`, or `None` where it names none."""
    row = None if (curated := AbilityId.get(_game_id_of(ability))) is None else game.data.abilities.get(curated)
    product = None if row is None or (maker := UnitTypeId.get(performer)) is None else row.products.get(maker)
    return game.data.units[product].build_time.steps if isinstance(product, UnitTypeId) else None


def _progress_summary(reads: Sequence[_ProgressRead], ordered_at: int, build_steps: float | None) -> dict[str, object]:
    """What one unit's reads show: its type, build progress and order progress while it worked, and the step it was
    first read done at, after it last worked, against the step its build time has it done."""
    at_work = [index for index, read in enumerate(reads) if len(read) > 1 and read[3]]
    working = [reads[index] for index in at_work]
    last = at_work[-1] if at_work else None
    done = None if last is None or last + 1 >= len(reads) else reads[last + 1]
    progress = [cast("list[dict[str, object]]", read[3])[0].get("progress", 0) for read in working]
    if last is None:
        after: object = "never started"
    else:
        after = None if done is None else ("gone" if len(done) == 1 else done[1])
    return {
        "type while working": sorted({str(read[1]) for read in working}),
        "build progress while working": sorted({cast("float", read[2]) for read in working}),
        "order progress, first and last read": [progress[0], progress[-1]] if progress else None,
        "last read working": None if last is None else reads[last][0],
        "first read done": None if done is None else done[0],
        "after": after,
        "ordered at plus build steps": None if build_steps is None else ordered_at + build_steps,
    }


def _inject_read(game: _Game, trial: Trial) -> None:
    (hatchery,) = game.create(UnitTypeId.HATCHERY, game.spot(game.toward(24), 3))
    (queen,) = game.create(UnitTypeId.QUEEN, _at(hatchery) + (3, 0))
    game.set_energy(50, [queen])
    game.turn(1)
    trial.notes["ordered at"] = game.step
    trial.notes["verdict"] = game.order(AbilityId.QUEEN_INJECT, [queen], hatchery)
    reads: list[list[object]] = []
    injected = False
    # Until 64 steps after the buff is gone, since the larva hatch up to 38 steps after it (#24).
    end = game.step + _PROGRESS_LIMIT
    while game.step < end:
        unit = game.unit(hatchery.tag)
        if unit is None:
            break
        larvae = sum(1 for larva in game.own(UnitTypeId.LARVA) if _at(larva).distance_to(_at(unit)) < 5)
        buffs = [_buff_name(buff) for buff in unit.buff_ids]
        reads.append([game.step, buffs, unit.buff_duration_remain, unit.buff_duration_max, larvae])
        if buffs:
            injected = True
        elif injected:
            end = min(end, game.step + 64)
        game.turn(_PROGRESS_EVERY)
    trial.notes["step, buffs, buff_duration_remain, buff_duration_max, larvae beside"] = reads


# --- How long each gas building takes on a rich geyser and on a plain one

# Each race's worker and the ability it builds its gas building by.
_GAS_BUILDS = (
    (UnitTypeId.SCV, AbilityId.SCV_BUILD_REFINERY),
    (UnitTypeId.PROBE, AbilityId.PROBE_BUILD_ASSIMILATOR),
    (UnitTypeId.DRONE, AbilityId.DRONE_MORPH_EXTRACTOR),
)
_GAS_BUILDINGS = (
    UnitTypeId.REFINERY,
    UnitTypeId.REFINERY_RICH,
    UnitTypeId.ASSIMILATOR,
    UnitTypeId.ASSIMILATOR_RICH,
    UnitTypeId.EXTRACTOR,
    UnitTypeId.EXTRACTOR_RICH,
)
_PLAIN_GEYSERS = (
    UnitTypeId.VESPENE_GEYSER,
    UnitTypeId.VESPENE_GEYSER_PROTOSS,
    UnitTypeId.VESPENE_GEYSER_PURIFIER,
    UnitTypeId.VESPENE_GEYSER_SHAKURAS,
    UnitTypeId.VESPENE_GEYSER_SPACE_PLATFORM,
)


def _gas_buildings(game: _Game) -> list[Trial]:
    """Have an SCV, a probe and a drone each build its race's gas building on the rich geyser nearest home and on the
    plain geyser nearest home, and read the building every step until it is done."""
    table_build_steps = {row.unit_id: row.build_time for row in game.client.game_data().units}
    return [
        game.trial(
            f"{worker_type.name} given {ability.name} on a {'rich' if rich else 'plain'} geyser",
            partial(_gas_building_read, game, worker_type, ability, rich, table_build_steps),
        )
        for worker_type, ability in _GAS_BUILDS
        for rich in (True, False)
    ]


def _gas_building_read(
    game: _Game,
    worker_type: UnitTypeId,
    ability: AbilityId,
    rich: bool,
    table_build_steps: dict[int, float],
    trial: Trial,
) -> None:
    geyser_types = (UnitTypeId.VESPENE_GEYSER_RICH,) if rich else _PLAIN_GEYSERS
    geysers = [unit for unit in game.units.values() if UnitTypeId.get(unit.unit_type) in geyser_types]
    site = _at(min(geysers, key=lambda unit: _at(unit).distance_to(game.home)))
    (worker,) = game.create(worker_type, site.towards(game.home, 3))
    # The worker brings the geyser into sight, under the tag it is ordered by.
    geyser = next(
        unit
        for unit in game.units.values()
        if UnitTypeId.get(unit.unit_type) in geyser_types
        and _at(unit).distance_to(site) < 1
        and unit.display_type != _SNAPSHOT
    )
    trial.notes["verdict"] = game.order(ability, [worker], geyser.tag)
    trial.notes["ordered at"] = game.step

    def building_on_the_geyser() -> raw_pb2.Unit | None:
        # Not the placeholder shown while the worker walks there, which the building replaces under a tag of its own.
        on_the_geyser = (
            unit
            for unit in game.own(*_GAS_BUILDINGS)
            if _at(unit).distance_to(site) < 1 and unit.display_type != _PLACEHOLDER
        )
        return next(on_the_geyser, None)

    if not game.until(lambda: building_on_the_geyser() is not None, limit=300):
        return
    started = cast("raw_pb2.Unit", building_on_the_geyser())
    first_read = [game.step, round(started.build_progress, 4)]
    trial.notes["built"] = _type_name(started.unit_type)
    trial.notes["first read: step, build progress"] = first_read
    trial.notes["table's build time"] = table_build_steps.get(started.unit_type)
    while (unit := game.unit(started.tag)) is not None and unit.build_progress < 1:
        if game.step > first_read[0] + _PROGRESS_LIMIT:
            logger.warning("Gave up waiting at step {}", game.step)
            trial.notes["last read: step, build progress"] = [game.step, round(unit.build_progress, 4)]
            return
        game.turn(1)
    trial.notes["first read done"] = None if unit is None else game.step
    trial.notes["steps from the first read to done"] = None if unit is None else game.step - first_read[0]


# --- What one command naming two units does with an ability: whether one of them carries it out or both

# Where the two units stand, around the sweep's pad, apart enough for two structures of 5x5, and the pylon between
# them that powers a type needing power.
_PAIR_SPOTS = ((-3.0, 2.0), (3.0, 2.0))
_PYLON_SPOT = (0.0, 3.0)
# The energy each unit with energy starts with: enough for every spell, and short of full, which a consume needs; a
# shield battery, which holds 100, starts full.
_PAIR_ENERGY = 150.0
# The targets an ability may ask for, each where it stands from the pad: enemies of every kind a spell takes, one with
# energy to feed back, an enemy structure, this player's units and structures, for what heals, injects, boosts,
# consumes, recharges, loads or calls down supply, and a mineral field to gather from.
_GROUP_ENEMY_AIMS = (
    (UnitTypeId.MARAUDER, (7.0, -1.0)),
    (UnitTypeId.SIEGE_TANK, (7.0, 1.5)),
    (UnitTypeId.VIKING, (7.0, 4.0)),
    (UnitTypeId.GHOST, (7.0, 6.5)),
    (UnitTypeId.BARRACKS, (6.5, -5.5)),
)
_GROUP_OWN_AIMS = (
    (UnitTypeId.MARINE, (-7.0, 6.0)),
    (UnitTypeId.SIEGE_TANK, (-7.0, 3.0)),
    (UnitTypeId.SENTRY, (-7.0, 0.0)),
    (UnitTypeId.SUPPLY_DEPOT, (0.0, 7.0)),
    (UnitTypeId.GATEWAY, (0.5, -5.5)),
)
# A hatchery, for a queen's inject alone: its creep stays a long while, and keeps a terran structure off the pad.
_QUEENS_AIM = (UnitTypeId.HATCHERY, (-5.5, -5.5))
_GROUP_NEUTRAL_AIMS = ((UnitTypeId.MINERAL_FIELD, (-7.5, -1.5)),)
# Where an ability at a point is aimed: clear of every target, among this player's units, for a recall, and on the
# hatchery's creep, for a creep tumor.
_GROUP_POINTS = ((0.0, -1.0), (-7.0, 4.5), (-2.0, -5.5))
# How far a mobile pair is sent first, so that an ability replacing its orders shows by the move it drops.
_PAIR_MOVE_DISTANCE = 20.0
# What no pair is given: a cancel and a halt, offered only to a unit in the state they undo.
_NOT_GIVEN = ("Cancel", "Halt")
# What every type carries out alike, given once a race, to the first type offered it that moves.
_GENERIC = frozenset(
    {
        AbilityId.MOVE,
        AbilityId.ATTACK,
        AbilityId.PATROL,
        AbilityId.STOP,
        AbilityId.HOLD_POSITION,
        AbilityId.SMART,
        AbilityId.GATHER,
        AbilityId.RETURN,
    }
)
# How much a unit's energy must drop for it to have cast, since it only regains energy otherwise, and how much more than
# its partner's it must rise for it to have consumed: a viper's consume gave 7.5 more within 72 steps.
_SPENT = 2.0
_GAINED_OVER = 5.0
# How far a unit must have gone between two reads to have jumped: further than any unit walks in two steps.
_JUMP = 3.0
# The steps at which the pair is read after the command, the last for what takes a while, a salvage; and the reads by
# which a unit's orders must have changed for it to have taken the command, before a fast unit can reach its move's end.
_PAIR_READS = (2, 24, 72, 160)
_ORDER_READS = (2, 24)


@dataclass(frozen=True, slots=True)
class _Seen:
    """What one unit of a pair shows of what it is doing, read before the command and after."""

    unit_type: int
    energy: float
    at: Point
    cloak: int
    buffs: frozenset[int]
    orders: frozenset[tuple[AbilityId | None, tuple[float, float] | int | None]]
    rally: tuple[tuple[float, float, int], ...]
    cargo: int

    @classmethod
    def of(cls, unit: raw_pb2.Unit) -> Self:
        orders = frozenset((AbilityId.get(order.ability_id), _order_target(order)) for order in unit.orders)
        rally = tuple((round(each.point.x, 1), round(each.point.y, 1), each.tag) for each in unit.rally_targets)
        return cls(
            unit.unit_type,
            unit.energy,
            _at(unit),
            unit.cloak,
            frozenset(unit.buff_ids),
            orders,
            rally,
            unit.cargo_space_taken,
        )


def _order_target(order: raw_pb2.UnitOrder) -> tuple[float, float] | int | None:
    match order.WhichOneof("target"):
        case "target_world_space_pos":
            return round(order.target_world_space_pos.x, 1), round(order.target_world_space_pos.y, 1)
        case "target_unit_tag":
            return order.target_unit_tag
        case _:
            return None


# What a dead hatchery or a swarm host leaves of this player's behind it, killed before each trial so that no medivac
# heals it and no trial counts it.
_LEFTOVERS = frozenset({UnitTypeId.BROODLING, UnitTypeId.LOCUST, UnitTypeId.LOCUST_FLYING})
# How a structure is put to work before a cancel: each of a pair trains, morphs or is built.
_TRAIN = AbilityId.BARRACKS_TRAIN_MARINE
_MORPH = AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND
_DEPOT_SPOTS = ((-3.0, -2.0), (3.0, -2.0))

# Sets a pair to work before the command: returns the pair the command is given to, the same or what they made.
type _Prepare = Callable[[_Game, list[raw_pb2.Unit], Point], list[raw_pb2.Unit]]


def _group_abilities(game: _Game, race: Race) -> list[Trial]:
    trials: list[Trial] = []
    performers = [
        row.id
        for row in sorted(game.data.units.values(), key=lambda row: row.id.name)
        if row.race is race and row.id not in _NOT_PERFORMERS
    ]
    pad = game.spot(game.toward(14), 9)
    if race is Race.TERRAN:
        # What undoes a structure's work, given to two at it; the same ids serve every race. First, while no creep lies
        # on the pad.
        for performer, ability, prepare in (
            (UnitTypeId.BARRACKS, AbilityId.CANCEL_LAST, _train_each),
            (UnitTypeId.COMMAND_CENTER, AbilityId.CANCEL, _morph_each),
            (UnitTypeId.SCV, AbilityId.HALT, _build_each),
            (UnitTypeId.SCV, AbilityId.CANCEL, _being_built),
        ):
            label = f"two {performer.name} given {ability.name} in one command, at work"
            run = partial(_group_ability, game, performer, ability.game_id, False, pad, prepare=prepare)
            trials.append(game.trial(label, run))
    given_generic: set[AbilityId] = set()
    for performer in performers:
        pylons = _power(game, performer, pad)
        made = game.create(performer, pad + _PAIR_SPOTS[0])
        if not made or made[0].unit_type != performer.game_id:
            game.kill([*made, *pylons])
            continue
        game.turn(8)
        offered = game.sandbox.offered([made[0].tag]).get(made[0].tag, [])
        carries = made[0].cargo_space_max > 0
        unloads: list[int] = []
        if carries:
            # A transport is offered its unloads only with something aboard.
            _load_each(game, made, pad)
            unloads = [each for each in game.sandbox.offered([made[0].tag]).get(made[0].tag, []) if each not in offered]
        game.kill([*made, *pylons])
        logger.info("{}: offered {}, loaded {}", performer.name, [_name(each) for each in offered], unloads)
        moves = any(AbilityId.get(each) is AbilityId.MOVE for each in offered)
        tried: set[AbilityId] = set()
        for ability, prepare in [*((each, None) for each in offered), *((each, _load_each) for each in unloads)]:
            curated = AbilityId.get(ability)
            row = None if curated is None else game.data.abilities.get(curated)
            if curated is None or row is None or curated in tried:
                continue
            # What costs is carried out by one unit of a command (in game), and needs no trial.
            if row.cost.minerals or row.cost.vespene or any(part in _raw_name(ability) for part in _NOT_GIVEN):
                continue
            if curated in _GENERIC:
                if curated in given_generic or not moves:
                    continue
                given_generic.add(curated)
            tried.add(curated)
            label = f"two {performer.name} given {curated.name} in one command"
            # A toggle that leaves creep is read where the unit stands, so it is not sent off first.
            sent_off = moves and prepare is None and "Creep" not in _raw_name(ability)
            run = partial(_group_ability, game, performer, ability, sent_off, pad, prepare=prepare)
            trials.append(game.trial(label, run))
    return trials


def _load_each(game: _Game, transports: list[raw_pb2.Unit], pad: Point) -> list[raw_pb2.Unit]:
    """Put a marine aboard each of `transports`, each loading its own."""
    marines = game.sandbox.spawn([(UnitTypeId.MARINE, game.player, _at(each) + (0, -1.5)) for each in transports])
    game.made.update(unit.tag for unit in marines)
    for transport, marine in zip(transports, marines, strict=False):
        game.order(AbilityId.LOAD, [transport], marine)
    game.until(
        lambda: all(game.units[each.tag].cargo_space_taken for each in transports if each.tag in game.units), limit=200
    )
    return transports


def _train_each(game: _Game, structures: list[raw_pb2.Unit], pad: Point) -> list[raw_pb2.Unit]:
    """Have each of `structures` train a marine, each on its own."""
    for structure in structures:
        game.order(_TRAIN, [structure])
    game.turn(4)
    return structures


def _morph_each(game: _Game, structures: list[raw_pb2.Unit], pad: Point) -> list[raw_pb2.Unit]:
    """Have each of `structures` morph into an orbital command, each on its own."""
    for structure in structures:
        game.order(_MORPH, [structure])
    game.turn(4)
    return structures


def _build_each(game: _Game, workers: list[raw_pb2.Unit], pad: Point) -> list[raw_pb2.Unit]:
    """Have each of `workers` build a depot of its own beside the pad, and wait until both are going up."""
    for worker, spot in zip(workers, _DEPOT_SPOTS, strict=True):
        game.order(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [worker], pad + spot)
    game.until(lambda: len(game.own(UnitTypeId.SUPPLY_DEPOT)) >= 2, limit=400)
    game.made.update(unit.tag for unit in game.own(UnitTypeId.SUPPLY_DEPOT))
    return workers


def _being_built(game: _Game, workers: list[raw_pb2.Unit], pad: Point) -> list[raw_pb2.Unit]:
    """The depots `workers` are building, each of its own."""
    _build_each(game, workers, pad)
    return game.own(UnitTypeId.SUPPLY_DEPOT)[:2]


def _group_ability(
    game: _Game,
    performer: UnitTypeId,
    ability: int,
    moves: bool,
    pad: Point,
    trial: Trial,
    *,
    prepare: _Prepare | None = None,
) -> None:
    curated = AbilityId.get(ability)
    aim_kind = game.aims.get(ability, _NOTHING)
    wants_unit = aim_kind in (_UNIT, _POINT_OR_UNIT)
    # What the last trial's dead leave appears a few steps after they die.
    game.turn(16)
    leftovers = [
        tag
        for tag, unit in game.units.items()
        if unit.owner == game.player and UnitTypeId.get(unit.unit_type) in _LEFTOVERS
    ]
    if leftovers:
        game.kill(leftovers)
    _power(game, performer, pad)
    requests = [(performer, game.player, pad + spot) for spot in _PAIR_SPOTS]
    if wants_unit:
        requests += [(target, game.enemy, pad + spot) for target, spot in _GROUP_ENEMY_AIMS]
        requests += [(target, game.player, pad + spot) for target, spot in _GROUP_OWN_AIMS]
        requests += [(target, NEUTRAL, pad + spot) for target, spot in _GROUP_NEUTRAL_AIMS]
        if performer is UnitTypeId.QUEEN:
            requests.append((_QUEENS_AIM[0], game.player, pad + _QUEENS_AIM[1]))
    if curated is AbilityId.LOAD_ALL:
        # Workers on each structure's far side, for it alone to take in.
        requests += [
            (UnitTypeId.SCV, game.player, pad + (spot[0] + (4.0 if spot[0] > 0 else -4.0), spot[1]))
            for spot in _PAIR_SPOTS
            for _ in range(2)
        ]
    made = game.sandbox.spawn(requests)
    game.made.update(unit.tag for unit in made)
    game.observe()
    pair = [unit for unit in made if unit.unit_type == performer.game_id and unit.owner == game.player][:2]
    if len(pair) < 2:
        trial.notes["class"] = "not made"
        return
    if prepare is not None:
        pair = prepare(game, pair, pad)
        if len(pair) < 2:
            trial.notes["class"] = "not prepared"
            return
        game.observe()
        pair = [game.units[unit.tag] for unit in pair if unit.tag in game.units]
    tags = [unit.tag for unit in pair]
    if pair[0].energy_max:
        game.set_energy(_PAIR_ENERGY, pair)
    # A medivac heals the hurt targets by itself, which spends energy as a cast does.
    if performer is UnitTypeId.MEDIVAC:
        toggle = raw_pb2.ActionRawToggleAutocast(ability_id=RawAbilityId.MedivacHeal_Heal, unit_tags=tags)
        game.act(sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(toggle_autocast=toggle)))
    # This player's target units are hurt, so what heals or repairs has something to do; its structures are left whole,
    # as a consume needs them.
    owned = (*_GROUP_OWN_AIMS, _QUEENS_AIM)
    whole = {target.game_id for target, _ in owned if Attribute.STRUCTURE in game.data.units[target].attributes}
    helped = [
        unit.tag for unit in made if unit.owner == game.player and unit.tag not in tags and unit.unit_type not in whole
    ]
    game.sandbox.set_value(debug_pb2.DebugSetUnitValue.Life, 20, helped)
    # Not 0, which a debug command reads as the maximum.
    game.sandbox.set_value(debug_pb2.DebugSetUnitValue.Shields, 1, helped)
    if moves:
        game.order(AbilityId.MOVE, tags, pad.towards(game.middle, _PAIR_MOVE_DISTANCE))
    game.turn(2)
    game.read("before", pair)
    before = {tag: _Seen.of(game.units[tag]) for tag in tags}
    effects_before = Counter(effect.effect_id for effect in game.effects)
    units_before = set(game.units)
    creep_before = game.creep
    aims: list[Target] = []
    if aim_kind in (_NOTHING, _POINT_OR_NOTHING):
        aims.append(None)
    if wants_unit:
        aims += [unit.tag for unit in made if unit.tag not in tags]
    if aim_kind in (_POINT, _POINT_OR_UNIT, _POINT_OR_NOTHING):
        aims += [pad + point for point in _GROUP_POINTS]
    verdict = "no aim"
    for aim in aims:
        verdict = game.order(ability, tags, aim)
        if verdict == "Success":
            trial.notes["aim"] = _aim_label(game, aim)
            break
    trial.notes["verdict"] = verdict
    signs: dict[int, set[str]] = {tag: set() for tag in tags}
    energy = dict.fromkeys(tags, 0.0)
    new_effects = 0
    new_units: Counter[str] = Counter()
    claimed: set[int] = set()
    last, previous = 0, before
    for at in _PAIR_READS:
        game.turn(at - last)
        last = at
        game.read(f"{at} after", pair)
        now = {tag: _Seen.of(game.units[tag]) for tag in tags if tag in game.units}
        for tag in tags:
            if tag not in game.units:
                signs[tag].add("gone")
        spawned = [unit for tag, unit in game.units.items() if tag not in units_before and unit.owner == game.player]
        for unit in spawned:
            # A unit first seen beside one of the pair, as a shade or a locust is, is that one's.
            nearest = min(now, key=lambda tag: now[tag].at.distance_to(_at(unit)), default=None)
            if unit.tag not in claimed and nearest is not None and now[nearest].at.distance_to(_at(unit)) < 4.0:
                signs[nearest].add("spawned")
            claimed.add(unit.tag)
        for tag, seen in now.items():
            first = before[tag]
            if at in _ORDER_READS and seen.orders != first.orders:
                signs[tag].add("orders changed")
            if abs(change := seen.energy - first.energy) > abs(energy[tag]):
                energy[tag] = change
            if seen.unit_type != first.unit_type:
                signs[tag].add("type")
            if any(ability_id is curated for ability_id, _ in seen.orders - first.orders):
                signs[tag].add("order")
            was_moving = any(ability_id is AbilityId.MOVE for ability_id, _ in first.orders)
            still_moving = any(ability_id is AbilityId.MOVE for ability_id, _ in seen.orders)
            if at == _PAIR_READS[0] and was_moving and not still_moving:
                signs[tag].add("move dropped")
            if seen.cloak != first.cloak:
                signs[tag].add("cloak")
            if seen.buffs - first.buffs:
                signs[tag].add("buff")
            if tag in previous and seen.at.distance_to(previous[tag].at) > _JUMP and at == _PAIR_READS[0]:
                signs[tag].add("jump")
            if seen.rally != first.rally:
                signs[tag].add("rally")
            if seen.cargo != first.cargo:
                signs[tag].add("cargo")
            if (
                creep_before is not None
                and game.creep is not None
                and game.creep[seen.at]
                and not creep_before[seen.at]
            ):
                signs[tag].add("creep")
        previous = {**previous, **now}
        effects_now = Counter(effect.effect_id for effect in game.effects)
        new_effects = max(new_effects, sum((effects_now - effects_before).values()))
        made_now = Counter(_type_name(unit.unit_type) for unit in spawned)
        new_units = made_now if sum(made_now.values()) > sum(new_units.values()) else new_units
    # A unit that spent energy cast; with none spent, one that gained more than its partner regained consumed.
    spent = [tag for tag in tags if energy[tag] < -_SPENT]
    if not spent:
        regained = min(energy.values())
        spent = [tag for tag in tags if energy[tag] > regained + _GAINED_OVER]
    decided_by, count = "nothing", 0
    if spent:
        decided_by, count = "energy", len(spent)
    elif new_effects:
        decided_by, count = "effects", min(new_effects, 2)
    else:
        # The first sign some unit shows decides, counting the units that show it. A gateway turns into a warp gate by
        # itself under `tech_tree`, so a rally comes before a type; a unit hit by its partner's ability shows a buff,
        # two nydus share their cargo, and the creep of a hatchery long gone recedes slowly, so those come last.
        for sign in ("rally", "type", "orders changed", "gone", "spawned", "jump", "cloak", "cargo", "creep", "buff"):
            if showing := sum(sign in signs[tag] for tag in tags):
                decided_by, count = sign, showing
                break
    trial.notes["energy changed"] = [round(energy[tag], 1) for tag in tags]
    trial.notes["signs"] = [sorted(signs[tag]) for tag in tags]
    trial.notes["new effects"] = new_effects
    trial.notes["new units"] = dict(new_units)
    trial.notes["decided by"] = decided_by
    if verdict != "Success":
        trial.notes["class"] = "refused"
    else:
        trial.notes["class"] = {0: "no trace", 1: "one", 2: "both"}[count]


def _power(game: _Game, performer: UnitTypeId, pad: Point) -> list[raw_pb2.Unit]:
    """Put up a pylon between the pair's spots if `performer` needs power, and return what was made."""
    if not game.data.units[performer].needs_power:
        return []
    return game.create(UnitTypeId.PYLON, pad + _PYLON_SPOT)


def _aim_label(game: _Game, aim: Target) -> str:
    """What `aim` is: "nothing", "point", or the unit it names and whose, "enemy MARAUDER" or "own SUPPLY_DEPOT"."""
    if aim is None:
        return "nothing"
    if isinstance(aim, Point):
        return "point"
    unit = game.units.get(aim if isinstance(aim, int) else aim.tag)
    if unit is None:
        return "a unit gone"
    whose = "own" if unit.owner == game.player else "enemy"
    return f"{whose} {_type_name(unit.unit_type)}"


_BASE_CHEATS = (Cheat.FREE, Cheat.FOOD)
_KEEPS_CHEATS = (*_BASE_CHEATS, Cheat.GOD, Cheat.COOLDOWN, Cheat.TECH_TREE)
# Not `free`, under which a spell spends no energy, and so leaves no trace of who cast it.
_GROUP_ABILITY_CHEATS = (Cheat.FOOD, Cheat.ALL_RESOURCES, Cheat.GOD, Cheat.COOLDOWN, Cheat.TECH_TREE)


@dataclass(frozen=True, slots=True)
class _Sweep:
    """One sweep: its race, trials, cheats, whether it plays in realtime, and the interface it joins with, raw unless
    it needs what only another carries."""

    race: Race
    trials: Callable[[_Game], list[Trial]]
    cheats: tuple[Cheat, ...] = _BASE_CHEATS
    realtime: bool = False
    interface: sc2api_pb2.InterfaceOptions | None = None


_FLYING_REACTORS = (
    ("barracks", UnitTypeId.BARRACKS_FLYING, RawAbilityId.Build_Reactor_Barracks),
    ("factory", UnitTypeId.FACTORY_FLYING, RawAbilityId.Build_Reactor_Factory),
    ("starport", UnitTypeId.STARPORT_FLYING, RawAbilityId.Build_Reactor_Starport),
)


def _add_on_while_flying(game: _Game) -> list[Trial]:
    """What a flying barracks, factory and starport do when told to build an add-on: with no point, at ground with
    room beside it, and at ground whose add-on place a supply depot fills."""
    trials: list[Trial] = []

    def flying_reactor(flying: UnitTypeId, reactor: int, aimed: str) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(flying, game.spot(game.toward(12), 4))
            if not made:
                trial.notes["class"] = "no barracks"
                return
            barracks = made[0]
            # Where it is to land, with room beside it for the add-on unless a depot is put there.
            site = game.spot(game.toward(24), 5)
            if aimed == "blocked":
                depots = game.create(UnitTypeId.SUPPLY_DEPOT, Point((site.x + 2.5, site.y - 0.5)))
                trial.notes["depot at"] = [[unit.pos.x, unit.pos.y] for unit in depots]
            target = None if aimed == "nothing" else site
            trial.notes["barracks from"] = [barracks.pos.x, barracks.pos.y]
            trial.notes["aimed at"] = None if target is None else [target.x, target.y]
            before = [game.minerals, game.vespene]
            trial.notes["verdict"] = game.order(reactor, [barracks], target)
            seen: list[object] = []
            for _ in range(60):
                game.turn(8)
                now = game.unit(barracks.tag)
                if now is None:
                    seen.append("gone")
                    break
                kind = UnitTypeId.get(now.unit_type)
                name = kind.name if kind else now.unit_type
                where = [round(now.pos.x, 1), round(now.pos.y, 1)]
                orders = [_order(order) for order in now.orders]
                purse = [game.minerals, game.vespene]
                seen.append([game.step, name, where, orders, bool(now.add_on_tag), purse])
                if now.add_on_tag or not now.orders:
                    break
            trial.notes["step, type, at, orders, add-on, purse"] = seen
            trial.notes["purse before and after"] = [before, [game.minerals, game.vespene]]

        return run

    for structure, flying, reactor in _FLYING_REACTORS:
        for aimed, name in (
            ("nothing", f"a flying {structure} given a reactor with no point"),
            ("free", f"a flying {structure} given a reactor at ground with room beside it"),
            ("blocked", f"a flying {structure} given a reactor at ground whose add-on place a depot fills"),
        ):
            trials.append(game.trial(name, flying_reactor(flying, reactor, aimed)))
    return trials


# --- An add-on whose site a unit stands on


def _add_on_site_held(game: _Game) -> list[Trial]:
    """What a barracks, factory and starport do with an add-on's command while a unit stands where the add-on goes,
    and with the commands that follow once the unit is gone."""
    trials: list[Trial] = []
    # Each structure with its type, its tech lab's and its reactor's ability, and what cancels its add-on.
    add_on_hosts = (
        (
            "barracks",
            UnitTypeId.BARRACKS,
            RawAbilityId.Build_TechLab_Barracks,
            RawAbilityId.Build_Reactor_Barracks,
            RawAbilityId.Cancel_BarracksAddOn,
        ),
        (
            "factory",
            UnitTypeId.FACTORY,
            RawAbilityId.Build_TechLab_Factory,
            RawAbilityId.Build_Reactor_Factory,
            RawAbilityId.Cancel_FactoryAddOn,
        ),
        (
            "starport",
            UnitTypeId.STARPORT,
            RawAbilityId.Build_TechLab_Starport,
            RawAbilityId.Build_Reactor_Starport,
            RawAbilityId.Cancel_StarportAddOn,
        ),
    )

    def site_of(host: raw_pb2.Unit) -> Point:
        return Point((host.pos.x + 2.5, host.pos.y - 0.5))

    def command_add_on(
        trial: Trial,
        label: str,
        host: raw_pb2.Unit,
        add_on: RawAbilityId,
        cancel: RawAbilityId,
        *,
        target: Point | None = None,
        each_step: Callable[[], object] | None = None,
        watched: raw_pb2.Unit | None = None,
    ) -> bool:
        """Command `add_on` on `host`, at `target` if given, and record under `label` the verdict, the orders `host`
        shows in each of the 8 steps after, the action errors and the purse, with where `watched` stands and its
        orders; whether an order showed. One that did is cancelled, so that the next command finds `host` idle.
        `each_step` is called before every step."""
        commands = trial.notes.setdefault("commands", [])
        assert isinstance(commands, list)
        errors_before = len(trial.errors)
        purse = [game.minerals, game.vespene]
        entry: dict[str, object] = {"label": label, "add-on": _name(add_on), "step": game.step}
        if watched is not None and (now := game.unit(watched.tag)) is not None:
            entry["unit at"] = [round(now.pos.x, 2), round(now.pos.y, 2)]
            entry["unit's orders"] = [_order(order)["ability"] for order in now.orders]
        if target is not None:
            entry["aimed at"] = [target.x, target.y]
        answers = game.sandbox.placement_answers(_game_id_of(add_on), [site_of(host)])
        entry["placement query at the site"] = error_pb2.ActionResult.Name(answers[0])
        entry["verdict"] = game.order(add_on, [host], target)
        orders_each_step: list[list[object]] = []
        for _ in range(8):
            if each_step is not None:
                each_step()
            game.turn(1)
            now = game.unit(host.tag)
            orders_each_step.append([] if now is None else [_order(order)["ability"] for order in now.orders])
        taken = any(orders_each_step)
        entry["orders in each of 8 steps"] = orders_each_step
        entry["errors"] = trial.errors[errors_before:]
        entry["purse before and after"] = [purse, [game.minerals, game.vespene]]
        entry["taken"] = taken
        if taken:
            entry["cancel"] = game.order(cancel, [host])
            game.turn(8)
        commands.append(entry)
        return taken

    def kill_and_wait_until_gone(unit: raw_pb2.Unit) -> None:
        game.kill([unit])
        game.until(lambda: game.unit(unit.tag) is None, limit=64)
        game.turn(8)

    def dropped_for_good(
        host_type: UnitTypeId, first: RawAbilityId, other: RawAbilityId, cancel: RawAbilityId
    ) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(host_type, game.spot(game.toward(14), 4))
            drones = game.create(UnitTypeId.DRONE, site_of(made[0]), owner=game.enemy) if made else []
            if not drones:
                trial.notes["class"] = "not made"
                return
            (host,), (drone,) = made, drones
            command_add_on(trial, "an enemy drone on the site", host, first, cancel, watched=drone)
            kill_and_wait_until_gone(drone)
            command_add_on(trial, "the drone gone", host, first, cancel)
            game.turn(400)
            command_add_on(trial, "400 steps on", host, first, cancel)
            command_add_on(trial, "the other kind", host, other, cancel)
            command_add_on(trial, "after the other kind, commanded and cancelled", host, first, cancel)

        return run

    for structure, host_type, tech_lab, reactor, cancel in add_on_hosts:
        for kind, first, other in (("tech lab", tech_lab, reactor), ("reactor", reactor, tech_lab)):
            name = f"a {structure} given a {kind} with an enemy drone on its site, then with it gone"
            trials.append(game.trial(name, dropped_for_good(host_type, first, other, cancel)))

    def at_its_own_position(
        host_type: UnitTypeId, first: RawAbilityId, cancel: RawAbilityId, *, blocked: bool
    ) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(host_type, game.spot(game.toward(14), 4))
            if not made:
                trial.notes["class"] = "not made"
                return
            (host,) = made
            if not blocked:
                command_add_on(trial, "at its own position, its site free", host, first, cancel, target=_at(host))
                return
            drones = game.create(UnitTypeId.DRONE, site_of(host), owner=game.enemy)
            if not drones:
                trial.notes["class"] = "not made"
                return
            (drone,) = drones
            label = "at its own position, an enemy drone on the site"
            command_add_on(trial, label, host, first, cancel, target=_at(host), watched=drone)
            kill_and_wait_until_gone(drone)
            command_add_on(trial, "with no point, the drone gone", host, first, cancel)

        return run

    def dropped_then_at_its_own_position(
        host_type: UnitTypeId, first: RawAbilityId, cancel: RawAbilityId
    ) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(host_type, game.spot(game.toward(14), 4))
            drones = game.create(UnitTypeId.DRONE, site_of(made[0]), owner=game.enemy) if made else []
            if not drones:
                trial.notes["class"] = "not made"
                return
            (host,), (drone,) = made, drones
            command_add_on(trial, "with no point, an enemy drone on the site", host, first, cancel, watched=drone)
            kill_and_wait_until_gone(drone)
            command_add_on(trial, "with no point, the drone gone", host, first, cancel)
            command_add_on(trial, "at its own position", host, first, cancel, target=_at(host))
            command_add_on(trial, "with no point again", host, first, cancel)

        return run

    for structure, host_type, tech_lab, reactor, cancel in add_on_hosts:
        for kind, first in (("tech lab", tech_lab), ("reactor", reactor)):
            name = f"a {structure} given a {kind} at its own position"
            trials.append(game.trial(name, at_its_own_position(host_type, first, cancel, blocked=False)))
            name = (
                f"a {structure} given a {kind} at its own position with an enemy drone on its site, then with it gone"
            )
            trials.append(game.trial(name, at_its_own_position(host_type, first, cancel, blocked=True)))
            name = f"a {structure} that dropped a {kind}, given it at its own position"
            trials.append(game.trial(name, dropped_then_at_its_own_position(host_type, first, cancel)))

    _, barracks_type, tech_lab, reactor, cancel = add_on_hosts[0]

    def unit_on_the_site(
        unit_type: UnitTypeId, owner: int, doing: str, *, aimed_at_its_own_position: bool
    ) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(barracks_type, game.spot(game.toward(14), 4))
            units = game.create(unit_type, site_of(made[0]), owner=owner) if made else []
            if not units:
                trial.notes["class"] = "not made"
                return
            (host,), (unit,) = made, units
            site = site_of(host)

            def ordered_back() -> object:
                return game.order(AbilityId.MOVE, [unit], site)

            each_step = ordered_back if doing == "ordered back onto it every step" else None
            if doing == "holding position":
                trial.notes["hold"] = game.order(AbilityId.HOLD_POSITION, [unit])
                game.turn(4)
            elif doing == "holding position, in no observation since":
                trial.notes["hold"] = game.order(AbilityId.HOLD_POSITION, [unit])
                # Stepped past the harness, which observes after every step it takes.
                game.client.step(4)
            label = "at its own position, the unit on the site" if aimed_at_its_own_position else "the unit on the site"
            target = _at(host) if aimed_at_its_own_position else None
            if command_add_on(trial, label, host, tech_lab, cancel, target=target, each_step=each_step, watched=unit):
                return
            kill_and_wait_until_gone(unit)
            if not command_add_on(trial, "with no point, the unit gone", host, tech_lab, cancel):
                command_add_on(trial, "the other kind", host, reactor, cancel)

        return run

    for unit_name, unit_type, owner, doing in (
        ("an enemy probe", UnitTypeId.PROBE, game.enemy, "idle"),
        ("an enemy overlord", UnitTypeId.OVERLORD, game.enemy, "idle"),
        # Owner 0 is a neutral unit's.
        ("a neutral drone", UnitTypeId.DRONE, 0, "idle"),
        ("a marine of its own", UnitTypeId.MARINE, game.player, "idle"),
        ("a marine of its own", UnitTypeId.MARINE, game.player, "ordered back onto it every step"),
        ("a marine of its own", UnitTypeId.MARINE, game.player, "holding position"),
        ("a marine of its own", UnitTypeId.MARINE, game.player, "holding position, in no observation since"),
        ("an SCV of its own", UnitTypeId.SCV, game.player, "holding position"),
        ("a sieged tank of its own", UnitTypeId.SIEGE_TANK_SIEGED, game.player, "idle"),
        ("a burrowed widow mine of its own", UnitTypeId.WIDOW_MINE_BURROWED, game.player, "idle"),
        ("a supply depot of its own", UnitTypeId.SUPPLY_DEPOT, game.player, "idle"),
    ):
        for aimed_at_its_own_position in (False, True):
            where_aimed = " at its own position" if aimed_at_its_own_position else ""
            name = f"a barracks given a tech lab{where_aimed} with {unit_name} on its site, {doing}"
            run = unit_on_the_site(unit_type, owner, doing, aimed_at_its_own_position=aimed_at_its_own_position)
            trials.append(game.trial(name, run))

    def unit_near_the_site(unit_type: UnitTypeId, offset: tuple[float, float]) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(barracks_type, game.spot(game.toward(14), 5))
            units = game.create(unit_type, site_of(made[0]) + offset, owner=game.enemy) if made else []
            if not units:
                trial.notes["class"] = "not made"
                return
            (host,), (unit,) = made, units
            site = site_of(host)
            trial.notes["site, the unit's radius"] = [[site.x, site.y], round(unit.radius, 4)]
            command_add_on(trial, "the unit near the site", host, tech_lab, cancel, watched=unit)

        return run

    # Units that stay where they are put: neither attacks, so neither walks up to the barracks.
    for unit_name, unit_type in (("drone", UnitTypeId.DRONE), ("infestor", UnitTypeId.INFESTOR)):
        for direction, across, up in (("right of", 1.0, 0.0), ("above", 0.0, 1.0), ("below", 0.0, -1.0)):
            for distance in (1.0, 1.1, 1.2, 1.3, 1.4, 1.6, 1.8):
                name = f"a barracks given a tech lab with an enemy {unit_name} {distance} {direction} its site's center"
                trials.append(game.trial(name, unit_near_the_site(unit_type, (across * distance, up * distance))))

    def lifted_and_landed(first: RawAbilityId, *, elsewhere: bool) -> Callable[[Trial], None]:
        def run(trial: Trial) -> None:
            made = game.create(barracks_type, game.spot(game.toward(14), 4))
            drones = game.create(UnitTypeId.DRONE, site_of(made[0]), owner=game.enemy) if made else []
            if not drones:
                trial.notes["class"] = "not made"
                return
            (host,), (drone,) = made, drones
            command_add_on(trial, "an enemy drone on the site", host, first, cancel, watched=drone)
            kill_and_wait_until_gone(drone)
            command_add_on(trial, "the drone gone", host, first, cancel)
            land_at = game.spot(game.toward(28), 5) if elsewhere else _at(host)

            def has_settled(*, flying: bool) -> bool:
                now = game.unit(host.tag)
                return now is None or (now.is_flying == flying and not now.orders)

            trial.notes["lift"] = game.order(RawAbilityId.Lift_Barracks, [host])
            game.turn(1)
            game.until(lambda: has_settled(flying=True), limit=400)
            trial.notes["land"] = game.order(RawAbilityId.Land_Barracks, [host], land_at)
            game.turn(1)
            game.until(lambda: has_settled(flying=False), limit=800)
            if (now := game.unit(host.tag)) is None:
                trial.notes["class"] = "the barracks is gone"
                return
            trial.notes["landed at, flying"] = [[now.pos.x, now.pos.y], now.is_flying]
            command_add_on(trial, "lifted and landed", now, first, cancel)

        return run

    for kind, first in (("tech lab", tech_lab), ("reactor", reactor)):
        for elsewhere in (False, True):
            where = "elsewhere" if elsewhere else "on the same spot"
            name = f"a barracks that dropped a {kind}, lifted and landed {where}"
            trials.append(game.trial(name, lifted_and_landed(first, elsewhere=elsewhere)))
    return trials


# --- What the game does with an order it cannot carry out yet


def _watch(game: _Game, tag: int, trial: Trial, *, steps: int, done: Callable[[raw_pb2.Unit], bool]) -> None:
    """Record the unit `tag`'s type, place, orders and the purse every 8 steps, for at most `steps` or until `done`."""
    seen: list[object] = []
    for _ in range(steps // 8):
        game.turn(8)
        now = game.unit(tag)
        if now is None:
            seen.append([game.step, "gone"])
            break
        at = [round(now.pos.x, 1), round(now.pos.y, 1)]
        seen.append([game.step, _type_name(now.unit_type), at, [_order(order) for order in now.orders], game.minerals])
        if done(now):
            break
    trial.notes["step, type, at, orders, minerals"] = seen


def _queue_cases(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for worker, build, near in (
        (UnitTypeId.SCV, AbilityId.SCV_BUILD_SUPPLY_DEPOT, None),
        (UnitTypeId.PROBE, AbilityId.PROBE_BUILD_PYLON, None),
        (UnitTypeId.DRONE, AbilityId.DRONE_MORPH_SPAWNING_POOL, UnitTypeId.HATCHERY),
    ):
        label = f"a {worker.name} given {build.name} 30 away"
        trials.append(game.trial(label, partial(_far_build, game, worker, build, near, False)))
    label = "an SCV given SCV_BUILD_SUPPLY_DEPOT 30 away, whose site a depot fills before it arrives"
    trials.append(
        game.trial(label, partial(_far_build, game, UnitTypeId.SCV, AbilityId.SCV_BUILD_SUPPLY_DEPOT, None, True))
    )
    for flying, land, then in (
        (
            UnitTypeId.COMMAND_CENTER_FLYING,
            RawAbilityId.Land_CommandCenter,
            AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND,
        ),
        (UnitTypeId.COMMAND_CENTER_FLYING, RawAbilityId.Land_CommandCenter, AbilityId.COMMAND_CENTER_TRAIN_SCV),
        (UnitTypeId.BARRACKS_FLYING, RawAbilityId.Land_Barracks, AbilityId.BARRACKS_TRAIN_MARINE),
    ):
        label = f"a {flying.name} given {land.name} 15 away, then {then.name} queued"
        trials.append(game.trial(label, partial(_land_then, game, flying, land, then)))
    return trials


def _close_enough(game: _Game) -> list[Trial]:
    trials: list[Trial] = []
    for worker, build in (
        (UnitTypeId.SCV, AbilityId.SCV_BUILD_SUPPLY_DEPOT),
        (UnitTypeId.PROBE, AbilityId.PROBE_BUILD_PYLON),
    ):
        for within in (None, 8.0, 4.0, 2.0, 1.0, 0.5):
            when = "from the start" if within is None else f"once within {within} of its site"
            label = f"a {worker.name} walking 30 to build, given {build.name} {when}"
            trials.append(game.trial(label, partial(_build_within, game, worker, build, within)))
    return trials


def _build_within(game: _Game, worker: UnitTypeId, build: AbilityId, within: float | None, trial: Trial) -> None:
    """Walk `worker` toward a site 30 away and order `build` there once within `within` of it, or from the start, and
    record the step the order went out and the step the structure was first seen."""
    start = game.spot(game.toward(8), 2)
    site = game.spot(start.towards(game.middle, 30), 3)
    made = game.create(worker, start)
    if not made:
        trial.notes["class"] = "not made"
        return
    tag = made[0].tag
    begun = game.step
    if within is not None:
        game.order(AbilityId.MOVE, [tag], site)
        game.until(lambda: (now := game.unit(tag)) is not None and _at(now).distance_to(site) <= within, limit=900)
    trial.notes["ordered after"] = game.step - begun
    trial.notes["distance left"] = round(_at(game.units[tag]).distance_to(site), 2)
    trial.notes["verdict"] = game.order(build, [tag], site)
    product = UnitTypeId.SUPPLY_DEPOT if worker is UnitTypeId.SCV else UnitTypeId.PYLON

    def at_site(display: int) -> bool:
        return any(
            unit.unit_type == product.game_id and unit.display_type == display and _at(unit).distance_to(site) < 1
            for unit in game.units.values()
        )

    # The game shows a placeholder where a build is ordered, the step after the order, until the builder starts it.
    game.turn(1)
    trial.notes["placeholder seen"] = at_site(_PLACEHOLDER)
    trial.notes["seen"] = game.until(lambda: at_site(raw_pb2.DisplayType.Visible), limit=900)
    trial.notes["structure seen after"] = game.step - begun


def _far_build(
    game: _Game, worker: UnitTypeId, build: AbilityId, near: UnitTypeId | None, blocked: bool, trial: Trial
) -> None:
    """Order `worker` to build 30 away, beside a `near` of this player's if given, and watch it and the purse."""
    start = game.spot(game.toward(8), 2)
    site_area = game.spot(start.towards(game.middle, 30), 6)
    if near is not None:
        # A spawning pool goes on creep, which a hatchery spreads around itself.
        game.create(near, site_area + (3, 0))
        game.turn(32)
    site = site_area - (3, 0)
    made = game.create(worker, start)
    if not made:
        trial.notes["class"] = "not made"
        return
    tag = made[0].tag
    game.turn(4)
    trial.notes["minerals before"] = game.minerals
    trial.notes["verdict"] = game.order(build, [tag], site)
    trial.notes["distance"] = round(_at(game.units[tag]).distance_to(site), 1)
    if blocked:
        game.turn(16)
        trial.notes["blocked by"] = [_type_name(unit.unit_type) for unit in game.create(UnitTypeId.SUPPLY_DEPOT, site)]
    _watch(game, tag, trial, steps=640, done=lambda now: not now.orders)
    trial.notes["minerals after"] = game.minerals
    trial.notes["at the site"] = [
        _type_name(unit.unit_type) for unit in game.units.values() if _at(unit).distance_to(site) < 1.5
    ]


def _land_then(game: _Game, flying: UnitTypeId, land: int, then: AbilityId, trial: Trial) -> None:
    """Order a flying structure to land 15 away, then `then` queued behind it, and watch what it becomes."""
    made = game.create(flying, game.spot(game.toward(10), 4))
    if not made:
        trial.notes["class"] = "not made"
        return
    tag = made[0].tag
    site = game.spot(_at(made[0]).towards(game.middle, 15), 5)
    trial.notes["minerals before"] = game.minerals
    trial.notes["land"] = game.order(land, [tag], site)
    trial.notes["then"] = game.order(then, [tag], queued=True)
    _watch(game, tag, trial, steps=1200, done=lambda now: not now.orders)
    trial.notes["minerals after"] = game.minerals


def _one_command_many_makers(game: _Game) -> list[Trial]:
    """Whether one command naming several structures is carried out by each or by one.

    A group move sends every unit; a spell, a structure and a morph are carried out by one of the group
    (docs/reference/game-behavior/abilities-and-orders.md). A train, a research and an add-on had not been tried.
    """
    trials: list[Trial] = []

    def trained(trial: Trial) -> None:
        made = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 4), count=3)
        trial.notes["barracks"] = [unit.tag for unit in made]
        before = [game.minerals, game.vespene]
        trial.notes["verdict"] = game.order(_MARINE, made)
        game.turn(4)
        trial.notes["purse before and after"] = [before, [game.minerals, game.vespene]]
        game.read("given one train naming three barracks", made)
        trial.notes["orders each"] = [[_order(order) for order in (game.unit(u.tag) or u).orders] for u in made]

    trials.append(game.trial("one train naming three barracks", trained))

    def researched(trial: Trial) -> None:
        made = game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(16), 4), count=2)
        before = [game.minerals, game.vespene]
        trial.notes["verdict"] = game.order(RawAbilityId.Research_TerranInfantryWeapons, made)
        game.turn(4)
        trial.notes["purse before and after"] = [before, [game.minerals, game.vespene]]
        game.read("given one research naming two bays", made)
        trial.notes["orders each"] = [[_order(order) for order in (game.unit(u.tag) or u).orders] for u in made]

    trials.append(game.trial("one research naming two engineering bays", researched))

    def one_reactor(barracks: int, blocked: int) -> Callable[[Trial], None]:
        """A trial giving one reactor, aimed at nothing as a bot's add-ons usually are, to `barracks` barracks, with a
        supply depot where the reactor would stand for the first `blocked` of them."""

        def run(trial: Trial) -> None:
            made: list[raw_pb2.Unit] = []
            for index in range(barracks):
                made += game.create(UnitTypeId.BARRACKS, game.spot(game.toward(20 + 9 * index), 4))
            depots: list[raw_pb2.Unit] = []
            for host in made[:blocked]:
                # An add-on stands 2.5 right of its structure's center and 0.5 down, so a depot there fills its place.
                depots += game.create(UnitTypeId.SUPPLY_DEPOT, Point((host.pos.x + 2.5, host.pos.y - 0.5)))
            trial.notes["barracks at"] = [[unit.pos.x, unit.pos.y] for unit in made]
            trial.notes["depots at"] = [[unit.pos.x, unit.pos.y] for unit in depots]
            before = [game.minerals, game.vespene]
            trial.notes["verdict"] = game.order(RawAbilityId.Build_Reactor_Barracks, made)
            game.turn(4)
            trial.notes["purse before and after"] = [before, [game.minerals, game.vespene]]
            trial.notes["orders each"] = [[_order(order) for order in (game.unit(u.tag) or u).orders] for u in made]
            game.turn(20)
            game.read("24 steps after the reactor was ordered", made)
            trial.notes["an add-on each, 24 steps on"] = [bool((game.unit(u.tag) or u).add_on_tag) for u in made]

        return run

    for barracks, blocked, name in (
        (1, 0, "one reactor to one barracks, its side free"),
        (1, 1, "one reactor to one barracks, its side blocked"),
        (2, 0, "one reactor naming two barracks"),
        (2, 1, "one reactor naming two barracks, the first one's side blocked"),
    ):
        trials.append(game.trial(name, one_reactor(barracks, blocked)))

    def merged(trial: Trial) -> None:
        templar = game.create(UnitTypeId.HIGH_TEMPLAR, game.spot(game.toward(24), 1), count=2)
        before = [game.minerals, game.vespene]
        trial.notes["verdict"] = game.order(AbilityId.MORPH_ARCHON, templar)
        trial.notes["archon seen"] = game.until(lambda: bool(game.own(UnitTypeId.ARCHON)), steps=8, limit=640)
        trial.notes["purse before and once merged"] = [before, [game.minerals, game.vespene]]

    trials.append(game.trial("one archon naming two high templar", merged))

    return trials


def _one_command_each(game: _Game) -> list[Trial]:
    """What several units each given the same order, one command each in one request, carry out, and what is charged.

    One command naming them has only one carry out a train, a research, an add-on, a morph, a spell or a build
    (docs/reference/game-behavior/abilities-and-orders.md). The SCVs the game starts with are stopped first, so that
    nothing mined comes into the purse.
    """
    game.order(AbilityId.STOP, game.own(UnitTypeId.SCV))
    game.turn(16)
    trials: list[Trial] = []

    def each(ability: Ability, units: Sequence[raw_pb2.Unit], target: Target = None) -> list[str]:
        """Give each of `units` `ability` in a command of its own, all in one request."""
        return game.act(*(game.command(ability, [unit], target) for unit in units))

    def made_since(before: set[int], unit_type: UnitTypeId) -> list[raw_pb2.Unit]:
        """The units of `unit_type` the observation lists that `before` does not hold."""
        return [unit for tag, unit in game.units.items() if tag not in before and unit.unit_type == unit_type.game_id]

    def given(label: str, ability: Ability, units: Sequence[raw_pb2.Unit], target: Target, trial: Trial) -> None:
        """Give `units` `ability` one command each, and record the purse and their orders 4 and 24 steps on."""
        purse = [[game.minerals, game.vespene]]
        trial.notes["verdicts"] = each(ability, units, target)
        for steps, since in ((4, 4), (20, 24)):
            game.turn(steps)
            purse.append([game.minerals, game.vespene])
            game.read(f"{label}, {since} steps on", units)
        trial.notes["purse before, 4 and 24 steps on"] = purse
        trial.notes["orders each"] = [[_order(order) for order in (game.unit(u.tag) or u).orders] for u in units]

    def trains(trial: Trial) -> None:
        made = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(12), 4), count=3)
        given("a marine to each of three barracks", _MARINE, made, None, trial)

    trials.append(game.trial("a train to each of three barracks", trains))

    def researches(trial: Trial) -> None:
        made = game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(16), 4), count=2)
        given(
            "one research to each of two bays", AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, made, None, trial
        )

    trials.append(game.trial("the same research to each of two engineering bays", researches))

    def reactors(trial: Trial) -> None:
        made: list[raw_pb2.Unit] = []
        for index in range(2):
            made += game.create(UnitTypeId.BARRACKS, game.spot(game.toward(20 + 9 * index), 4))
        before = set(game.units)
        given("a reactor to each of two barracks", RawAbilityId.Build_Reactor_Barracks, made, None, trial)
        trial.notes["reactors seen, 24 steps on"] = len(made_since(before, UnitTypeId.REACTOR_BARRACKS))

    trials.append(game.trial("a reactor to each of two barracks", reactors))

    def orbitals(trial: Trial) -> None:
        # What an orbital command needs.
        game.create(UnitTypeId.BARRACKS, game.spot(game.toward(8), 3))
        made = [game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(14), 3))[0] for _ in range(2)]
        given("an orbital to each of two command centers", _ORBITAL, made, None, trial)

    trials.append(game.trial("an orbital to each of two command centers", orbitals))

    def depots(trial: Trial, *, one_site: bool) -> None:
        sites = [_depot_site(game, trial)] * 2 if one_site else [_depot_site(game, trial) for _ in range(2)]
        trial.notes["sites"] = [[site.x, site.y] for site in sites]
        builders = [game.create(UnitTypeId.SCV, site + (3, 0))[0] for site in sites]
        purse = [game.minerals]
        trial.notes["verdicts"] = game.act(
            *(
                game.command(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [builder], site)
                for builder, site in zip(builders, sites, strict=True)
            )
        )
        for steps, since in ((1, 1), (3, 4), (60, 64)):
            game.turn(steps)
            purse.append(game.minerals)
            game.read(f"the SCVs, {since} steps on", builders)
        trial.notes["minerals before, 1, 4 and 64 steps on"] = purse
        trial.notes["orders each, 64 steps on"] = [
            [_order(order) for order in (game.unit(u.tag) or u).orders] for u in builders
        ]
        trial.notes["depots at the sites, 64 steps on"] = [
            [unit.tag, raw_pb2.DisplayType.Name(unit.display_type), round(unit.build_progress, 2)]
            for unit in game.units.values()
            if unit.unit_type == UnitTypeId.SUPPLY_DEPOT.game_id
            and any(_at(unit).distance_to(site) < 1.5 for site in sites)
        ]

    trials.append(game.trial("a depot at one site to each of two SCVs", partial(depots, one_site=True)))
    trials.append(game.trial("a depot at a site of its own to each of two SCVs", partial(depots, one_site=False)))

    def mules(trial: Trial) -> None:
        made = [game.create(UnitTypeId.ORBITAL_COMMAND, game.spot(game.toward(14), 3))[0] for _ in range(2)]
        game.set_energy(50, made)
        game.turn(2)
        before = set(game.units)
        ordered = game.step
        given(
            "a MULE at one field from each of two orbitals",
            AbilityId.ORBITAL_COMMAND_CALLDOWN_MULE,
            made,
            _nearest_field(game),
            trial,
        )
        trial.notes["energy each, 24 steps on"] = [round((game.unit(u.tag) or u).energy, 1) for u in made]
        # A MULE lands a while after it is called down.
        game.until(lambda: len(made_since(before, UnitTypeId.MULE)) >= 2, steps=4, limit=240)
        trial.notes["MULEs seen, and steps since the order"] = [
            len(made_since(before, UnitTypeId.MULE)),
            game.step - ordered,
        ]

    trials.append(game.trial("a MULE at one field from each of two orbital commands", mules))

    def at_one_point(
        made: Sequence[raw_pb2.Unit], ability: Ability, point: Point, product: UnitTypeId, trial: Trial
    ) -> None:
        """Give each of `made` `ability` at `point`, a command each, and record the verdicts, the purse, the action
        errors, the `product`s near the point as they settle, every 16 steps for 320, and each unit's orders then."""
        purse = [[game.minerals, game.vespene]]
        trial.notes["verdicts"] = each(ability, made, point)
        near: list[list[object]] = []
        for _ in range(20):
            game.turn(16)
            purse.append([game.minerals, game.vespene])
            near.append(
                [
                    [unit.tag, raw_pb2.DisplayType.Name(unit.display_type), round(_at(unit).distance_to(point), 1)]
                    for unit in game.units.values()
                    if unit.unit_type == product.game_id and _at(unit).distance_to(point) < 6
                ]
            )
        trial.notes["purse every 16 steps"] = purse
        trial.notes[f"{product.name}s within 6 of the point, every 16 steps: tag, display, distance"] = near
        trial.notes["orders each"] = [[_order(order) for order in (game.unit(u.tag) or u).orders] for u in made]
        trial.notes["types each"] = [_type_name((game.unit(u.tag) or u).unit_type) for u in made]

    def landings(trial: Trial) -> None:
        point = game.spot(game.toward(24), 4)
        made = [game.create(UnitTypeId.BARRACKS_FLYING, point + (0, dy))[0] for dy in (-3, 3)]
        trial.notes["point"] = [point.x, point.y]
        at_one_point(made, AbilityId.LAND, point, UnitTypeId.BARRACKS, trial)

    trials.append(game.trial("a landing at one point to each of two flying barracks", landings))

    def rootings(trial: Trial) -> None:
        hatchery = game.create(UnitTypeId.HATCHERY, game.spot(game.toward(20), 6))[0]
        candidates = [_at(hatchery) + offset for offset in ((6, 0), (-6, 0), (0, 6), (0, -6))]
        # Creep spreads from a new hatchery over a while; a spine crawler needs it under all four of its tiles.
        game.turn(400)
        placeable = game.sandbox.placeable(AbilityId.DRONE_MORPH_SPINE_CRAWLER.game_id, candidates)
        trial.notes["placeable"] = placeable
        if not any(placeable):
            trial.notes["class"] = "no place to root"
            return
        point = candidates[placeable.index(True)]
        made = game.create(UnitTypeId.SPINE_CRAWLER_UPROOTED, point + (0, 3), count=2)
        trial.notes["point"] = [point.x, point.y]
        at_one_point(made, AbilityId.ROOT, point, UnitTypeId.SPINE_CRAWLER, trial)

    trials.append(game.trial("a rooting at one point to each of two spine crawlers", rootings))

    def warp_ins(trial: Trial) -> None:
        pad = game.spot(game.toward(16), 5)
        spawned = game.sandbox.spawn(
            [
                (UnitTypeId.PYLON, game.player, pad),
                *((UnitTypeId.WARP_GATE, game.player, pad + (dx, 4)) for dx in (-3, 3)),
            ]
        )
        game.made.update(unit.tag for unit in spawned)
        game.turn(4)
        gates = [unit for unit in spawned if unit.unit_type == UnitTypeId.WARP_GATE.game_id]
        point = pad + (3.5, -1)
        trial.notes["point"] = [point.x, point.y]
        at_one_point(gates, AbilityId.WARP_GATE_WARP_IN_ZEALOT, point, UnitTypeId.ZEALOT, trial)

    trials.append(game.trial("a zealot warped in at one point by each of two warp gates", warp_ins))

    return trials


def _research_ends(game: _Game) -> list[Trial]:
    """How a research ends, read every step: when its order leaves the structure against when the upgrade arrives,
    and what a cancel and the structure's death leave. The research takes its full time."""
    weapons = AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1
    armor = AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_ARMOR_1

    def researching(tag: int, ability: AbilityId) -> bool:
        return progress_of(tag, ability) is not None

    def progress_of(tag: int, ability: AbilityId) -> float | None:
        unit = game.unit(tag)
        orders = [] if unit is None else [order for order in unit.orders if order.ability_id == ability.game_id]
        return orders[0].progress if orders else None

    def bay(trial: Trial, ability: AbilityId) -> raw_pb2.Unit | None:
        made = game.create(UnitTypeId.ENGINEERING_BAY, game.spot(game.toward(12), 4))
        if not made:
            trial.notes["class"] = "not made"
            return None
        trial.notes["verdict"] = game.order(ability, made)
        trial.notes["ordered at"] = game.step
        return made[0]

    def ended(trial: Trial, *, cancel: bool) -> None:
        if (structure := bay(trial, armor)) is None:
            return
        if not game.until(lambda: researching(structure.tag, armor), limit=16):
            trial.notes["class"] = "never shown"
            return
        trial.notes["first shown at"] = game.step
        game.turn(64)
        purse = [game.minerals, game.vespene]
        if cancel:
            trial.notes["cancel"] = game.order(AbilityId.CANCEL_LAST, [structure])
        else:
            game.kill([structure])
        rows: list[list[object]] = []
        for _ in range(16):
            game.turn(1)
            rows.append([game.step, researching(structure.tag, armor), game.unit(structure.tag) is not None])
        trial.notes["purse before, and 16 steps after"] = [purse, [game.minerals, game.vespene]]
        trial.notes["step, still researching, bay listed"] = rows
        trial.notes["upgrade arrived"] = UpgradeId.TERRAN_INFANTRY_ARMOR_1.game_id in game.upgrades

    trials = [
        game.trial("a research cancelled 64 steps in", partial(ended, cancel=True)),
        game.trial("a research whose structure dies 64 steps in", partial(ended, cancel=False)),
    ]

    def finished(trial: Trial, ability: AbilityId, upgrade: UpgradeId) -> None:
        if (structure := bay(trial, ability)) is None:
            return
        research_steps = game.data.upgrades[upgrade].cost.time.nearest_step
        trial.notes["research steps in the tables"] = research_steps
        last_shown = arrived = None
        shown: list[tuple[int, float]] = []
        end = game.step + research_steps + 400
        while game.step < end and arrived is None:
            game.turn(1)
            if (progress := progress_of(structure.tag, ability)) is not None:
                last_shown = game.step
                shown.append((game.step, progress))
            if upgrade.game_id in game.upgrades:
                arrived = game.step
        trial.notes["last step it was shown"] = last_shown
        trial.notes["first step the upgrade was listed"] = arrived
        trial.notes["first and last progress shown"] = [shown[0], shown[-1]] if shown else None
        if arrived is not None:
            trial.notes["steps left against the progress"] = _steps_left_fits(shown, arrived, research_steps)

    trials.append(
        game.trial(
            "a research to its end", partial(finished, ability=weapons, upgrade=UpgradeId.TERRAN_INFANTRY_WEAPONS_1)
        )
    )
    hisec = AbilityId.ENGINEERING_BAY_RESEARCH_HISEC_AUTO_TRACKING
    trials.append(
        game.trial(
            "a shorter research to its end", partial(finished, ability=hisec, upgrade=UpgradeId.HISEC_AUTO_TRACKING)
        )
    )
    return trials


def _steps_left_fits(shown: Sequence[tuple[int, float]], arrived: int, total_steps: float) -> dict[str, object]:
    """How each rounding of `(1 - progress) * total_steps` fits the steps something being made had left until it was
    done at `arrived`, a research when its upgrade was listed, over `shown`, the steps it showed at with its progress:
    how many steps it missed, and the first misses as the step, the steps left, and what the rounding gave."""
    fits: dict[str, object] = {}
    roundings: dict[str, Callable[[float], int]] = {"floor": math.floor, "ceil": math.ceil, "round": round}
    for name, rounding in roundings.items():
        misses = [
            (step, arrived - step, rounding((1 - progress) * total_steps))
            for step, progress in shown
            if rounding((1 - progress) * total_steps) != arrived - step
        ]
        fits[name] = {"misses": len(misses), "first misses": misses[:4]}
    left_less_estimate = [arrived - step - (1 - progress) * total_steps for step, progress in shown]
    fits["steps left less the estimate, least and most"] = [min(left_less_estimate), max(left_less_estimate)]
    return fits


# --- How long production takes, read every step, against what the game reports of how far it has got

# Each structure morph whose order reads progress 0 from start to end, what it becomes, and the half width it is given.
_STRUCTURE_MORPHS_TIMED = (
    (UnitTypeId.COMMAND_CENTER, AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND, UnitTypeId.ORBITAL_COMMAND, 3),
    (UnitTypeId.COMMAND_CENTER, AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS, UnitTypeId.PLANETARY_FORTRESS, 3),
    (UnitTypeId.HATCHERY, AbilityId.HATCHERY_MORPH_LAIR, UnitTypeId.LAIR, 3),
    (UnitTypeId.LAIR, AbilityId.LAIR_MORPH_HIVE, UnitTypeId.HIVE, 3),
    (UnitTypeId.SPIRE, AbilityId.SPIRE_MORPH_GREATER_SPIRE, UnitTypeId.GREATER_SPIRE, 2),
)
# The most steps a trial reads every step for: three marines one after another take 1212, and a hive 1590.
_MOST_STEPS_READ = 2000


@dataclass(slots=True)
class _ProgressReads:
    """What one thing being made showed, read every step: its progress while at work, and the step it was first read
    done at."""

    ordered_at: int
    shown: list[tuple[int, float]] = field(default_factory=list)
    done: int | None = None


@dataclass(slots=True)
class _WatchedMaker:
    """A unit making something, read every step: its type while it makes it, how many it makes at once, what it makes,
    and each step the progress of every order it shows."""

    unit_type: UnitTypeId
    slots: int
    product: UnitTypeId
    tag: int | None = None
    """`None` for an egg until the larva the game chose shows up as one, carrying `egg_order`."""
    egg_order: AbilityId | None = None
    reads: list[tuple[int, list[float]]] = field(default_factory=list)


def _production_times(game: _Game) -> list[Trial]:
    """Read every step what is being made, to find whether what the game reports of how far each has got gives the steps
    it has left, and how long a warp-in takes."""
    for needed, half in (*_MORPH_NEEDS, (UnitTypeId.CYBERNETICS_CORE, 3)):
        game.create(needed, game.spot(game.toward(10), half))
    # The build times as the game's table gives them, before NachOS rounds them up to whole steps.
    table_build_times = {row.unit_id: row.build_time for row in game.client.game_data().units}
    return [
        game.trial("trains and larvae's eggs, read every step", partial(_trains_timed, game, table_build_times)),
        game.trial("structures and add-ons going up, read every step", partial(_builds_timed, game, table_build_times)),
        game.trial("warp-ins, read every step", partial(_warp_ins_timed, game)),
        game.trial("structure morphs, read every step", partial(_morphs_timed, game, table_build_times)),
    ]


def _trains_timed(game: _Game, table_build_times: dict[int, float], trial: Trial) -> None:
    """Make, in one request, a marine with two queued behind, two marines at once beside a reactor, an SCV, a probe
    chrono boosted and one not, a void ray, and a drone and a pair of zerglings from larvae; read each maker's orders
    every step until all are made."""
    (reactored,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(32), 6))
    trial.notes["reactor"] = game.order(RawAbilityId.Build_Reactor_Barracks, [reactored])
    if not game.until(lambda: _add_on_finished(game, reactored.tag), steps=16, limit=1200):
        # Its two marines would be made one after the other, and read as made together.
        trial.notes["class"] = "no reactor"
        return
    # A barracks is offered no marine in the step its add-on first reads finished.
    game.until(lambda: _MARINE.game_id in game.sandbox.offered([reactored.tag])[reactored.tag], limit=64)
    (barracks,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(20), 4))
    (command_center,) = game.create(UnitTypeId.COMMAND_CENTER, game.spot(game.toward(20), 3))
    (boosted,) = game.create(UnitTypeId.NEXUS, game.spot(game.toward(20), 3))
    (plain,) = game.create(UnitTypeId.NEXUS, game.spot(game.toward(20), 3))
    stargate_at = game.spot(game.toward(20), 4)
    (stargate,) = game.create(UnitTypeId.STARGATE, stargate_at)
    # A stargate out of a pylon's field is answered `NotSupported`.
    game.create(UnitTypeId.PYLON, stargate_at + (0.5, 3.5))
    game.set_energy(50, [boosted])
    larvae = game.own(UnitTypeId.LARVA)[:2]
    makers = {
        "a marine, two queued behind": _WatchedMaker(UnitTypeId.BARRACKS, 1, UnitTypeId.MARINE, barracks.tag),
        "two marines beside a reactor": _WatchedMaker(UnitTypeId.BARRACKS, 2, UnitTypeId.MARINE, reactored.tag),
        "an SCV": _WatchedMaker(UnitTypeId.COMMAND_CENTER, 1, UnitTypeId.SCV, command_center.tag),
        "a probe, chrono boosted": _WatchedMaker(UnitTypeId.NEXUS, 1, UnitTypeId.PROBE, boosted.tag),
        "a probe": _WatchedMaker(UnitTypeId.NEXUS, 1, UnitTypeId.PROBE, plain.tag),
        # The one train whose row is no whole number of steps: 963.2.
        "a void ray": _WatchedMaker(UnitTypeId.STARGATE, 1, UnitTypeId.VOID_RAY, stargate.tag),
        "a drone": _WatchedMaker(UnitTypeId.EGG, 1, UnitTypeId.DRONE, egg_order=AbilityId.LARVA_MORPH_DRONE),
        "a pair of zerglings": _WatchedMaker(
            UnitTypeId.EGG, 1, UnitTypeId.ZERGLING, egg_order=AbilityId.LARVA_MORPH_ZERGLING
        ),
    }
    products = {maker.product for maker in makers.values()}
    seen = {product: {unit.tag for unit in game.own(product)} for product in products}
    listed: dict[UnitTypeId, list[int]] = {product: [] for product in products}
    eggs_before = {unit.tag for unit in game.own(UnitTypeId.EGG)}
    ordered_at = game.step
    trial.notes["ordered at"] = ordered_at
    trial.notes["verdicts"] = game.act(
        *(game.command(_MARINE, [barracks]) for _ in range(3)),
        *(game.command(_MARINE, [reactored]) for _ in range(2)),
        game.command(_TRAIN_SCV, [command_center]),
        game.command(AbilityId.NEXUS_TRAIN_PROBE, [boosted]),
        game.command(AbilityId.NEXUS_TRAIN_PROBE, [plain]),
        game.command(AbilityId.NEXUS_CHRONO_BOOST, [boosted], boosted),
        game.command(AbilityId.STARGATE_TRAIN_VOID_RAY, [stargate]),
        game.command(AbilityId.LARVA_MORPH_DRONE, larvae[:1]),
        game.command(AbilityId.LARVA_MORPH_ZERGLING, larvae[1:]),
    )
    while game.step < ordered_at + _MOST_STEPS_READ:
        game.turn(1)
        for product in products:
            for unit in game.own(product):
                if unit.tag not in seen[product]:
                    seen[product].add(unit.tag)
                    listed[product].append(game.step)
        for maker in makers.values():
            if maker.tag is None:
                eggs = (egg for egg in game.own(UnitTypeId.EGG) if egg.tag not in eggs_before and egg.orders)
                egg_order_game_id = None if maker.egg_order is None else maker.egg_order.game_id
                maker.tag = next((egg.tag for egg in eggs if egg.orders[0].ability_id == egg_order_game_id), None)
                if maker.tag is None:
                    continue
            unit = game.unit(maker.tag)
            at_work = unit is not None and unit.unit_type == maker.unit_type.game_id
            maker.reads.append((game.step, [order.progress for order in unit.orders] if unit and at_work else []))
        if all(maker.reads and not maker.reads[-1][1] for maker in makers.values()):
            break
    trial.notes["first listed, by type"] = {product.name: steps for product, steps in listed.items()}
    trial.notes["each, read"] = {
        label: _made_by(maker, table_build_times, ordered_at, listed[maker.product]) for label, maker in makers.items()
    }


def _made_by(
    maker: _WatchedMaker, table_build_times: dict[int, float], ordered_at: int, listed: Sequence[int]
) -> list[dict[str, object]]:
    """What each unit `maker` was first read making showed: its progress while it was made, and the step its order
    left, against the build time in its product's row. One queued behind another is at work once those ahead are done,
    or beside them, up to the number `maker` makes at once."""
    if not maker.reads:
        return []
    first_count = len(maker.reads[0][1])
    made: list[dict[str, object]] = []
    for place in range(first_count):
        progress_reads = _ProgressReads(ordered_at)
        for step, progresses in maker.reads:
            finished = first_count - len(progresses)
            if finished > place:
                progress_reads.done = step
                break
            if place - finished < maker.slots:
                progress_reads.shown.append((step, progresses[place - finished]))
        summary = _progress_reads_summary(progress_reads, table_build_times.get(maker.product.game_id))
        summary["a unit first listed in the step its order left"] = progress_reads.done in listed
        made.append(summary)
    return made


def _builds_timed(game: _Game, table_build_times: dict[int, float], trial: Trial) -> None:
    """Have an SCV build a supply depot, a probe a pylon and a drone a spawning pool, a barracks build a tech lab and a
    factory a reactor, and read each structure's build progress every step until it is done."""
    pool_area_center = game.spot(game.toward(24), 6)
    pool_site = pool_area_center - (3, 0)
    # A spawning pool goes on creep, which a hatchery spreads around itself: a drone beside its site arrives before
    # the creep of a hatchery made 32 steps before it.
    game.create(UnitTypeId.HATCHERY, pool_area_center + (3, 0))
    trial.notes["creep under the pool's site"] = game.until(
        lambda: _creep_covers(game, pool_site, half=1), steps=8, limit=800
    )
    # Asked of the game: a depot and a pylon cannot go on creep, and a site 44 from home took a pylon but not a depot.
    depot_site = _placeable_site(game, AbilityId.SCV_BUILD_SUPPLY_DEPOT, game.toward(32))
    pylon_site = _placeable_site(game, AbilityId.PROBE_BUILD_PYLON, game.toward(32))
    (scv,) = game.create(UnitTypeId.SCV, game.spot(depot_site, 1))
    (probe,) = game.create(UnitTypeId.PROBE, game.spot(pylon_site, 1))
    (drone,) = game.create(UnitTypeId.DRONE, game.spot(pool_site, 1))
    # Further out than `_MORPH_NEEDS`: 16 from home, a factory's reactor was answered `Success` and never started.
    (barracks,) = game.create(UnitTypeId.BARRACKS, game.spot(game.toward(32), 6))
    (factory,) = game.create(UnitTypeId.FACTORY, game.spot(game.toward(32), 6))
    ordered_at = game.step
    trial.notes["ordered at"] = ordered_at
    trial.notes["verdicts"] = game.act(
        game.command(AbilityId.SCV_BUILD_SUPPLY_DEPOT, [scv], depot_site),
        game.command(AbilityId.PROBE_BUILD_PYLON, [probe], pylon_site),
        game.command(AbilityId.DRONE_MORPH_SPAWNING_POOL, [drone], pool_site),
        game.command(RawAbilityId.Build_TechLab_Barracks, [barracks]),
        game.command(RawAbilityId.Build_Reactor_Factory, [factory]),
    )
    hosts = {"a barracks's tech lab": barracks.tag, "a factory's reactor": factory.tag}
    host_order_last_shown: dict[str, int | None] = dict.fromkeys(hosts)

    def read_hosts() -> None:
        for label, tag in hosts.items():
            if (host := game.unit(tag)) is not None and host.orders:
                host_order_last_shown[label] = game.step

    going_up = {
        "a supply depot, by an SCV": (UnitTypeId.SUPPLY_DEPOT, depot_site),
        "a pylon, by a probe": (UnitTypeId.PYLON, pylon_site),
        "a spawning pool, by a drone": (UnitTypeId.SPAWNING_POOL, pool_site),
        "a barracks's tech lab": (UnitTypeId.TECH_LAB_BARRACKS, _at(barracks) + ADD_ON_OFFSET),
        "a factory's reactor": (UnitTypeId.REACTOR_FACTORY, _at(factory) + ADD_ON_OFFSET),
    }
    progress_reads = _read_going_up(game, going_up, ordered_at, each_step=read_hosts)
    trial.notes["each, read"] = {
        label: _progress_reads_summary(each, table_build_times.get(going_up[label][0].game_id))
        for label, each in progress_reads.items()
    }
    trial.notes["host's order last shown"] = host_order_last_shown


def _warp_ins_timed(game: _Game, trial: Trial) -> None:
    """Warp a zealot and a stalker in at a pylon among warp gates and at a pylon far from any, and a zealot beside a
    phasing warp prism, each from a warp gate of its own, and read each one's build progress every step until it is
    done."""
    gate_area_center = game.spot(game.toward(10), 6)
    pylon_at = gate_area_center + (0.5, 0.5)
    lone_pylon_at = game.spot(game.toward(32), 3) + (0.5, 0.5)
    prism_at = game.spot(game.toward(44), 3)
    # Around the pylon, clear of it and of each other, all in its field.
    gate_offsets = ((-3, -3), (3, -3), (-3, 3), (3, 3), (-3, 0))
    made = game.sandbox.spawn(
        [
            (UnitTypeId.PYLON, game.player, pylon_at),
            *((UnitTypeId.WARP_GATE, game.player, gate_area_center + offset) for offset in gate_offsets),
            (UnitTypeId.PYLON, game.player, lone_pylon_at),
            (UnitTypeId.WARP_PRISM, game.player, prism_at),
        ]
    )
    game.made.update(unit.tag for unit in made)
    game.turn(4)
    gates = [unit for unit in made if unit.unit_type == UnitTypeId.WARP_GATE.game_id]
    prism = next(unit for unit in made if unit.unit_type == UnitTypeId.WARP_PRISM.game_id)
    trial.notes["phasing"] = game.order(AbilityId.WARP_PRISM_PHASING_MODE, [prism])

    def phasing() -> bool:
        return (unit := game.unit(prism.tag)) is not None and unit.unit_type == UnitTypeId.WARP_PRISM_PHASING.game_id

    trial.notes["phasing at"] = game.step if game.until(phasing, limit=64) else None
    zealot, stalker = AbilityId.WARP_GATE_WARP_IN_ZEALOT, AbilityId.WARP_GATE_WARP_IN_STALKER
    warp_ins = {
        "a zealot at a pylon among warp gates": (zealot, UnitTypeId.ZEALOT, gate_area_center + (0, 3)),
        "a stalker at a pylon among warp gates": (stalker, UnitTypeId.STALKER, gate_area_center + (0, -3)),
        "a zealot at a pylon far from any warp gate": (zealot, UnitTypeId.ZEALOT, lone_pylon_at + (-2.5, 0)),
        "a stalker at a pylon far from any warp gate": (stalker, UnitTypeId.STALKER, lone_pylon_at + (0, -2.5)),
        "a zealot beside a phasing warp prism": (zealot, UnitTypeId.ZEALOT, prism_at + (2, 0)),
    }
    ordered_at = game.step
    trial.notes["ordered at"] = ordered_at
    verdicts = game.act(
        *(game.command(ability, [gate], at) for gate, (ability, _, at) in zip(gates, warp_ins.values(), strict=False))
    )
    trial.notes["verdicts"] = dict(zip(warp_ins, verdicts, strict=False))
    wanted = {label: (unit_type, at) for label, (_, unit_type, at) in warp_ins.items()}
    progress_reads = _read_going_up(game, wanted, ordered_at)
    trial.notes["each, read"] = {label: _progress_reads_summary(each, None) for label, each in progress_reads.items()}


def _morphs_timed(game: _Game, table_build_times: dict[int, float], trial: Trial) -> None:
    """Start every structure morph in one request and read each structure every step until it has become what it
    morphs into: the order it shows meanwhile, with its progress, and the step its type changes."""
    morphing: dict[str, tuple[raw_pb2.Unit, AbilityId, UnitTypeId]] = {}
    for structure, ability, product, half in _STRUCTURE_MORPHS_TIMED:
        (unit,) = game.create(structure, game.spot(game.toward(24), half))
        morphing[f"{structure.name} given {ability.name}"] = (unit, ability, product)
    ordered_at = game.step
    trial.notes["ordered at"] = ordered_at
    verdicts = game.act(*(game.command(ability, [unit]) for unit, ability, _ in morphing.values()))
    trial.notes["verdicts"] = dict(zip(morphing, verdicts, strict=False))
    progress_reads = {label: _ProgressReads(ordered_at) for label in morphing}
    while game.step < ordered_at + _MOST_STEPS_READ and any(each.done is None for each in progress_reads.values()):
        game.turn(1)
        for label, (unit, _, product) in morphing.items():
            if progress_reads[label].done is not None or (now := game.unit(unit.tag)) is None:
                continue
            if now.unit_type == product.game_id:
                progress_reads[label].done = game.step
            elif now.orders:
                progress_reads[label].shown.append((game.step, now.orders[0].progress))
    trial.notes["each, read"] = {
        label: _progress_reads_summary(progress_reads[label], table_build_times.get(product.game_id), fit=False)
        for label, (_, _, product) in morphing.items()
    }


def _read_going_up(
    game: _Game,
    wanted: dict[str, tuple[UnitTypeId, Point]],
    ordered_at: int,
    *,
    each_step: Callable[[], None] | None = None,
) -> dict[str, _ProgressReads]:
    """Find each unit `wanted` names, of its type within 3 of its point and new since the call, and not the
    placeholder the game lists at a site a worker is on its way to, and read its build progress every step until it
    reads done, for at most `_MOST_STEPS_READ` steps from `ordered_at`. Call `each_step` after every read."""
    before = set(game.units)
    progress_reads = {label: _ProgressReads(ordered_at) for label in wanted}
    tags: dict[str, int] = {}
    while game.step < ordered_at + _MOST_STEPS_READ and any(each.done is None for each in progress_reads.values()):
        game.turn(1)
        for label, (unit_type, near) in wanted.items():
            if label not in tags:
                new = (
                    unit for unit in game.own(unit_type) if unit.tag not in before and unit.display_type != _PLACEHOLDER
                )
                if (found := next((unit for unit in new if _at(unit).distance_to(near) < 3), None)) is None:
                    continue
                tags[label] = found.tag
            if progress_reads[label].done is not None or (unit := game.unit(tags[label])) is None:
                continue
            if unit.build_progress < 1:
                progress_reads[label].shown.append((game.step, unit.build_progress))
            else:
                progress_reads[label].done = game.step
        if each_step is not None:
            each_step()
    return progress_reads


def _creep_covers(game: _Game, center: Point, *, half: int) -> bool:
    """Whether creep covers the square `2 * half + 1` tiles across centered on `center`."""
    tiles = range(-half, half + 1)
    return game.creep is not None and all(game.creep[center + (x, y)] for x in tiles for y in tiles)


def _progress_reads_summary(
    progress_reads: _ProgressReads, table_build_steps: float | None, *, fit: bool = True
) -> dict[str, object]:
    """What `progress_reads` shows: when it was first and last read at work and first read done, the total each read
    implies, and with `fit`, how the steps left fit its progress, against `table_build_steps`, the build time in the
    game's table, and that rounded up, or where there is none, against the whole steps the reads imply."""
    summary: dict[str, object] = {
        "ordered at": progress_reads.ordered_at,
        "first read at work": progress_reads.shown[0] if progress_reads.shown else None,
        "last read at work": progress_reads.shown[-1] if progress_reads.shown else None,
        "first read done": progress_reads.done,
        "row": table_build_steps,
    }
    if progress_reads.done is None or not progress_reads.shown:
        return summary
    summary["steps from the order"] = progress_reads.done - progress_reads.ordered_at
    summary["steps from the first read at work"] = progress_reads.done - progress_reads.shown[0][0]
    summary["most progress shown"] = max(progress for _, progress in progress_reads.shown)
    implied = [(progress_reads.done - step) / (1 - progress) for step, progress in progress_reads.shown if progress < 1]
    if implied:
        summary["total each read implies, least and most"] = [round(min(implied), 3), round(max(implied), 3)]
    if not fit:
        return summary
    if table_build_steps:
        summary["against the row"] = _steps_left_fits(progress_reads.shown, progress_reads.done, table_build_steps)
        if not float(table_build_steps).is_integer():
            summary["against the row rounded up"] = _steps_left_fits(
                progress_reads.shown, progress_reads.done, math.ceil(table_build_steps)
            )
    elif implied:
        # A warp-in's time is in no row: fit the whole steps nearest what the reads imply.
        summary["against the whole steps implied"] = _steps_left_fits(
            progress_reads.shown, progress_reads.done, round(median(implied))
        )
    return summary


_SWEEPS: dict[str, _Sweep] = {
    "keeps-terran": _Sweep(Race.TERRAN, lambda g: _keeps(g, Race.TERRAN), _KEEPS_CHEATS),
    "keeps-protoss": _Sweep(Race.PROTOSS, lambda g: _keeps(g, Race.PROTOSS), _KEEPS_CHEATS),
    "keeps-zerg": _Sweep(Race.ZERG, lambda g: _keeps(g, Race.ZERG), _KEEPS_CHEATS),
    # Not `tech_tree` where it matters, which has a barracks without an add-on train two marines at once.
    "production-terran": _Sweep(Race.TERRAN, _terran_production),
    "production-protoss": _Sweep(Race.PROTOSS, _protoss_production, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "production-zerg": _Sweep(Race.ZERG, _zerg_production),
    "requests": _Sweep(Race.TERRAN, _requests, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "repeats": _Sweep(Race.TERRAN, _repeats, (Cheat.FOOD,)),
    "errors": _Sweep(Race.TERRAN, _errors, ()),
    "spell-errors": _Sweep(Race.PROTOSS, _spell_errors, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "realtime": _Sweep(Race.TERRAN, _realtime, realtime=True),
    "queues": _Sweep(Race.TERRAN, _queues),
    # Not `free`, so that a cancel's refund counts.
    "refunds": _Sweep(Race.TERRAN, _refunds, (Cheat.FOOD,)),
    "structure-abilities-terran": _Sweep(Race.TERRAN, lambda g: _structure_abilities(g, Race.TERRAN), _KEEPS_CHEATS),
    "structure-abilities-protoss": _Sweep(Race.PROTOSS, lambda g: _structure_abilities(g, Race.PROTOSS), _KEEPS_CHEATS),
    "structure-abilities-zerg": _Sweep(Race.ZERG, lambda g: _structure_abilities(g, Race.ZERG), _KEEPS_CHEATS),
    "toggles-terran": _Sweep(Race.TERRAN, lambda g: _toggles_off(g, Race.TERRAN), _KEEPS_CHEATS),
    "toggles-protoss": _Sweep(Race.PROTOSS, lambda g: _toggles_off(g, Race.PROTOSS), _KEEPS_CHEATS),
    "toggles-zerg": _Sweep(Race.ZERG, lambda g: _toggles_off(g, Race.ZERG), _KEEPS_CHEATS),
    # A real supply cap, and minerals enough that nothing is refused for want of them.
    "supply": _Sweep(Race.TERRAN, _supply, (Cheat.MINERALS,)),
    # Not `tech_tree`, which has a structure without a reactor make two at once.
    "slots-terran": _Sweep(Race.TERRAN, _terran_slots),
    "slots-protoss": _Sweep(Race.PROTOSS, _protoss_slots),
    "slots-zerg": _Sweep(Race.ZERG, _zerg_slots),
    # Not `free`, so that what a cancel gives back counts.
    "cancels-offered": _Sweep(Race.TERRAN, _cancels_offered, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    "producer-dies": _Sweep(Race.TERRAN, _producer_dies),
    # Not `free`, so that what one command naming several structures charges counts.
    "one-command-many-makers": _Sweep(Race.TERRAN, _one_command_many_makers, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    # Not `free`, so that what each command charges counts.
    "one-command-each": _Sweep(Race.TERRAN, _one_command_each, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    # Not `fast_build`, so that a research takes its own time.
    "research-ends": _Sweep(Race.TERRAN, _research_ends, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    # Zerg for its larvae and creep. Not `fast_build`, so that each takes its own time, and not `tech_tree`, under which
    # a barracks without an add-on trains two at once; what each needs is made instead.
    "production-times": _Sweep(Race.ZERG, _production_times),
    # Not `free`, so that what a flying structure's add-on charges counts.
    "add-on-while-flying": _Sweep(Race.TERRAN, _add_on_while_flying, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    # Not `free`, so that what a dropped command charges counts, and not `control_enemy`, under which the game
    # reports an error for what it otherwise drops in silence.
    "add-on-site-held": _Sweep(Race.TERRAN, _add_on_site_held, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    "add-on-site-held-control-enemy": _Sweep(
        Race.TERRAN, _add_on_site_held, (Cheat.FOOD, Cheat.ALL_RESOURCES, Cheat.CONTROL_ENEMY)
    ),
    # Not `free`, so that what each order charges, and when, counts.
    "queue-cases": _Sweep(Race.TERRAN, _queue_cases, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    "close-enough": _Sweep(Race.TERRAN, _close_enough, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    "held-orders": _Sweep(Race.TERRAN, _held_orders, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "liberator-orders": _Sweep(Race.TERRAN, _liberator_orders, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "structure-orders": _Sweep(Race.TERRAN, _structure_orders, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "producer-orders": _Sweep(Race.TERRAN, _producer_orders, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    # Not `tech_tree`, under which a gateway turns itself into a warp gate at once.
    "gateway-orders": _Sweep(Race.TERRAN, _gateway_orders),
    "fortress-unload": _Sweep(Race.TERRAN, _fortress_unload, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "burrowed-movers": _Sweep(Race.TERRAN, _burrowed_movers),
    "burrowed-movers-tech-tree": _Sweep(Race.TERRAN, _burrowed_movers, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "group-verdicts": _Sweep(Race.TERRAN, _group_verdicts),
    "target-dependent": _Sweep(Race.TERRAN, _target_dependent, (*_BASE_CHEATS, Cheat.COOLDOWN, Cheat.TECH_TREE)),
    "cancels-whole": _Sweep(Race.TERRAN, _cancels_whole, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "nuke-cancels": _Sweep(Race.TERRAN, _nuke_cancels, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "attack-or-scan": _Sweep(Race.TERRAN, _attack_or_scan, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "scan-only": _Sweep(Race.TERRAN, _scan_only, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    "unburrow-autocast": _Sweep(Race.TERRAN, _unburrow_autocast, (*_BASE_CHEATS, Cheat.TECH_TREE)),
    # Not `tech_tree`, under which a barracks without an add-on trains two at once; what each morph needs is made
    # instead.
    "progress": _Sweep(Race.ZERG, _progress),
    "gas-buildings": _Sweep(Race.TERRAN, _gas_buildings),
    "warp-gate-cooldown": _Sweep(Race.PROTOSS, _warp_gate_cooldown, (Cheat.FOOD, Cheat.ALL_RESOURCES)),
    "larvae": _Sweep(Race.ZERG, _larvae),
    "group-abilities-terran": _Sweep(Race.TERRAN, lambda g: _group_abilities(g, Race.TERRAN), _GROUP_ABILITY_CHEATS),
    "group-abilities-protoss": _Sweep(Race.PROTOSS, lambda g: _group_abilities(g, Race.PROTOSS), _GROUP_ABILITY_CHEATS),
    "group-abilities-zerg": _Sweep(Race.ZERG, lambda g: _group_abilities(g, Race.ZERG), _GROUP_ABILITY_CHEATS),
    "cancel-a-middle-item": _Sweep(Race.TERRAN, lambda g: _middle_item(g, panels=True), interface=_UI_INTERFACE),
    # The same without the feature layer, to find whether the selection alone is what the game wanted.
    "cancel-a-middle-item-selected": _Sweep(
        Race.TERRAN, lambda g: _middle_item(g, panels=False), interface=_SELECTING_INTERFACE
    ),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sweeps", nargs="*", help=f"any of {', '.join(_SWEEPS)}; all of them when none")
    parser.add_argument("--out", type=Path, default=Path("orders.json"), help="where to write the findings")
    args = parser.parse_args()
    if unknown := set(args.sweeps) - set(_SWEEPS):
        parser.error(f"no such sweep: {', '.join(sorted(unknown))}")
    installation = Installation.find()
    findings: dict[str, list[dict[str, object]]] = {}
    for name in args.sweeps or _SWEEPS:
        sweep = _SWEEPS[name]
        with playing(sweep.race, installation, realtime=sweep.realtime, interface=sweep.interface) as sandbox:
            if sweep.cheats:
                sandbox.cheat(*sweep.cheats)
            if not sweep.realtime:
                sandbox.client.step(8)
            findings[name] = [asdict(trial) for trial in sweep.trials(_Game(sandbox, realtime=sweep.realtime))]
        # Written after each sweep, so a later failure loses nothing already found.
        args.out.write_text(json.dumps(findings, indent=2) + "\n", encoding="utf-8")
    logger.info("Wrote {}", args.out)


if __name__ == "__main__":
    main()
