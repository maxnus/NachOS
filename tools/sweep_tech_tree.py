"""Find what each unit type is offered, what each ability requires, and which abilities use up the unit ordered.

Needs StarCraft II installed. Plays one game as each race, or only those named, under the `free`, `fast_build`, `food`
and `god` cheats, never `tech_tree`, which waives every requirement (`docs/maintaining/curating-ids.md`)::

    uv run python tools/sweep_tech_tree.py
    uv run python tools/sweep_tech_tree.py zerg --out tech-zerg.json

What a unit is offered is `RequestQueryAvailableAbilities`'s answer for it, and requirements are read from how that
answer changes. Measured in game while writing this:

- The answer leaves out what the unit lacks the tech for, and an add-on counts only for the structure it is attached
  to. It ignores energy and cooldowns, and offers an unpowered structure nothing that needs power.
- A cancel is offered only to a structure making something or being built, a cocoon while it changes, a unit while it
  channels and a ghost academy while it arms a nuke; a halt only to a worker building a structure and to the structure.
  A ghost is offered its calldown only while a nuke is armed.
- A structure's requirement leaves the answer within 4 steps of the structure leaving the observation. A lifted barracks
  still counts as a barracks.
- The other half of a toggle is offered once the unit has switched, up to 22 steps after the order.
- Once Burrow is researched, every zerg unit that burrows is offered every zerg unit's burrow, and burrows as itself
  whichever it is ordered.
- A gateway turns into a warp gate on its own once Warp Gate is researched, so what a gateway trains is tried before any
  research. Larva die with their hatchery.

Each game puts up every structure of the race and one of every other unit type, and reads what each is offered. It
finds what each offered ability requires by killing every structure of one type at a time and seeing what disappears,
then researches one upgrade at a time, reads what each newly offers, and finds its requirements the same way. It orders
every ability that makes a unit type on a new unit of each type offered it, before the research and after, to see what
it does to that unit and what the unit is offered on the way, as a cocoon is. It switches every toggle, loads every
transport, sets every structure making something and a worker building each structure it can, arms every nuke, and
orders every ability aimed at a unit or a point on a new unit of each type, reading what each is offered meanwhile.

The findings are written as JSON, in the raw catalog's spelling, for `tools/generate_tech_tree.py`.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from _sandbox import NEUTRAL, NEUTRAL_REPORTED, SUCCESS, Cheat, OpenGround, Sandbox, playing, unit_aliases
from generate_unit_types import tech_aliases
from loguru import logger
from s2clientprotocol import data_pb2, debug_pb2, error_pb2, raw_pb2, sc2api_pb2

from sc2nachos.gamedata import Attribute, GameData, TargetType
from sc2nachos.gamedata._techtree import UNNAMED_CREATION_ABILITIES
from sc2nachos.gamemap import GameMap
from sc2nachos.geometry import Point
from sc2nachos.ids import AbilityId, UnitTypeId
from sc2nachos.ids.raw import RawAbilityId, RawUnitTypeId, RawUpgradeId
from sc2nachos.match import Race
from sc2nachos.protocol import GameEndedError
from sc2nachos.run import Installation

OUT = Path(__file__).parents[1] / "data" / "tech_tree.json"

# Steps for a killed structure to leave what is offered once it has left the observation, and for a toggle to switch.
_SETTLE_STEPS = 6
_SWITCH_STEPS = 22
# Steps for a dead zerg structure's broodlings to come out, and tries at creating a killed structure where it stood.
_BROODLING_STEPS = 22
_RECREATE_ATTEMPTS = 4
# Steps an order that makes something is watched, and research waited for, under `fast_build`.
_MAKE_STEPS = 600
# Reads of a structure going up, 4 steps apart, before it counts as offered no cancel.
_GOING_UP_READS = 3
# Steps a worker harvesting gas stays inside the structure, with margin.
_RETURN_STEPS = 120
_RESEARCH_STEPS = 3000

_ADD_ONS = {
    UnitTypeId.BARRACKS: (UnitTypeId.TECH_LAB_BARRACKS, UnitTypeId.REACTOR_BARRACKS),
    UnitTypeId.FACTORY: (UnitTypeId.TECH_LAB_FACTORY, UnitTypeId.REACTOR_FACTORY),
    UnitTypeId.STARPORT: (UnitTypeId.TECH_LAB_STARPORT, UnitTypeId.REACTOR_STARPORT),
}
_BUILD_ADD_ON = {"TechLab": AbilityId.BUILD_TECH_LAB, "Reactor": AbilityId.BUILD_REACTOR}
# Not ordered while switching toggles: anything that makes, researches, sends the unit somewhere, stops it or empties
# a transport, whose unload is read while it still carries something. Salvaging a bunker and exploding a baneling are
# toggles of a kind too, and harmless here.
_NOT_SWITCHES = ("Train", "Research", "Build", "Morph", "UpgradeTo", "Move", "Patrol", "Hold", "Stop", "stop_", "Rally")
_NOT_SWITCHES += (
    "Smart",
    "attack",
    "Attack",
    "Harvest",
    "Lift",
    "Land",
    "Burrow",
    "Siege",
    "Unsiege",
    "Cancel",
    "Unload",
)
_WORKERS = {Race.TERRAN: UnitTypeId.SCV, Race.PROTOSS: UnitTypeId.PROBE, Race.ZERG: UnitTypeId.DRONE}
# The kinds of work a structure is set to while its cancel is read; arming a nuke is a `Build`.
_MAKING = ("Train", "Research", "UpgradeTo", "Build")
# Of those, the work a structure's single queue cancel takes back, which `CANCEL_LAST` stands for: each kind
# is tried once per structure and paired with no cancel. Every morph and add-on is tried and paired with the cancel it
# was offered (tool `sweep_orders`).
_QUEUE_WORK = ("Train", "Research")
# How far a structure's add-on stands from it, with margin.
_ADD_ON_REACH = 4
# Steps a structure set working is read for: less than anything takes to make with `fast_build` off.
_BUSY_STEPS = 24
# What the game remaps every cancel onto, in the raw catalog's spelling.
_CANCELS = ("Cancel", "Cancel_Last")
# Half the side of the square claimed for a structure: 7 tiles across hold a townhall, or a barracks with its add-on,
# put up a tile left of the center. A pad, two more, holds a structure and its pylon or its targets.
_STRUCTURE_ROOM = 3
# How far around a trial's unit the computer's units are cleared: beyond any unit's sight.
_ENEMIES_CLEARED_WITHIN = 16
# Not ordered at a target to read what the unit is offered meanwhile: anything that sends it somewhere, gathers, loads
# or builds, none of which is a channel.
_NOT_CASTS = ("Move", "Patrol", "Attack", "attack", "Smart", "Rally", "Harvest", "Load", "Unload", "Land", "Build")
# What a cast is aimed at: enemies of every kind a spell can ask for, standing close enough that no caster has to walk.
_CAST_TARGETS = (UnitTypeId.MARAUDER, UnitTypeId.SIEGE_TANK, UnitTypeId.VIKING)
# Steps after the order before the caster is read: long enough for any channel to have begun.
_CAST_STEPS = 6
# Only one may exist at a time, and none is offered while one does, so it is put up after its maker has been read.
_ONE_AT_A_TIME = frozenset({UnitTypeId.MOTHERSHIP})

type Pair = tuple[str, str]
"""A unit type and an ability it is offered, both in the raw catalog's spelling."""


