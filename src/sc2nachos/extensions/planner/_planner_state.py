"""The state of the game as the planner reads it: plain values, which a bot may change."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import final

from sc2nachos.gamedata import Resources
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId, UpgradeId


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
    producer_has_add_on: bool
    """Whether the producer has a finished add-on, a reactor or a tech lab. A barracks that builds its add-on has none
    yet, nor has a producer that takes none, as a command center. A plan counts a barracks with an add-on apart from
    one with none, so a marine said to train at the wrong one leaves the plan a barracks free that is not."""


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
    unit_id: int | None = None
    """The `Unit.id` of the structure, for one going up. `None` for one not begun, whose worker is on its way, and for
    a state that does not say, as one made by hand. A plan cancels only a structure that has one."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlannerState:
    """The state of the game a plan starts from, as plain values: what `Planner.read_state` reads, which a bot may
    change with `dataclasses.replace` and hand to `Planner.plan_now`, to leave out a base about to fall, say. The
    planner pools what it holds: it never knows which base a field, a gas building or a worker is at.

    It holds each unit as the type it counts as, as `Planner` says: a barracks for a flying one, a siege tank for a
    sieged one, a hellion for a hellbat, a refinery for a rich one.

    Raises `ValueError` for `orbital_command_energies` of more or fewer orbital commands than `units` counts, for
    `mineral_field_contents` of more or fewer fields than `mineral_fields`, and for negative `idle_workers`."""

    time: GameTime
    """The game time it was taken at, from which the plan's times count."""
    resources: Resources
    """The minerals and vespene in stock."""
    collected_resources: Resources = Resources.ZERO
    """The minerals and vespene collected in the game so far, as its score counts them. A plan adds what it expects to
    collect to it, for `BuildPlan.measure_deviation` to hold a later state's against: nothing by default, which serves a
    state made by hand as long as the later one's counts from there too."""
    supply_used: float
    """The supply taken, by units alive and in production."""
    supply_cap: float
    """The supply cap, up to the game's limit, `Supply.LIMIT`. Where it is below `supply_used`, after a supply depot
    was lost, say, a plan starts nothing that takes supply until it has raised the cap to what is taken with it."""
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
    """The minerals left in each of the `mineral_fields`, the most first. A plan takes each field to run out once that
    much is mined from it, with every worker it takes mining it from the plan's start. `None` for a state that does
    not say, as one made by hand: its fields then never run out."""
    gas_buildings_with_vespene: int = 0
    """This player's finished gas buildings with vespene left."""
    vespene_collectors: int = 0
    """The workers collecting vespene now: those the game counts as assigned to those gas buildings. The planner takes
    every other worker that builds nothing to be mining, but the `idle_workers`."""
    idle_workers: int = 0
    """The workers that neither mine, collect nor build now: none by default. A plan has each start to mine or to
    collect, and so bring in nothing for the economy's `initial_harvest_delay`, as any worker that starts work does.
    At a game's start it is every worker, since the first minerals come in only once each has walked to a field, mined
    and walked back (in game), and `Planner.read_state` says so of that moment alone. From then on the game's orders do
    not tell a worker at work from an idle one, so the count is the bot's to set: of its scouts, say. It is not the
    game's own count, `Api.ui_unit_counts`, of the workers with no order, which is 0 at a game's start (in game)."""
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

    @property
    def geysers(self) -> int:
        """Its geysers, with a gas building or without: the `free_geysers`, those of the `gas_buildings_with_vespene`,
        and those a gas building is going up on or a worker is on its way to."""
        gas_buildings_under_way = sum(build.unit_type is UnitTypeId.REFINERY for build in self.worker_builds)
        return self.free_geysers + self.gas_buildings_with_vespene + gas_buildings_under_way

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for invalid fields."""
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
        if self.idle_workers < 0:
            raise ValueError(f"idle_workers must not be negative, not {self.idle_workers}")
