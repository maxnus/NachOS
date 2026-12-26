"""What the bot assumes of its economy: what its workers bring in, and how far they walk to build."""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, final

from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId
from sc2nachos.units import UnitType

# What SCVs brought in over 180 seconds of speed mining (in game): twelve at a main's eight mineral fields, four at two
# refineries, two at each, and six at two refineries, three at each.
_SECONDS_MEASURED: Final = 180
_MINERALS_MINED_BY_TWELVE_SCVS: Final = 2315
_VESPENE_COLLECTED_BY_FOUR_SCVS: Final = 780
_VESPENE_COLLECTED_BY_SIX_SCVS: Final = 984
_MINERALS_PER_MINER_SECOND: Final = _MINERALS_MINED_BY_TWELVE_SCVS / _SECONDS_MEASURED / 12
_VESPENE_PER_COLLECTOR_SECOND: Final = _VESPENE_COLLECTED_BY_FOUR_SCVS / _SECONDS_MEASURED / 4
_VESPENE_PER_THIRD_COLLECTOR_SECOND: Final = (
    (_VESPENE_COLLECTED_BY_SIX_SCVS - _VESPENE_COLLECTED_BY_FOUR_SCVS) / _SECONDS_MEASURED / 2
)
# An orbital command's MULEs (stated): a MULE costs 50 energy and mines 225 minerals, and an orbital command gains
# 0.7875 energy a second, the energy of a MULE in 63.5 seconds.
_MINERALS_MINED_BY_A_MULE: Final = 225
_ENERGY_COST_OF_A_MULE: Final = 50
_ENERGY_GAINED_PER_SECOND: Final = 0.7875
_SECONDS_TO_GAIN_THE_ENERGY_OF_A_MULE: Final = _ENERGY_COST_OF_A_MULE / _ENERGY_GAINED_PER_SECOND
MULE_MINERALS_PER_MINING_SECOND: Final = _MINERALS_MINED_BY_A_MULE / _SECONDS_TO_GAIN_THE_ENERGY_OF_A_MULE
"""The minerals a MULE mines a second while it mines, as `mule_mining_windows` has it mine: its 225 minerals evenly
over the 63.5 seconds its energy takes to gain."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EconomyModel:
    """What the bot assumes of its economy, which the planner plans with: what each worker mines or collects, what each
    orbital command's MULEs mine, and how far a worker walks.

    The workers are pooled: in each interval the planner splits them anew among every mineral field and gas building
    there is, as if each could work anywhere at once. So a new worker mines from when it is done, even one that has to
    walk to another base first.

    Raises `ValueError` for a negative rate, delay or walk, a rate above the one before it, a `mule_energy_fraction`
    outside 0 to 1, or a `mule_energy_reserve` outside 0 to 150.
    """

    minerals_per_miner_second: Sequence[float] = (_MINERALS_PER_MINER_SECOND,) * 2
    """The minerals a worker mines a second, one number for each worker a mineral field takes, the first worker's
    first. By default two workers a field, each at the rate twelve SCVs speed mined a main's eight fields at (in
    game)."""
    vespene_per_collector_second: Sequence[float] = (
        _VESPENE_PER_COLLECTOR_SECOND,
        _VESPENE_PER_COLLECTOR_SECOND,
        _VESPENE_PER_THIRD_COLLECTOR_SECOND,
    )
    """The vespene a worker collects a second, one number for each worker a gas building takes, the first worker's
    first. By default three workers: the first two at the rate two SCVs a refinery collected at, and the third at what
    a third added, about half of that (in game)."""
    mule_energy_reserve: float = 0.0
    """The energy each orbital command keeps before it calls its first MULE, as a bot keeps the energy of a scan: none
    by default, and 150 at most, since an orbital command holds 200 and a MULE costs 50. A new orbital command has 50
    energy (stated), so with none kept it calls a MULE the moment it is done, and with 50 kept, 63.5 seconds later. An
    orbital command that stands when a plan is made is taken to hold the reserve already."""
    mule_energy_fraction: float = 1.0
    """The share of the energy an orbital command gains after its first MULE that the bot spends on MULEs, from 0 to 1,
    which sets how long after one MULE it calls the next. With all of it, the default, that is 63.5 seconds, each MULE
    as the one before is done. With half of it, 127 seconds, a MULE and a scan in turns. With 0 the bot calls no MULE
    at all."""
    initial_harvest_delay: GameTime = GameTime(seconds=3)
    """How long a worker brings in nothing when it starts to mine or to collect: by default 3 seconds, about what a
    worker moved between minerals and vespene loses (in game). A new worker pays it, a worker moved between minerals
    and vespene, and a builder back from its structure."""
    builder_walk_time: Callable[[UnitTypeId], GameTime | None] | None = None
    """How long a worker walks to build a structure, and as long back: a function that takes the structure's unit type
    and returns the time, or `None` for the default, which is `new_base_walk_time` to a townhall and 3 seconds to any
    other structure. It is asked about every structure a worker builds. The builder pays its `initial_harvest_delay`
    during the walk back, so it is away for the longer of the two after its build. `builder_walk_time_of` reads it."""
    new_base_walk_time: GameTime = GameTime(seconds=8)
    """How long the walk to a new base takes: by default 8 seconds, about the walk from a main's mineral line to its
    natural (in game). A new townhall's mineral fields count from this long after it is done, when the first workers
    arrive, and it is the default walk of the worker that builds a townhall. Its geysers count from when it is done,
    since a gas building takes longer to build than the walk."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for a field that holds what the class's docstring refuses."""
        for name, rates in (
            ("minerals_per_miner_second", self.minerals_per_miner_second),
            ("vespene_per_collector_second", self.vespene_per_collector_second),
        ):
            if any(rate < 0 for rate in rates):
                raise ValueError(f"{name} must not be negative: {list(rates)}")
            if any(later > earlier for earlier, later in itertools.pairwise(rates)):
                raise ValueError(f"{name} must each be at most the one before: {list(rates)}")
        if not 0 <= self.mule_energy_fraction <= 1:
            raise ValueError(f"mule_energy_fraction must be 0 to 1, not {self.mule_energy_fraction}")
        # An orbital command holds at most 200 energy (stated), and a MULE costs 50 of it.
        if not 0 <= self.mule_energy_reserve <= 150:
            raise ValueError(f"mule_energy_reserve must be 0 to 150, not {self.mule_energy_reserve}")
        if self.initial_harvest_delay < GameTime.ZERO:
            raise ValueError(f"initial_harvest_delay must not be negative, not {self.initial_harvest_delay}")
        if self.new_base_walk_time < GameTime.ZERO:
            raise ValueError(f"new_base_walk_time must not be negative, not {self.new_base_walk_time}")

    @property
    def mule_minerals_per_orbital_second(self) -> float:
        """The minerals each orbital command's MULEs mine a second on average, over the pauses between them:
        `mule_energy_fraction` of a MULE's 225 minerals for each 50 energy an orbital command gains (stated)."""
        return self.mule_energy_fraction * MULE_MINERALS_PER_MINING_SECOND

    def minerals_mined_a_second(self, *, workers: int, mineral_fields: int, orbital_commands: int) -> float:
        """The minerals `workers` mine a second if every one mines, at `mineral_fields`, as many at each field's better
        rates as the fields take, with what the MULEs of `orbital_commands` mine."""
        mined = self.mule_minerals_per_orbital_second * orbital_commands
        workers_left = workers
        for workers_a_field, rate in rate_tiers(self.minerals_per_miner_second):
            mining = min(workers_left, workers_a_field * mineral_fields)
            mined += rate * mining
            workers_left -= mining
        return mined

    def builder_walk_time_of(self, unit_type: UnitTypeId) -> GameTime:
        """How long a worker walks to build a structure of `unit_type`: what `builder_walk_time` returns for it, or the
        default where that is `None`, `new_base_walk_time` to a townhall and 3 seconds to any other structure, a little
        over what an SCV from the mineral line took to a structure in its main (in game).

        Raises `ValueError` for a negative time from `builder_walk_time`.
        """
        returned = None if self.builder_walk_time is None else self.builder_walk_time(unit_type)
        if returned is None:
            return self.new_base_walk_time if unit_type in UnitType.Townhall.type_ids else GameTime(seconds=3)

        if returned < GameTime.ZERO:
            raise ValueError(
                f"builder_walk_time must not return a negative time, but returned {returned} for {unit_type.name}"
            )

        return returned


