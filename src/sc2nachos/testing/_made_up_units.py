"""Units for a bot's tests, made as NachOS makes them from a game's observations."""

from collections.abc import Iterable
from typing import Any

from s2clientprotocol import raw_pb2

from sc2nachos.commands import Command
from sc2nachos.commands._command_book import CommandBook
from sc2nachos.gamedata import GameData
from sc2nachos.gametime import GameTime
from sc2nachos.geometry import Grid, Point
from sc2nachos.match import Enemy, Race
from sc2nachos.testing._shipped_game_data import load_game_data
from sc2nachos.testing._unit_report import ENEMY_PLAYER_ID, UnitReport
from sc2nachos.units import Unit, Units
from sc2nachos.units._tracking import _Tracker


class MadeUpUnits:
    """The units of a game made up for a test, taken in one observation after another, as NachOS takes them in from a
    game: the same `Unit` and `OwnUnit` objects, kept up to date, with no game client. What they are commanded goes
    into `MadeUpUnits.staged_commands`, and is never sent.

    This player is player 1, and the enemy player 2. The units read their types from `game_data`, by default build
    75689's, as `load_game_data` reads it.
    """

    def __init__(self, game_data: GameData | None = None) -> None:
        game_data = load_game_data() if game_data is None else game_data
        enemy = Enemy(
            player_id=ENEMY_PLAYER_ID,
            requested_race=Race.RANDOM,
            name=None,
            race=None,
            ladder_id=None,
            game_data=game_data,
        )
        self._command_book = CommandBook(game_data)
        # Where creep covers the ground in the latest observation, if it said.
        self._creep: Grid[bool] | None = None
        self._tracker = _Tracker(game_data, enemy, command_book=self._command_book, on_creep=self._on_creep)
        self._step: int | None = None

    @property
    def game_data(self) -> GameData:
        """The game's data the units read their types from."""
        return self._tracker.game_data

    @property
    def staged_commands(self) -> tuple[Command, ...]:
        """Every command the units were given since they were made up, in the order they were given, as
        `sc2nachos.api.Api.staged_commands` holds a turn's. Nothing is sent, so none stops being staged."""
        return self._command_book.staged

    @property
    def units(self) -> Units[Unit[Any]]:
        """Every unit the latest observation listed."""
        return self._tracker.unit_tracker.present

    def observe(
        self,
        *reports: UnitReport,
        step: int | None = None,
        dead: Iterable[UnitReport | int] = (),
        creep: Grid[bool] | None = None,
    ) -> list[Any]:
        """Take in an observation at `step` that lists the units of `reports` and reports `dead` dead, by their reports
        or tags, and return the units of `reports` in their order: this player's as `OwnUnit`, the others as `Unit`.
        `creep` is where creep covers the ground in it, which `Unit.current_speed` reads; with none, no creep is known.

        `step` is by default the step after the latest observation's, and 0 for the first. A unit reported under a
        tag already seen is the same object as before, read anew; one seen before and not reported now is no longer
        listed. Raises `ValueError` for a step not after the latest observation's, as a game's steps only go on.
        """
        if step is None:
            step = 0 if self._step is None else self._step + 1
        elif self._step is not None and step <= self._step:
            raise ValueError(f"an observation at step {step} cannot follow one at step {self._step}")
        dead_tags = [report.tag if isinstance(report, UnitReport) else report for report in dead]
        observation = raw_pb2.ObservationRaw(
            units=[report._as_reported() for report in reports], event=raw_pb2.Event(dead_units=dead_tags)
        )
        # Set first: an update that raises partway, as for a type the curated ids leave out, has taken in part of the
        # observation at this step, so the next one must come after it.
        self._step = step
        self._creep = creep
        self._command_book._observe(GameTime(steps=step), ())
        self._tracker.update(observation, step)
        unit_tracker = self._tracker.unit_tracker
        return [unit_tracker.by_tag(report.tag) for report in reports]

    def _on_creep(self, point: Point) -> bool:
        """Whether the creep of the latest observation covers the ground at `point`: never, if it gave none."""
        return self._creep is not None and self._creep[point]
