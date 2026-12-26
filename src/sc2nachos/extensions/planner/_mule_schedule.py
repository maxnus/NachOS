"""When an orbital command has the energy of each MULE, and when its MULEs mine."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from sc2nachos.extensions.planner._economy_model import (
    ENERGY_COST_OF_A_MULE,
    ENERGY_GAINED_PER_SECOND,
    MULE_MINING_SECONDS,
)

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._economy_model import EconomyModel


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class MiningWindow:
    """One stretch of an orbital command's MULEs mining: one MULE's, or those of MULEs called one after another."""

    start_seconds: float
    """When it starts, in seconds from now."""
    end_seconds: float
    """When it ends, in seconds from now: infinite for a stretch without an end."""


@final
class MuleSchedule:
    """When an orbital command's MULEs are called and mine, by `economy`: with its `mule_energy_fraction` of the energy
    the orbital command gains."""

    __slots__ = ("_mule_energy_fraction",)

    def __init__(self, economy: EconomyModel) -> None:
        self._mule_energy_fraction = economy.mule_energy_fraction

    def seconds_until_each_mule(self, *, energy: float, until_seconds: float) -> tuple[float, ...]:
        """The seconds from now at which an orbital command that has `energy` now has the energy of each further MULE
        or scan: of its first at 50 energy, of its second at 100, and so on, for those before `until_seconds`. It
        gains the economy's `mule_energy_fraction` of 0.7875 energy a second for them (stated). None with a fraction
        of 0."""
        gained_per_second = self._mule_energy_fraction * ENERGY_GAINED_PER_SECOND
        if gained_per_second <= 0:
            return ()

        seconds = (
            max(number * ENERGY_COST_OF_A_MULE - energy, 0.0) / gained_per_second for number in itertools.count(1)
        )
        return tuple(itertools.takewhile(lambda second: second < until_seconds, seconds))

    def mule_mining_windows(self, *, energy: float, until_seconds: float) -> tuple[MiningWindow, ...]:
        """When the MULEs of an orbital command that has `energy` now mine, if it keeps no scan: each stretch of
        mining, for the stretches that start before `until_seconds`.

        It calls a MULE each time `seconds_until_each_mule` gives, and the MULE mines for `MULE_MINING_SECONDS`. With
        all the energy for MULEs, those called as their energy is gained mine one after another, and are one stretch
        without an end.
        """
        calls = self.seconds_until_each_mule(energy=energy, until_seconds=until_seconds)
        if self._mule_energy_fraction < 1:
            return tuple(MiningWindow(start_seconds=call, end_seconds=call + MULE_MINING_SECONDS) for call in calls)

        called_from_energy_it_has = max(math.ceil(energy / ENERGY_COST_OF_A_MULE), 1) - 1
        windows = [
            MiningWindow(start_seconds=call, end_seconds=call + MULE_MINING_SECONDS)
            for call in calls[:called_from_energy_it_has]
        ]
        if len(calls) > called_from_energy_it_has:
            windows.append(MiningWindow(start_seconds=calls[called_from_energy_it_has], end_seconds=math.inf))
        return tuple(windows)