@dataclass(slots=True)
class Findings:
    """Everything read so far, in the raw catalog's spelling."""

    base_build: int = 0
    offered: defaultdict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    # The pairs whose requirements were read, and what was found for each.
    read: set[Pair] = field(default_factory=set)
    structures: defaultdict[Pair, set[str]] = field(default_factory=lambda: defaultdict(set))
    upgrades: defaultdict[Pair, set[str]] = field(default_factory=lambda: defaultdict(set))
    attached: set[Pair] = field(default_factory=set)
    # What ordering an ability that makes a unit type did to each unit type offered it.
    made: dict[tuple[str, str, str], str] = field(default_factory=dict)
    powered: set[str] = field(default_factory=set)
    races: set[str] = field(default_factory=set)
    # The cancel a structure was offered for each morph and add-on it was set making, and for arming a nuke.
    cancels: dict[str, str] = field(default_factory=dict)
    # What the game's own tables say: the general ability each one stands for, and what makes and researches what.
    remaps: dict[str, str] = field(default_factory=dict)
    creation_abilities: dict[str, str] = field(default_factory=dict)
    research_abilities: dict[str, str] = field(default_factory=dict)

    def as_json(self) -> dict[str, object]:
        """Findings a person can read: every list sorted, every requirement read under its unit type and ability."""
        return {
            "base_build": self.base_build,
            "races": sorted(self.races),
            "offered": {unit_type: sorted(abilities) for unit_type, abilities in sorted(self.offered.items())},
            "requirements": [
                {
                    "performer": performer,
                    "ability": ability,
                    "structures": sorted(self.structures.get((performer, ability), ())),
                    "attached": (performer, ability) in self.attached,
                    "upgrades": sorted(self.upgrades.get((performer, ability), ())),
                }
                for performer, ability in sorted(self.read)
            ],
            "made": [
                {"performer": performer, "ability": ability, "product": product, "result": result}
                for (performer, ability, product), result in sorted(self.made.items())
            ],
            "powered": sorted(self.powered),
            "cancels": dict(sorted(self.cancels.items())),
            "remaps": dict(sorted(self.remaps.items())),
            "creation_abilities": dict(sorted(self.creation_abilities.items())),
            "research_abilities": dict(sorted(self.research_abilities.items())),
        }


