"""NachOS — an event-driven StarCraft II bot API for Python.

A bot makes one `Api`, subscribes handlers to the events a game hands out with `Api.on`, and plays through a runner:
`run_local` against the built-in computer or another api, or `run_from_command_line` for the ladder and local games
alike. Each turn it reads its units from `Api.units` and commands them through `Api.commands`.

The [README](https://github.com/maxnus/NachOS#readme) says how to get started and lists the guides.
"""

from sc2nachos.__about__ import __version__
from sc2nachos._shared.errors import NachOSError
from sc2nachos.api import Api, FogOnError, NoEnemyError, NotPlayingError
from sc2nachos.gamedata import Cost, Resources, ResourcesAndSupply
from sc2nachos.gamemap import Expansion, StartLocation
from sc2nachos.gametime import GameTime
from sc2nachos.geometry import Circle, Footprint, Point, Rectangle
from sc2nachos.ids import AbilityId, BuffId, UnitTypeId, UpgradeId
from sc2nachos.match import AIBuild, Computer, Difficulty, Race, Result
from sc2nachos.run import (
    ApiOpponent,
    ReplayPlayback,
    open_replay,
    open_replay_recording,
    run_from_command_line,
    run_ladder,
    run_local,
    run_recording,
    run_replay,
)
from sc2nachos.units import OwnUnit, Unit, UnitDict, Units, UnitType

__all__ = [
    "AIBuild",
    "AbilityId",
    "Api",
    "ApiOpponent",
    "BuffId",
    "Circle",
    "Computer",
    "Cost",
    "Difficulty",
    "Expansion",
    "FogOnError",
    "Footprint",
    "GameTime",
    "NachOSError",
    "NoEnemyError",
    "NotPlayingError",
    "OwnUnit",
    "Point",
    "Race",
    "Rectangle",
    "ReplayPlayback",
    "Resources",
    "ResourcesAndSupply",
    "Result",
    "StartLocation",
    "Unit",
    "UnitDict",
    "UnitType",
    "UnitTypeId",
    "Units",
    "UpgradeId",
    "__version__",
    "open_replay",
    "open_replay_recording",
    "run_from_command_line",
    "run_ladder",
    "run_local",
    "run_recording",
    "run_replay",
]
