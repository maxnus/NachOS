from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Self

from sc2nachos.aiarena._check._failure import Failure, FailureKind, GameRow
from sc2nachos.aiarena._check._game_log import GameLog
from sc2nachos.aiarena._check._logged_error import LoggedError


@dataclass(frozen=True, slots=True)
class LadderGame:
    """One game of the bot, as `aiarena-api bot-games` lists it: its `match`, when it `finished`, its `map`, the
    `opponent`, the bot's `result` and its `result_cause` as AI Arena records them, and the bot's `log`, `None` where
    none was fetched."""

    match: int
    finished: datetime
    map: str
    opponent: str
    result: str | None
    result_cause: str | None
    log: GameLog | None

    @classmethod
    def from_listing(cls, listed: dict[str, Any], folder: Path) -> Self:
        """The game `bot-games` listed as `listed` in its `games.json` in `folder`, with the log it unpacked there.
        Raises `KeyError`, `TypeError` or `ValueError` for a game listed otherwise."""
        log = None if listed["log"] is None else GameLog.from_folder(folder / str(listed["log"]))
        return cls(
            int(listed["match"]),
            datetime.fromisoformat(listed["finished"]),
            str(listed["map"]),
            str(listed["opponent"]),
            listed["result"],
            listed["result_cause"],
            log,
        )

    @property
    def row(self) -> GameRow:
        """The game as an issue lists it."""
        zipped_bot = self.log.zipped_bot if self.log is not None else None
        result = self.result or "none"
        if self.result_cause is not None and self.result_cause != "game_rules":
            result += f" ({self.result_cause.replace('_', ' ')})"
        version = zipped_bot.version if zipped_bot is not None else None
        return GameRow(self.match, f"{self.finished:%Y-%m-%d %H:%M}", version, self.map, self.opponent, result)

    def failures(self) -> list[Failure]:
        """The failures in the game: a crash if the bot lost by one, and each distinct error it logged.

        A lost game is a crash when AI Arena gives a crash, a timeout or a race mismatch as its cause, or when the bot's
        log holds the exception `run_from_command_line` logs as it ends the game, which AI Arena can record as a plain
        loss by the game's rules. That exception in a game won or tied came after the game was decided, and is an
        error. An error of the same signature as the crash is the crash.
        """
        row = self.row
        errors = self.log.errors() if self.log is not None else []
        failures: list[Failure] = []
        crash = self._crash_failure(row, errors)
        if crash is not None:
            failures.append(crash)
        signatures = {crash.signature} if crash is not None and crash.error is not None else set()
        for error in errors:
            # An error that recurs is logged each time it does; one a game says enough.
            if error.signature not in signatures:
                signatures.add(error.signature)
                failures.append(Failure(FailureKind.ERROR, error.signature, row, error))
        return failures

    def _crash_failure(self, row: GameRow, errors: list[LoggedError]) -> Failure | None:
        exception_that_ended_it = next((error for error in reversed(errors) if error.ended_the_game), None)
        # The causes of a lost game that are the bot's own fault. AI Arena records an initialization failure as a result
        # of `none` for both bots, so it cannot say whose it was; an error behind it still shows in the log.
        crash_causes = ("crash", "timeout", "race_mismatch")
        if self.result != "loss" or (self.result_cause not in crash_causes and exception_that_ended_it is None):
            return None

        # A timeout ends the game without the bot raising anything, so whatever it raised did not cause it.
        error = None if self.result_cause == "timeout" else exception_that_ended_it
        signature = error.signature if error is not None else f"{self.result_cause} with no error in the log"
        return Failure(FailureKind.CRASH, signature, row, error)