class TechSweep:
    """One game played as `race`, and what its unit types are offered and need."""

    def __init__(
        self,
        game: Sandbox,
        race: Race,
        findings: Findings,
        *,
        cheats: Sequence[Cheat] = (Cheat.FREE, Cheat.FAST_BUILD, Cheat.FOOD, Cheat.GOD),
    ) -> None:
        self._game = game
        self._client = game.client
        self._player = game.player
        self._race = race
        self.findings = findings
        findings.base_build = self._client.ping().base_build
        self._map = GameMap._from_game(self._client.game_info(), self._client.observation())
        raw_data = self._client.game_data()
        self._data = GameData(raw_data)
        self._form_of = unit_aliases(raw_data)
        self._counted_as = tech_aliases(raw_data)
        self._targets = {ability.ability_id: ability.target for ability in raw_data.abilities}
        findings.remaps |= {
            _ability_name(entry.ability_id): _ability_name(entry.remaps_to_ability_id)
            for entry in raw_data.abilities
            if entry.remaps_to_ability_id
        }
        findings.creation_abilities |= {
            _unit_name(entry.unit_id): _ability_name(entry.ability_id) for entry in raw_data.units if entry.ability_id
        }
        findings.research_abilities |= {
            _upgrade_name(entry.upgrade_id): _ability_name(entry.ability_id)
            for entry in raw_data.upgrades
            if entry.ability_id
        }
        self._abilities_making = creation_abilities_offered(raw_data)
        # `free` rather than `all_resources`, which runs dry after a few hundred add-on rebuilds. `god`, since the
        # computer attacks eventually, which the sweep would read as a requirement lost.
        game.cheat(*cheats)
        self._client.step(2)
        units = game.units()
        self._home = next(Point((u.pos.x, u.pos.y)) for u in units if u.owner == self._player and u.radius > 2)
        self._ground = OpenGround(self._map, units)
        self._sandbox = self._home + (self._map.playable_area.center - self._home) * 0.3
        self._seen: set[Pair] = set()
        self._pad = self._sandbox
        self._structure_types = {row.id for row in self._data.units.values() if Attribute.STRUCTURE in row.attributes}
        self._on_the_way: set[Pair] = set()
        # The pylons put up to power a unit, by its tag, for `_clear`.
        self._powering: dict[int, list[int]] = {}
        self._creation_abilities = {
            int(ability) for abilities in self._abilities_making.values() for ability in abilities
        }
        self._creation_abilities |= {ability.game_id for ability in UNNAMED_CREATION_ABILITIES}

    # --- Reading the game

    def _mine(self) -> list[raw_pb2.Unit]:
        return [unit for unit in self._game.units() if unit.owner == self._player]

    def _read(self, tags: Iterable[int] | None = None) -> dict[int, tuple[int, set[int]]]:
        """This player's units, or those of `tags`, by tag: each unit's type and what it is offered, which is also
        recorded in the findings."""
        wanted = None if tags is None else set(tags)
        units = {unit.tag: unit.unit_type for unit in self._mine() if wanted is None or unit.tag in wanted}
        offered = self._game.offered(units)
        for tag, abilities in offered.items():
            type_name = _unit_name(units[tag])
            self.findings.offered[type_name].update(_ability_name(ability) for ability in abilities)
        return {tag: (units[tag], set(abilities)) for tag, abilities in offered.items()}

    def _pairs(self, read: dict[int, tuple[int, set[int]]]) -> set[Pair]:
        return {(_unit_name(unit_type), _ability_name(a)) for unit_type, abilities in read.values() for a in abilities}

    def _race_types(self) -> list[UnitTypeId]:
        """Every curated unit type of the race except the add-ons, which only a structure can build."""
        add_ons = {add_on for pair in _ADD_ONS.values() for add_on in pair} | {UnitTypeId.TECH_LAB, UnitTypeId.REACTOR}
        rows = sorted(self._data.units.values(), key=lambda row: row.id.name)
        return [row.id for row in rows if row.race is self._race and row.id not in add_ons]

    # --- Putting everything up

    def set_up(self) -> None:
        """Put up every structure of the race, with add-ons and power, and one of every other unit type."""
        # The starting workers are killed: one carrying minerals is offered what one without is not.
        worker = _WORKERS[self._race]
        self._game.kill(unit.tag for unit in self._mine() if unit.unit_type == worker.game_id)
        requests: list[tuple[UnitTypeId, int, Point]] = []
        units = [
            unit_type
            for unit_type in self._race_types()
            if unit_type not in self._structure_types and unit_type not in _ONE_AT_A_TIME
        ]
        for unit_type in self._race_types():
            if unit_type not in self._structure_types:
                continue
            # Add-on builders three times: bare, with a tech lab and with a reactor, since an add-on counts only where
            # attached.
            for _ in range(3 if unit_type in _ADD_ONS else 1):
                spot = self._ground.claim(self._sandbox, _STRUCTURE_ROOM)
                requests.append((unit_type, self._player, spot - (1, 0)))
                if self._race is Race.PROTOSS:
                    requests.append((UnitTypeId.PYLON, self._player, spot + (2.5, 2.5)))
        # The units stand 2 apart in a square of as many columns as rows, a tile in from the edge of the ground claimed.
        columns = math.ceil(math.sqrt(len(units)))
        area = self._ground.claim(self._sandbox, columns)
        first = area - (columns - 1, columns - 1)
        requests += [
            (unit_type, self._player, first + (2 * (index % columns), 2 * (index // columns)))
            for index, unit_type in enumerate(units)
        ]
        made = self._game.spawn(requests)
        self._build_add_ons(made)
        self._client.step(22 * 4)
        if self._race is Race.PROTOSS:
            self._power_everything()
        self._charge()
        self._client.step(22)
        self.findings.powered |= {_unit_name(unit.unit_type) for unit in self._mine() if unit.is_powered}
        logger.info("Put up {} units as {}", len(made), self._race)

    def _power_everything(self) -> None:
        """Put a pylon beside every structure still unpowered; the game does not make every pylon asked for.

        A nexus, an assimilator and a pylon never read as powered, so each gets a pylon it does not need.
        """
        for _ in range(2):
            unpowered = [
                unit
                for unit in self._mine()
                if UnitTypeId.get(unit.unit_type) in self._structure_types
                and unit.unit_type != UnitTypeId.PYLON.game_id
                and not unit.is_powered
            ]
            spots = [self._ground.claim(Point((unit.pos.x, unit.pos.y)), 1) for unit in unpowered]
            self._game.spawn([(UnitTypeId.PYLON, self._player, spot) for spot in spots])
            self._client.step(22 * 2)
        still = sorted(
            {
                _unit_name(unit.unit_type)
                for unit in self._mine()
                if UnitTypeId.get(unit.unit_type) in self._structure_types and not unit.is_powered
            }
        )
        logger.info("Unpowered after putting up pylons: {}", still)

    def _build_add_ons(self, made: Iterable[raw_pb2.Unit]) -> None:
        """Order a tech lab on the second of each add-on builder and a reactor on the third."""
        builds = (None, AbilityId.BUILD_TECH_LAB, AbilityId.BUILD_REACTOR)
        counts: defaultdict[int, int] = defaultdict(int)
        for unit in sorted(made, key=lambda unit: unit.tag):
            if UnitTypeId.get(unit.unit_type) not in _ADD_ONS:
                continue
            build = builds[counts[unit.unit_type] % 3]
            counts[unit.unit_type] += 1
            if build is not None:
                self._game.order(build.game_id, unit.tag, Point((unit.pos.x, unit.pos.y)))

    def _charge(self) -> None:
        """Fill every energy bar, so nothing is withheld for want of energy."""
        self._game.set_value(debug_pb2.DebugSetUnitValue.Energy, 200, (unit.tag for unit in self._mine()))

    # --- Requirements

    def read_first_requirements(self) -> None:
        """Find the requirements of everything offered before any research."""
        pairs = self._pairs(self._read())
        self._seen |= pairs
        self.read_requirements(pairs)

    def read_last_requirements(self) -> None:
        """Find the structure requirements of everything offered only once switched, loaded or made. What an upgrade
        unlocks was read as it was researched."""
        self.read_requirements(self._pairs(self._read()))

    def read_requirements(self, pairs: set[Pair]) -> None:
        """Find which structures each of `pairs` needs, by killing each structure type in turn."""
        pairs = pairs - self.findings.read
        if not pairs:
            return
        logger.info("Reading what {} newly offered abilities need", len(pairs))
        standing = {UnitTypeId(unit.unit_type) for unit in self._mine() if UnitTypeId.get(unit.unit_type)}
        for structure in sorted(standing & self._structure_types, key=lambda unit_type: unit_type.name):
            aliases = {
                counting for counting, counted_as in self._counted_as.items() if structure in counted_as
            } & standing
            gone = self._lost({structure, *aliases}, pairs)
            if aliases:
                gone -= self._lost(aliases, pairs)
            for pair in gone:
                # A structure that needs power is offered nothing once the pylons are gone. `powered` records that
                # already; it is no requirement.
                if structure is UnitTypeId.PYLON and pair[0] in self.findings.powered:
                    continue
                self.findings.structures[pair].add(_unit_name(structure.game_id))
        self._read_attached(pairs)
        self.findings.read |= pairs

    def _lost(self, unit_types: set[UnitTypeId], pairs: set[Pair]) -> set[Pair]:
        """Which of `pairs` a unit stops being offered once every unit of `unit_types` is dead. All are then put
        back."""
        before = self._read()
        units = self._mine()
        victims = [unit for unit in units if UnitTypeId.get(unit.unit_type) in unit_types]
        # An add-on left behind by its structure would stay useless, so it goes and comes back with it.
        hosts = {unit.tag for unit in victims}
        victims += [unit for unit in units if unit.tag in {host.add_on_tag for host in victims} - hosts]
        self._game.kill(unit.tag for unit in victims)
        tags = {unit.tag for unit in victims}
        for _ in range(40):
            self._client.step(2)
            if not tags & {unit.tag for unit in self._game.units()}:
                break
        self._client.step(_SETTLE_STEPS)
        after = self._read()
        self._put_back(victims)
        # Only what returns once the victims are back was theirs.
        again = self._read()
        return pairs & {
            (_unit_name(unit_type), _ability_name(ability))
            for tag, (unit_type, abilities) in before.items()
            if tag in after and tag in again
            for ability in (abilities - after[tag][1]) & again[tag][1]
        }

    def _put_back(self, victims: Sequence[raw_pb2.Unit]) -> None:
        """Recreate `victims`, with their add-ons, larva for a hatchery, and energy."""
        add_ons = {unit.tag: unit for unit in victims if _is_add_on(_unit_name(unit.unit_type))}
        hosts = [unit for unit in victims if unit.tag not in add_ons]
        made = self._recreate(hosts)
        # An add-on whose host stood is built again by it; one whose host died, by the host just made in its place.
        host_at = {(round(unit.pos.x), round(unit.pos.y)): unit.tag for unit in [*made, *self._mine()]}
        for add_on in add_ons.values():
            host = host_at.get((round(add_on.pos.x - 2.5), round(add_on.pos.y + 0.5)))
            kind = next(
                ability for fragment, ability in _BUILD_ADD_ON.items() if fragment in _unit_name(add_on.unit_type)
            )
            if host is not None:
                self._clear_enemies_near(Point((add_on.pos.x, add_on.pos.y)))
                self._game.order(kind.game_id, host, Point((add_on.pos.x - 2.5, add_on.pos.y + 0.5)))
            else:
                logger.warning("No host found to rebuild a {} on", _unit_name(add_on.unit_type))
        if add_ons:
            self._client.step(22 * 3)
            standing = {(unit.unit_type, round(unit.pos.x), round(unit.pos.y)) for unit in self._mine()}
            if lost := [
                _unit_name(add_on.unit_type)
                for add_on in add_ons.values()
                if (add_on.unit_type, round(add_on.pos.x), round(add_on.pos.y)) not in standing
            ]:
                logger.warning("{} not built again, so what needs one is misread from here", lost)
        self._charge()
        self._client.step(2)

    def _recreate(self, hosts: Sequence[raw_pb2.Unit]) -> list[raw_pb2.Unit]:
        """Create `hosts` again where they stood, with larva for a hatchery, and return what the game made.

        Whatever other than a structure stands on a host's ground is killed first; in a zerg game, after waiting for a
        dead structure's broodlings. A host the game puts elsewhere while units stand on its ground is killed and made
        again, up to `_RECREATE_ATTEMPTS` times; one put elsewhere with nothing in its way stays there. A host that
        never settles is named in a warning.
        """
        made: list[raw_pb2.Unit] = []
        pending = list(hosts)
        for _ in range(_RECREATE_ATTEMPTS):
            requests = [(UnitTypeId(unit.unit_type), self._player, Point((unit.pos.x, unit.pos.y))) for unit in pending]
            requests += [
                (UnitTypeId.LARVA, self._player, Point((unit.pos.x, unit.pos.y - 3)))
                for unit in pending
                if UnitTypeId.get(unit.unit_type) in (UnitTypeId.HATCHERY, UnitTypeId.LAIR, UnitTypeId.HIVE)
            ]
            for _, _, spot in requests:
                self._clear_enemies_near(spot)
            if self._race is Race.ZERG:
                self._client.step(_BROODLING_STEPS)
            self._clear_ground(pending)
            new = self._game.spawn(requests)
            units = self._game.units()
            unsettled = [
                host for host in pending if not any(_near(u, host, 1) for u in new if u.unit_type == host.unit_type)
            ]
            blocked = [host for host in unsettled if self._standing([host], units)]
            for host in unsettled:
                if host not in blocked:
                    logger.debug("{} came back elsewhere than {}", _unit_name(host.unit_type), (host.pos.x, host.pos.y))
            # What went elsewhere for a blocked host is the one of its type nearest where it stood.
            astray: set[int] = set()
            for host in blocked:
                elsewhere = [u for u in new if u.unit_type == host.unit_type and u.tag not in astray]
                elsewhere = [u for u in elsewhere if not any(_near(u, other, 1) for other in pending)]
                if elsewhere:
                    astray.add(
                        min(elsewhere, key=lambda u: (u.pos.x - host.pos.x) ** 2 + (u.pos.y - host.pos.y) ** 2).tag
                    )
            self._game.kill(astray)
            made += [unit for unit in new if unit.tag not in astray]
            pending = blocked
            if not pending:
                return made
        for host in pending:
            logger.warning(
                "No {} came back at {}, where stand {}",
                _unit_name(host.unit_type),
                (host.pos.x, host.pos.y),
                sorted(_unit_name(u.unit_type) for u in self._standing([host], self._game.units())),
            )
        return made

    def _read_attached(self, pairs: set[Pair]) -> None:
        """Mark the pairs needing an add-on that a bare structure of the same type is not offered."""
        units = self._mine()
        read = self._read()
        for pair in pairs:
            if not any(_is_add_on(structure) for structure in self.findings.structures.get(pair, ())):
                continue
            bare = [unit.tag for unit in units if _unit_name(unit.unit_type) == pair[0] and not unit.add_on_tag]
            if not bare:
                logger.warning("No bare {} to tell whether {} needs its add-on attached", *pair)
            elif all(pair[1] not in {_ability_name(a) for a in read[tag][1]} for tag in bare if tag in read):
                self.findings.attached.add(pair)

    # --- Research

    def research_everything(self) -> None:
        """Research one upgrade at a time, reading what each newly offers and what that needs."""
        for upgrades in self.research_each():
            new_upgrades = {RawUpgradeId(upgrade).name for upgrade in upgrades}
            new_pairs = self._pairs(self._read()) - self._seen
            # What a unit is offered only briefly, such as a worker's return with cargo, is not the upgrade's doing.
            self._client.step(22)
            new_pairs &= self._pairs(self._read())
            logger.info("{} newly offers {}", sorted(new_upgrades), sorted(new_pairs))
            for pair in new_pairs:
                self.findings.upgrades[pair] |= new_upgrades
            self._seen |= new_pairs
            self.read_requirements(new_pairs)

    def research_each(self) -> Iterator[set[int]]:
        """Research one upgrade at a time, whichever an idle unit is offered first, and yield what each finished.

        Units are taken by type name, and by tag only among units of one type, so every game researches in the same
        order whatever tags it hands out.
        """
        refused: set[tuple[int, int]] = set()
        for _ in range(300):
            read = self._read()
            self._seen |= self._pairs(read)
            busy = {unit.tag for unit in self._mine() if unit.orders}
            choice = next(
                (
                    (tag, ability)
                    for tag, (_, abilities) in sorted(read.items(), key=lambda item: (_unit_name(item[1][0]), item[0]))
                    if tag not in busy
                    for ability in sorted(abilities)
                    if "Research" in _ability_name(ability) and (tag, ability) not in refused
                ),
                None,
            )
            if choice is None:
                break
            tag, ability = choice
            before = self._upgrades()
            if self._game.order(ability, tag) != SUCCESS or not self._await_research(before):
                logger.warning("{} researched nothing", _ability_name(ability))
                refused.add(choice)
                continue
            self._client.step(22)
            yield self._upgrades() - before
        logger.info("Researched {} upgrades as {}", len(self._upgrades()), self._race)

    def _upgrades(self) -> set[int]:
        return set(self._client.observation().observation.raw_data.player.upgrade_ids)

    def _await_research(self, before: set[int]) -> bool:
        for _ in range(_RESEARCH_STEPS // 22):
            self._client.step(22)
            if self._upgrades() - before:
                return True
        return False

    # --- Toggles and cargo

    def sweep_states(self) -> None:
        """Switch every toggle and load every transport, reading what each is offered then."""
        worker = _WORKERS[self._race]
        late = [unit_type for unit_type in _ONE_AT_A_TIME if self._data.units[unit_type].race is self._race]
        self._game.spawn([(unit_type, self._player, self._sandbox) for unit_type in late])
        self._charge()
        self._read()
        done: set[int] = set()
        for unit in sorted(self._mine(), key=lambda unit: unit.tag):
            if unit.unit_type in done or not UnitTypeId.get(unit.unit_type):
                continue
            done.add(unit.unit_type)
            offered = self._game.offered([unit.tag]).get(unit.tag, [])
            for ability in offered:
                name = _ability_name(ability)
                if name.startswith("Load"):
                    passenger = self._game.spawn([(worker, self._player, Point((unit.pos.x, unit.pos.y - 2)))])
                    if passenger:
                        self._game.order(ability, unit.tag, passenger[0].tag)
                        self._client.step(60)
                        self._read()
                elif self._targets.get(ability) == _NOTHING and ability not in self._creation_abilities:
                    if not any(fragment in name for fragment in _NOT_SWITCHES):
                        self._game.order(ability, unit.tag)
                        self._client.step(_SWITCH_STEPS)
                        self._read()
        # Read while the transports still carry something and the toggles are still switched.
        self.read_requirements(self._pairs(self._read()) - self._seen)

    def sweep_busy(self) -> None:
        """Set every structure making something and a worker building each structure it can, and read what each is
        offered meanwhile: a cancel and a halt are offered only then."""
        seen = self._pairs(self._read())
        busy: set[int] = set()
        for unit in sorted(self._mine(), key=lambda unit: unit.tag):
            if unit.unit_type in busy or unit.orders:
                continue
            makes = [ability for ability in self._ways_to_be_busy(unit.tag) if self._targets.get(ability) == _NOTHING]
            if makes and self._game.order(makes[0], unit.tag) == SUCCESS:
                busy.add(unit.unit_type)
        self._client.step(2)
        found = self._pairs(self._read()) - seen
        found |= self._build_something()
        found |= self._carry_something()
        self.read_requirements(found)

    def sweep_cancels(self) -> None:
        """What each structure is offered while busy, in each way it can be busy.

        A structure is offered one cancel, and which depends on what it is making: a command center training is
        offered `Cancel_QueueCancelToSelection`, one morphing to an orbital command `Cancel_MorphOrbital`, one morphing
        to a planetary fortress `Cancel_MorphPlanetaryFortress`, and a barracks building an add-on
        `Cancel_BarracksAddOn` (tool `sweep_orders`). Each way is read on a structure put up for it, since a morph
        leaves the structure another type and an add-on takes the ground beside it. This phase runs before
        `research_everything`, which would leave a research structure nothing to research.

        `fast_build` is off for the phase: under it a marine or an add-on can finish within the step its order lands
        in, before the structure is first read, and a cancel is offered only while the work goes on.
        """
        found: set[Pair] = set()
        self._game.cheat(Cheat.FAST_BUILD)
        try:
            for unit_type in sorted(set(self._race_types()) & self._structure_types, key=lambda one: one.name):
                for raw in self._ways_to_try(unit_type):
                    found |= self._read_while_busy(unit_type, raw)
            for host in sorted(_ADD_ONS, key=lambda one: one.name) if self._race is Race.TERRAN else ():
                found |= self._read_tech_lab_researching(_ADD_ONS[host][0])
        finally:
            # A cheat is a toggle, so the same command turns it back on.
            self._game.cheat(Cheat.FAST_BUILD)
        self.read_requirements(found)

    def _read_tech_lab_researching(self, unit_type: UnitTypeId) -> set[Pair]:
        """What a tech lab of `unit_type` is offered while it researches, and whether `CANCEL_LAST` takes the
        research back, which is what `cancelled_by` names for it.

        Only a structure builds a tech lab, and one created alone is offered no research, so the one on its host since
        the start is used and left idle again.
        """
        standing = next(
            (unit for unit in self._mine() if unit.unit_type == unit_type.game_id and not unit.orders), None
        )
        ways = [] if standing is None else self._worth_trying(self._ways_to_be_busy(standing.tag))
        research = next(iter(ways), None)
        if standing is None or research is None:
            logger.warning("No {} standing idle and offered a research", unit_type.name)
            return set()
        if self._game.order(research, standing.tag) != SUCCESS:
            logger.warning("A {} would not run {}", unit_type.name, _ability_name(research))
            return set()
        found, busy = self._read_until_idle(standing.tag)
        if not busy:
            logger.warning("A {} set to {} was never seen busy", unit_type.name, _ability_name(research))
        answer = self._game.order(AbilityId.CANCEL_LAST.game_id, standing.tag)
        self._client.step(2)
        after = next((unit for unit in self._mine() if unit.tag == standing.tag), None)
        took_back = answer == SUCCESS and after is not None and not after.orders
        logger.log(
            "INFO" if took_back else "WARNING",
            "CANCEL_LAST {} a {}'s {}",
            "took back" if took_back else "did not take back",
            unit_type.name,
            _ability_name(research),
        )
        return found

    def _ways_to_try(self, unit_type: UnitTypeId) -> list[int]:
        """Every way of setting a `unit_type` structure working that is worth a trial, read from one standing idle or
        from one put up for the purpose."""
        # One that already has an add-on is offered none, which would hide that way of being busy.
        standing = next(
            (
                unit
                for unit in self._mine()
                if unit.unit_type == unit_type.game_id and not unit.orders and not unit.add_on_tag
            ),
            None,
        )
        if standing is not None:
            return self._worth_trying(self._ways_to_be_busy(standing.tag))
        fresh = self._put_up(unit_type, self._pad - (1, 0))
        if fresh is None:
            return []
        ways = self._worth_trying(self._ways_to_be_busy(fresh.tag))
        self._clear(self._with_add_on(fresh.tag))
        return ways

    def _read_while_busy(self, unit_type: UnitTypeId, raw: int) -> set[Pair]:
        """What a structure put up for the trial is offered while `raw` has it working, read every step. Everything the
        trial put up is cleared however it ends."""
        before = {unit.tag for unit in self._game.units()}
        try:
            unit = self._performer(unit_type, raw)
            if unit is None:
                return set()
            kind = _kind_of_work(raw)
            if self._game.order(raw, unit.tag, self._aim_for(raw, unit)) != SUCCESS:
                logger.warning("A {} would not run {}", unit_type.name, _ability_name(raw))
                return set()
            found, busy = self._read_until_idle(unit.tag)
            if not busy:
                logger.warning(
                    "A {} set to {} was never seen busy, so what it is offered then is unread",
                    unit_type.name,
                    _ability_name(raw),
                )
            cancels = sorted({ability for _, ability in found if self._is_cancel(ability)})
            if len(cancels) > 1:
                # A structure is offered one cancel for its work, so more than one means the trial read something else
                # too, and which belongs to this work cannot be told.
                logger.warning(
                    "A {} set to {} was offered {} cancels, so which is for it is not recorded: {}",
                    unit_type.name,
                    _ability_name(raw),
                    len(cancels),
                    cancels,
                )
            if len(cancels) == 1 and kind not in _QUEUE_WORK:
                self.findings.cancels[_ability_name(raw)] = cancels[0]
            logger.info("A {} set to {} was offered {}", unit_type.name, _ability_name(raw), cancels or "no cancel")
            return found
        finally:
            self._clear({unit.tag for unit in self._mine() if unit.tag not in before})

    def _is_cancel(self, ability: str) -> bool:
        """Whether `ability` is a cancel: the game remaps every cancel onto one of its two general cancels."""
        return self.findings.remaps.get(ability) in _CANCELS or ability in _CANCELS

    def _read_until_idle(self, tag: int) -> tuple[set[Pair], bool]:
        """What the unit `tag` is offered each step until it is idle again or gone, and whether it was ever seen
        busy."""
        found: set[Pair] = set()
        busy = False
        for _ in range(_BUSY_STEPS):
            self._client.step(1)
            unit = next((one for one in self._mine() if one.tag == tag), None)
            if unit is None:
                break
            found |= self._pairs(self._read([tag]))
            if unit.orders:
                busy = True
            elif busy:
                break
        return found, busy

    def _ways_to_be_busy(self, tag: int) -> list[int]:
        """Every ability the unit `tag` is offered that sets it making something, add-ons included, sorted so a rerun
        sets each structure making the same thing first."""
        return sorted(
            ability
            for ability in self._game.offered([tag])[tag]
            if self._targets.get(ability) in (_NOTHING, _POINT_OR_NOTHING) and _kind_of_work(ability) is not None
        )

    def _worth_trying(self, abilities: Sequence[int]) -> list[int]:
        """The ways of being busy worth a trial each, skipping what no curated id names: one train, one research, and
        every morph and add-on."""
        once: set[str] = set()
        chosen: list[int] = []
        for ability in abilities:
            kind = _kind_of_work(ability)
            if kind is None or AbilityId.get(ability) is None:
                continue
            if kind in _QUEUE_WORK:
                if kind in once:
                    continue
                once.add(kind)
            chosen.append(ability)
        return chosen

    def _aim_for(self, ability: int, unit: raw_pb2.Unit) -> Point | None:
        """Where an ability that sets `unit` working is aimed: at the unit's own position for an add-on, which the game
        puts beside it, and nowhere otherwise."""
        return Point((unit.pos.x, unit.pos.y)) if self._targets.get(ability) == _POINT_OR_NOTHING else None

    def _with_add_on(self, tag: int) -> set[int]:
        """The unit `tag` plus its add-on and any add-on going up beside it, which would otherwise be left on ground
        the next trial wants."""
        unit = next((one for one in self._mine() if one.tag == tag), None)
        if unit is None:
            return {tag}
        beside = {
            one.tag
            for one in self._mine()
            if _is_add_on(_unit_name(one.unit_type))
            and abs(one.pos.x - unit.pos.x) < _ADD_ON_REACH
            and abs(one.pos.y - unit.pos.y) < _ADD_ON_REACH
        }
        return {tag, *beside} | ({unit.add_on_tag} if unit.add_on_tag else set())

    def _carry_something(self) -> set[Pair]:
        """What a worker is offered while it carries minerals home."""
        worker = _WORKERS[self._race]
        made = self._game.spawn([(worker, self._player, self._home + (0, -6))])
        gatherer = next(unit for unit in made if unit.unit_type == worker.game_id)
        fields = [unit for unit in self._game.units() if unit.mineral_contents]
        field = min(fields, key=lambda u: (u.pos.x - gatherer.pos.x) ** 2 + (u.pos.y - gatherer.pos.y) ** 2)
        gather = next(a for a in self._game.offered([gatherer.tag])[gatherer.tag] if "Gather" in _ability_name(a))
        self._game.order(gather, gatherer.tag, field.tag)
        try:
            for _ in range(_MAKE_STEPS // 4):
                # Another worker at the field would make this one wait its turn, and the town hall, set busy a moment
                # ago, may be training one.
                self._game.kill(u.tag for u in self._mine() if u.unit_type == worker.game_id and u.tag != gatherer.tag)
                self._client.step(4)
                if any("Return" in _ability_name(a) for a in self._game.offered([gatherer.tag])[gatherer.tag]):
                    return self._pairs(self._read())
            now = next((u for u in self._game.units() if u.tag == gatherer.tag), None)
            logger.warning(
                "No {} came to carry anything from {} at {}: it is at {} with orders {}",
                worker.name,
                _unit_name(field.unit_type),
                (field.pos.x, field.pos.y),
                now and (now.pos.x, now.pos.y),
                now and [order.ability_id for order in now.orders],
            )
            return set()
        finally:
            self._clear({gatherer.tag})

    def _build_something(self) -> set[Pair]:
        """What a worker and each structure it can put up are offered while the structure goes up, one structure at a
        time, with `fast_build` off: a structure is offered its cancel only until it is finished."""
        worker = _WORKERS[self._race]
        products_by_ability = {
            ability: unit_type for unit_type, abilities in self._abilities_making.items() for ability in abilities
        }
        found: set[Pair] = set()
        self._game.cheat(Cheat.FAST_BUILD)
        try:
            builds = self._builds(worker, products_by_ability)
            for build in builds:
                found |= self._read_going_up(worker, build, products_by_ability[build])
        finally:
            # A cheat is a toggle, so the same command turns it back on.
            self._game.cheat(Cheat.FAST_BUILD)
        return found

    def _builds(self, worker: UnitTypeId, products_by_ability: dict[RawAbilityId, UnitTypeId]) -> list[RawAbilityId]:
        """The abilities a new `worker` is offered that put up a structure on a point, in id order."""
        (builder,) = [
            u for u in self._game.spawn([(worker, self._player, self._home + (0, -6))]) if u.unit_type == worker.game_id
        ]
        builds = sorted(
            RawAbilityId(ability)
            for ability in self._game.offered([builder.tag])[builder.tag]
            if ability in products_by_ability
            and self._data.abilities[AbilityId.read(ability)].target_type is TargetType.POINT
        )
        self._clear({builder.tag})
        return builds

    def _read_going_up(self, worker: UnitTypeId, build: int, structure: UnitTypeId) -> set[Pair]:
        """What a new `worker` and the `structure` it puts up with `build` are offered while the structure goes up.

        The structure goes up at the site nearest home that the game accepts, where a zerg structure finds creep;
        failing that, on ground claimed in the sandbox, beside a pylon where it needs power. One that goes up at
        neither is named in a warning.
        """
        found = self._try_going_up(worker, build, structure, self._site(build))
        if found is not None:
            return found
        pad = self._ground.claim(self._sandbox, _STRUCTURE_ROOM + 2)
        pylons: set[int] = set()
        try:
            if _unit_name(structure.game_id) in self.findings.powered:
                made = self._game.spawn([(UnitTypeId.PYLON, self._player, pad + (0, 4))])
                pylons = {unit.tag for unit in made if unit.unit_type == UnitTypeId.PYLON.game_id}
                self._client.step(_SWITCH_STEPS)
            found = self._try_going_up(worker, build, structure, self._site(build, pad, reach=3))
        finally:
            if pylons:
                self._clear(pylons)
            self._ground.release(pad)
        if found is None:
            logger.warning("No {} went up near home or in the sandbox", structure.name)
        return found or set()

    def _try_going_up(
        self, worker: UnitTypeId, build: int, structure: UnitTypeId, site: Point | bool
    ) -> set[Pair] | None:
        """What a new `worker` beside `site` and the `structure` it puts up there with `build` are offered while the
        structure goes up, or `None` where there is no site or nothing went up, with the reason logged."""
        if not isinstance(site, Point):
            logger.info("No site for a {}", structure.name)
            return None
        spot = site + (0, -4)
        made = self._game.spawn([(worker, self._player, spot)])
        workers = [unit for unit in made if unit.unit_type == worker.game_id]
        if not workers:
            logger.info("No {} was put up beside a {}'s site", worker.name, structure.name)
            return None
        # The spawn can report another new worker too; the one asked for is nearest the spot.
        builder = min(workers, key=lambda unit: (unit.pos.x - spot.x) ** 2 + (unit.pos.y - spot.y) ** 2)
        before = {unit.tag for unit in self._game.units()}
        try:
            answer = self._game.order(build, builder.tag, site)
            if answer != SUCCESS:
                logger.info("{} at {} was refused: {}", _ability_name(build), site, error_pb2.ActionResult.Name(answer))
                return None
            for _ in range(_MAKE_STEPS // 4):
                self._client.step(4)
                # A placeholder, with no tag, stands at the site from the moment the order is given.
                if new := [
                    u for u in self._mine() if u.tag and u.tag not in before and u.unit_type == structure.game_id
                ]:
                    return self._read_until_cancel(new[0].tag, structure)
            logger.info("Nothing was put up by {} at {}", _ability_name(build), site)
            return None
        finally:
            self._clear({u.tag for u in self._mine() if u.tag not in before} | {u.tag for u in workers})

    def _read_until_cancel(self, tag: int, structure: UnitTypeId) -> set[Pair]:
        """What this player's units are offered while the `structure` of `tag` goes up, read up to `_GOING_UP_READS`
        times a few steps apart until the structure is offered a cancel, with a warning where it never is."""
        found: set[Pair] = set()
        offered: list[str] = []
        for attempt in range(_GOING_UP_READS):
            read = self._read()
            found |= self._pairs(read)
            offered = sorted(_ability_name(a) for a in read.get(tag, (0, set()))[1])
            if any(self._is_cancel(ability) for ability in offered):
                logger.info("A {} going up was offered {}", structure.name, offered)
                return found
            if attempt < _GOING_UP_READS - 1:
                self._client.step(4)
        logger.warning("A {} going up was offered no cancel: {}", structure.name, offered or "nothing")
        return found

    # --- Casting

    def sweep_casts(self) -> None:
        """Order every ability aimed at a unit or a point on a new unit of each type offered it, and read what the unit
        is offered meanwhile: a channel's cancel is offered only while it lasts. Every nuke is armed first, since a
        ghost is offered its calldown only while one is."""
        arming = [
            (unit.tag, ability)
            for unit in self._mine()
            if UnitTypeId.get(unit.unit_type) in self._structure_types
            for ability in self._game.offered([unit.tag])[unit.tag]
            if self._targets.get(ability) == _NOTHING
            and _ability_name(ability).startswith("Build_")
            and ability not in self._creation_abilities
        ]
        for tag, ability in arming:
            self._game.order(ability, tag)
        self._client.step(22 * 10)
        found = self._pairs(self._read())
        pad = self._ground.claim(self._sandbox, _STRUCTURE_ROOM + 2)
        # A caster can cast at the targets by itself before it is ordered to, as a cyclone locks on.
        self._game.cheat(Cheat.COOLDOWN)
        try:
            for type_name, names in sorted(self.findings.offered.items()):
                performer = UnitTypeId.get(RawUnitTypeId[type_name]) if type_name in _RAW_UNITS else None
                if performer is None or performer in self._structure_types:
                    continue
                if self._data.units[performer].race is not self._race:
                    continue
                for name in sorted(names):
                    ability = int(RawAbilityId[name]) if name in _RAW_ABILITIES else None
                    if (
                        ability is None
                        or ability in self._creation_abilities
                        or self._targets.get(ability) not in _AIMED
                        or any(fragment in name for fragment in _NOT_CASTS)
                    ):
                        continue
                    found |= self._cast(performer, ability, pad)
        finally:
            self._game.cheat(Cheat.COOLDOWN)
        self.read_requirements(found - self._seen)
        self._seen |= found

    def _cast(self, performer: UnitTypeId, ability: int, pad: Point) -> set[Pair]:
        """What a new `performer` is offered once ordered `ability` at an enemy beside it, or at the ground there, or
        once refused it at all of them."""
        before = {u.tag for u in self._game.units()}
        try:
            enemy = 3 - self._player
            requests = [(performer, self._player, pad)]
            requests += [(target, enemy, pad + (3, -2 + 2 * index)) for index, target in enumerate(_CAST_TARGETS)]
            made = self._game.spawn(requests)
            caster = next((u for u in made if u.unit_type == performer.game_id and u.owner == self._player), None)
            if caster is None:
                return set()
            self._charge()
            self._client.step(2)
            target = self._targets[ability]
            aims: dict[str, Point | int] = {}
            if target != _POINT:
                standing = {u.tag for u in self._game.units()}
                aims |= {_unit_name(u.unit_type): u.tag for u in made if u.owner == enemy and u.tag in standing}
            if target != _UNIT:
                aims["the ground"] = pad + (3, 0)
            refusals: dict[str, str] = {}
            for name, aim in aims.items():
                if (answer := self._game.order(ability, caster.tag, aim)) == SUCCESS:
                    break
                refusals[name] = error_pb2.ActionResult.Name(answer)
            else:
                logger.warning(
                    "A {} could not be ordered {} at anything: {}; it is offered {}",
                    performer.name,
                    _ability_name(ability),
                    refusals or "nothing to aim at",
                    sorted(_ability_name(a) for a in self._game.offered([caster.tag]).get(caster.tag, ())),
                )
                return self._pairs(self._read({caster.tag}))
            self._client.step(_CAST_STEPS)
            return self._pairs(self._read({caster.tag}))
        finally:
            self._clear({u.tag for u in self._game.units() if u.tag not in before})

    # --- What an ability that makes a unit does to the unit ordered

    def sweep_makers(self) -> None:
        """Order every ability that makes a unit type on each unit type offered it, once, and see what it does.

        Runs before the research, for what a gateway trains before it becomes a warp gate, and after, for what research
        unlocks.
        """
        if self._pad == self._sandbox:
            self._pad = self._ground.claim(self._sandbox, _STRUCTURE_ROOM + 2)
        products_and_abilities = sorted(
            {
                *((product, ability) for product, abilities in self._abilities_making.items() for ability in abilities),
                *((product, RawAbilityId(ability.game_id)) for ability, product in UNNAMED_CREATION_ABILITIES.items()),
            },
            key=lambda pair: (pair[0].name, pair[1].name),
        )
        for product, ability in products_and_abilities:
            if self._data.units[product].race is not self._race:
                continue
            name = _ability_name(ability)
            for performer_name in sorted(t for t, offered in self.findings.offered.items() if name in offered):
                performer = UnitTypeId.get(RawUnitTypeId[performer_name]) if performer_name in _RAW_UNITS else None
                trial = (performer_name, name, _unit_name(product.game_id))
                if performer is None or trial in self.findings.made:
                    continue
                if (result := self._make(product, performer, ability)) is not None:
                    self.findings.made[trial] = result
        # What a unit was offered on its way to what it became, such as a cocoon's cancel, which no unit is offered now.
        self._seen |= self._on_the_way
        self.read_requirements(self._on_the_way)

    def _make(self, product: UnitTypeId, performer: UnitTypeId, ability: int) -> str | None:
        """What ordering `ability` on a new `performer` did, as `_watch` classes it, or `None` where no performer could
        be made."""
        before = {unit.tag for unit in self._game.units()}
        try:
            unit = self._performer(performer, ability)
            return None if unit is None else self._watch(product, unit, ability)
        finally:
            self._clear({u.tag for u in self._mine() if u.tag not in before})

    def _clear(self, tags: set[int]) -> None:
        """Kill the units `tags` and the pylons put up to power them, then wait until they are gone and their ground is
        free again."""
        tags = tags | {pylon for tag in tags for pylon in self._powering.pop(tag, ())}
        self._game.kill(tags)
        for _ in range(50):
            self._client.step(4)
            if not tags & {unit.tag for unit in self._game.units()}:
                break
        self._client.step(22 * 2)

    def _performer(self, performer: UnitTypeId, ability: int) -> raw_pb2.Unit | None:
        """A `performer` offered `ability`: a hatchery's larva, or a new unit on the pad kept for these, powered, with
        a tech lab where that is what it lacks."""
        if performer is UnitTypeId.LARVA:
            # The trials use larva up faster than the hatcheries make them, so one is waited for.
            for _ in range(30):
                larva = [u for u in self._mine() if u.unit_type == performer.game_id and not u.orders]
                offered = self._game.offered(u.tag for u in larva)
                if (one := next((u for u in larva if ability in offered.get(u.tag, ())), None)) is not None:
                    # An order to one larva can be carried out by another from the same hatchery, leaving the one
                    # ordered a larva beside the egg, so the others are killed first.
                    self._game.kill(
                        u.tag for u in self._mine() if u.unit_type == performer.game_id and u.tag != one.tag
                    )
                    self._client.step(2)
                    return one
                self._client.step(22)
            logger.warning("No larva is offered {}", _ability_name(ability))
            return None
        # Room for an add-on on the right, as the structures put up at the start have. A worker starts near home, where
        # what it builds goes: the walk from the pad can outlast the watch.
        spot = self._pad - ((1, 0) if performer in _ADD_ONS else (0, 0))
        if performer not in self._structure_types and self._data.abilities[AbilityId.read(ability)].needs_placement:
            spot = self._home + (0, -6)
        unit = self._put_up(performer, spot)
        if unit is None:
            return None
        offered = self._game.offered([unit.tag])[unit.tag]
        if ability not in offered and performer in _ADD_ONS:
            self._build_tech_lab(unit, offered)
            offered = self._game.offered([unit.tag])[unit.tag]
        if ability not in offered:
            logger.warning("A new {} is not offered {}", performer.name, _ability_name(ability))
            return None
        return unit

    def _put_up(self, unit_type: UnitTypeId, spot: Point) -> raw_pb2.Unit | None:
        """A new unit of `unit_type` at `spot`, with a pylon where it needs power, charged and settled. The pylon is
        remembered under the unit's tag for `_clear`."""
        self._clear_enemies_near(spot)
        requests = [(unit_type, self._player, spot)]
        if _unit_name(unit_type.game_id) in self.findings.powered:
            requests.append((UnitTypeId.PYLON, self._player, spot + (0, 4)))
        made = self._game.spawn(requests)
        unit = next((one for one in made if one.unit_type == unit_type.game_id), None)
        if unit is None:
            return None
        powered_by = [one.tag for one in made if one.unit_type == UnitTypeId.PYLON.game_id and one.tag != unit.tag]
        if powered_by:
            self._powering[unit.tag] = powered_by
        self._charge()
        self._client.step(_SWITCH_STEPS)
        return unit

    def _standing(self, victims: Sequence[raw_pb2.Unit], units: Iterable[raw_pb2.Unit]) -> list[raw_pb2.Unit]:
        """The `units` other than structures on the ground `victims` stood on, whoever they belong to."""
        return [
            unit
            for unit in units
            if unit.owner != NEUTRAL_REPORTED
            and UnitTypeId.get(unit.unit_type) not in self._structure_types
            and not unit.is_flying
            and any(_near(unit, victim, victim.radius + 0.5) for victim in victims)
        ]

    def _clear_ground(self, victims: Sequence[raw_pb2.Unit]) -> None:
        """Kill whatever is not a structure on the ground `victims` stood on, whoever it belongs to."""
        if standing := [unit.tag for unit in self._standing(victims, self._game.units())]:
            logger.debug("Killing {} units on the ground of the victims put back", len(standing))
            self._game.kill(standing)
            self._client.step(4)

    def _clear_enemies_near(self, spot: Point) -> None:
        """Kill the computer's units in sight of `spot`: a unit put up there would chase them, and they can stand where
        a structure or an add-on is to go.

        On one start position the pad lies beside the computer's natural: a baneling put up there rolls at its drones,
        is offered no burrow meanwhile, and explodes on reaching one. Under `god` the computer's army walks into the
        base and stands about, and a marine on an add-on's place leaves the host bare once the add-on is killed to read
        a requirement. Both changed what a run read.
        """
        near = [
            unit.tag
            for unit in self._game.units()
            if unit.owner not in (self._player, NEUTRAL_REPORTED)
            and abs(unit.pos.x - spot.x) < _ENEMIES_CLEARED_WITHIN
            and abs(unit.pos.y - spot.y) < _ENEMIES_CLEARED_WITHIN
        ]
        if near:
            logger.debug("Killing {} of the computer's units in sight of {}", len(near), spot)
            self._game.kill(near)
            self._client.step(4)

    def _build_tech_lab(self, unit: raw_pb2.Unit, offered: Iterable[int]) -> None:
        build = next((a for a in offered if _ability_name(a).startswith("Build_TechLab")), None)
        if build is None or self._game.order(build, unit.tag, Point((unit.pos.x, unit.pos.y))) != SUCCESS:
            return
        for _ in range(50):
            self._client.step(4)
            if any(u.tag == unit.tag and u.add_on_tag for u in self._mine()):
                break
        self._client.step(4)

    def _watch(self, product: UnitTypeId, unit: raw_pb2.Unit, ability: int) -> str | None:
        """Order `ability` on `unit` and class what it did: `morph` where the unit became a `product` or was used up
        making one, `build` where it made one beside itself, `other` where it became something else, and `None` where
        the order was refused or nothing came of it.
        """
        before = {u.tag for u in self._game.units()}
        target = self._target(ability, unit, product)
        answer = None if target is False else self._game.order(ability, unit.tag, target)
        on_the_way = False
        if answer != SUCCESS:
            reason = "nothing to aim at" if answer is None else error_pb2.ActionResult.Name(answer)
            logger.warning("{} refused {}: {}", _unit_name(unit.unit_type), _ability_name(ability), reason)
            return None
        now: raw_pb2.Unit | None = unit
        for _ in range(_MAKE_STEPS // 4):
            self._client.step(4)
            units = self._game.units()
            now = next((u for u in units if u.tag == unit.tag), None)
            if now is None or now.unit_type == product.game_id:
                return "morph"
            # A structure whose add-on has no room lifts off to build it elsewhere, which is a `build` all the same.
            if now.unit_type != unit.unit_type and UnitTypeId.get(unit.unit_type) not in self._structure_types:
                now_type = UnitTypeId.get(now.unit_type)
                form_now_is_of = None if now_type is None else self._form_of.get(now_type)
                if form_now_is_of is not None and form_now_is_of.game_id == unit.unit_type:
                    # It turned into a form of itself, as a zergling ordered to burrow as a drone does.
                    return "other"
                # On the way, as a larva is an egg first, and offered meanwhile what it is offered at no other time.
                if not on_the_way:
                    self._on_the_way |= self._pairs(self._read({unit.tag}))
                    on_the_way = True
                continue
            # A placeholder with no tag stands at a structure's site from the moment it is ordered. A product beside the
            # unit counts only while the unit is still its original type, since an egg or a cocoon put up at the start
            # can hatch one at any moment.
            if any(
                u.tag and u.tag not in before and u.unit_type == product.game_id and u.owner == self._player
                for u in units
            ):
                # A drone and the structure it becomes can both be in one observation, and a worker that has put up a
                # gas structure goes inside to harvest from it for a moment; only one that never comes back is used up.
                for _ in range(_RETURN_STEPS // 4):
                    self._client.step(4)
                    if any(u.tag == unit.tag for u in self._game.units()):
                        return "build"
                return "morph"
        if (
            now is not None
            and now.unit_type != unit.unit_type
            and UnitTypeId.get(unit.unit_type) not in self._structure_types
        ):
            return "other"
        logger.warning("Nothing came of {} on a {}", _ability_name(ability), _unit_name(unit.unit_type))
        return None

    def _target(self, ability: int, unit: raw_pb2.Unit, product: UnitTypeId) -> Point | int | None | bool:
        """A target for `ability` to make `product`, other than a new structure's site, or `False` where none will
        do."""
        row = self._data.abilities[AbilityId.read(ability)]
        if row.target_type is TargetType.UNIT:
            return self._geyser(rich=product.name.endswith("_RICH"))
        if row.target_type in (TargetType.NOTHING, TargetType.POINT_OR_NOTHING):
            return None
        if row.needs_placement:
            # An add-on is built from where its structure stands, and a structure wherever the game will have it.
            if UnitTypeId.get(unit.unit_type) in self._structure_types:
                return Point((unit.pos.x, unit.pos.y))
            return self._site(ability)
        return Point((unit.pos.x + 3, unit.pos.y))

    def _geyser(self, *, rich: bool) -> int | bool:
        """The tag of the nearest free geyser to home, `rich` or not: the only unit anything is made on.

        A geyser out of sight reads no vespene, and none of the map's rich geysers is in sight from home, so one is
        created when wanted.
        """
        taken = {(round(u.pos.x), round(u.pos.y)) for u in self._mine()}
        geysers = [
            u
            for u in self._game.units()
            if u.vespene_contents
            and u.owner != self._player
            and (round(u.pos.x), round(u.pos.y)) not in taken
            and (u.unit_type == UnitTypeId.VESPENE_GEYSER_RICH.game_id) == rich
        ]
        if not geysers and rich:
            spot = self._ground.claim(self._home, 3)
            geysers = [u for u in self._game.spawn([(UnitTypeId.VESPENE_GEYSER_RICH, NEUTRAL, spot)])]
        if not geysers:
            return False
        return min(geysers, key=lambda u: (u.pos.x - self._home.x) ** 2 + (u.pos.y - self._home.y) ** 2).tag

    def _site(self, ability: int, near: Point | None = None, reach: int = 20) -> Point | bool:
        """The nearest point to `near`, home by default, within `reach` tiles each way where the game would put up what
        `ability` makes, or `False` where it would not."""
        near = near or self._home
        corner = Point((int(near.x), int(near.y)))
        offsets = sorted(
            (
                (dx + half, dy + half)
                for dx in range(-reach, reach + 1)
                for dy in range(-reach, reach + 1)
                for half in (0.0, 0.5)
            ),
            key=lambda offset: offset[0] ** 2 + offset[1] ** 2,
        )
        for start in range(0, len(offsets), 400):
            points = [corner + offset for offset in offsets[start : start + 400]]
            for point, fits in zip(points, self._game.placeable(ability, points), strict=True):
                if fits:
                    return point
        return False


_NOTHING = data_pb2.AbilityData.Target.Value("None")
_UNIT = data_pb2.AbilityData.Target.Value("Unit")
_POINT = data_pb2.AbilityData.Target.Value("Point")
_POINT_OR_NOTHING = data_pb2.AbilityData.Target.Value("PointOrNone")
_AIMED = frozenset({_UNIT, _POINT, data_pb2.AbilityData.Target.Value("PointOrUnit")})
_RAW_UNITS = {member.name for member in RawUnitTypeId}
_RAW_ABILITIES = {member.name for member in RawAbilityId}


def creation_abilities_offered(tables: sc2api_pb2.ResponseData) -> dict[UnitTypeId, frozenset[RawAbilityId]]:
    """The game's ids a unit may be offered for the ability that makes each curated unit type: the one its table row
    names where a curated id stands for it, with that curated id unless it is a custom one; else its unnamed creation
    ability.

    A barracks is offered `Build_TechLab_Barracks`, which its tech lab's row names, never `Build_TechLab`, the curated
    id standing for it; a liberator is offered `Morph_LiberatorAGMode`, the curated id, never
    `LiberatorMorphtoAG_LiberatorAGMode`, which its sieged form's row names (tool `sweep_tech_tree`).
    """
    unnamed_by_type = {
        unit_type: RawAbilityId(ability.game_id) for ability, unit_type in UNNAMED_CREATION_ABILITIES.items()
    }
    abilities_by_type: dict[UnitTypeId, frozenset[RawAbilityId]] = {}
    for unit_row in tables.units:
        try:
            unit_type = UnitTypeId(unit_row.unit_id)
        except ValueError:
            # An uncurated id, which most are.
            continue
        if (curated_ability := AbilityId.get(unit_row.ability_id)) is not None:
            row_ability = RawAbilityId(unit_row.ability_id)
            game_abilities = (
                {row_ability} if curated_ability.is_custom else {row_ability, RawAbilityId(curated_ability.game_id)}
            )
            abilities_by_type[unit_type] = frozenset(game_abilities)
        elif (unnamed_ability := unnamed_by_type.get(unit_type)) is not None:
            abilities_by_type[unit_type] = frozenset({unnamed_ability})
    return abilities_by_type


def _unit_name(unit_type: int) -> str:
    try:
        return RawUnitTypeId(unit_type).name
    except ValueError:
        return str(unit_type)


def _upgrade_name(upgrade: int) -> str:
    try:
        return RawUpgradeId(upgrade).name
    except ValueError:
        return str(upgrade)


def _ability_name(ability: int) -> str:
    try:
        return RawAbilityId(ability).name
    except ValueError:
        return str(ability)


def _kind_of_work(ability: int) -> str | None:
    """Which of `_MAKING` an ability that sets a structure working is: a train, a research, a morph or an add-on."""
    name = _ability_name(ability)
    return next((verb for verb in _MAKING if verb in name), None)


def _near(unit: raw_pb2.Unit, other: raw_pb2.Unit, reach: float) -> bool:
    return abs(unit.pos.x - other.pos.x) < reach and abs(unit.pos.y - other.pos.y) < reach


def _is_add_on(unit_type: str) -> bool:
    return "TechLab" in unit_type or "Reactor" in unit_type


def sweep(race: Race, installation: Installation, findings: Findings) -> None:
    """Read everything as `race` into `findings`, trying a second game if the computer ends the first."""
    for attempt in (1, 2):
        try:
            with playing(race, installation) as game:
                run = TechSweep(game, race, findings)
                run.set_up()
                run.read_first_requirements()
                run.sweep_makers()
                run.sweep_cancels()
                run.research_everything()
                run.sweep_states()
                run.sweep_busy()
                run.sweep_casts()
                run.sweep_makers()
                run.read_last_requirements()
        except GameEndedError:
            if attempt == 2:
                raise
            logger.warning("The game ended as {}; trying again", race)
        else:
            findings.races.add(race.name.lower())
            return


def main(argv: Sequence[str]) -> None:
    """Sweep the races named, or all three, and write what turned up."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("races", nargs="*", help="terran, protoss or zerg; all three when none are named")
    parser.add_argument("--out", type=Path, default=OUT, help="where to write the findings")
    arguments = parser.parse_args(argv)
    playable = {race.name.lower(): race for race in (Race.TERRAN, Race.PROTOSS, Race.ZERG)}
    if unknown := set(arguments.races) - set(playable):
        raise SystemExit(f"No race is called {', '.join(sorted(unknown))}")
    races = [playable[name] for name in arguments.races] or list(playable.values())
    installation = Installation.find()
    findings = Findings()
    for race in races:
        sweep(race, installation, findings)
    arguments.out.write_text(json.dumps(findings.as_json(), indent=1) + "\n", encoding="utf-8")
    logger.info("Wrote the findings to {}", arguments.out)


if __name__ == "__main__":
    main(sys.argv[1:])