def mule_mining_windows(economy: EconomyModel, *, until_seconds: float) -> tuple[tuple[float, float], ...]:
    """When the MULEs of one orbital command mine, by `economy`: each stretch of mining as its start and its end, in
    seconds from when the orbital command is done, for the stretches that start before `until_seconds`.

    The orbital command calls its first MULE once it has gained the economy's `mule_energy_reserve`, and each one after
    it once it has gained a MULE's 50 energy divided by the economy's `mule_energy_fraction`. A MULE's 225 minerals are
    counted as mined evenly over the 63.5 seconds that 50 energy takes to gain, a second less than a MULE lives, so
    that MULEs called one after another mine without a pause: with all the energy spent on MULEs they are one stretch
    without an end.
    """
    if economy.mule_energy_fraction <= 0:
        return ()

    first_call = economy.mule_energy_reserve / _ENERGY_GAINED_PER_SECOND
    if economy.mule_energy_fraction >= 1:
        return ((first_call, math.inf),)

    seconds_between_calls = _SECONDS_TO_GAIN_THE_ENERGY_OF_A_MULE / economy.mule_energy_fraction
    calls = itertools.takewhile(
        lambda call: call < until_seconds,
        (first_call + number * seconds_between_calls for number in itertools.count()),
    )
    return tuple((call, call + _SECONDS_TO_GAIN_THE_ENERGY_OF_A_MULE) for call in calls)


def rate_tiers(rates: Sequence[float]) -> tuple[tuple[int, float], ...]:
    """`rates`, each worker's at a field or refinery, as tiers: each run of one rate above 0, as how many workers it
    takes and that rate."""
    return tuple((len(list(run)), rate) for rate, run in itertools.groupby(rates) if rate > 0)
