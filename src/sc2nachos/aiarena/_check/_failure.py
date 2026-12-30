from dataclasses import dataclass
from enum import Enum
from typing import Any, Self

from sc2nachos.aiarena._check._logged_error import LoggedError

# The columns of `GameRow.to_table_row`.
GAME_TABLE_HEADER = "| Match | Finished (UTC) | Version | Map | Opponent | Result |\n|---|---|---|---|---|---|"


class FailureKind(Enum):
    """What went wrong in a game: the bot crashed, or it logged an error and played on."""

    CRASH = "crash"
    ERROR = "error"

    @property
    def label(self) -> str:
        """The label of the issues of this kind of failure: `ladder-crash`, `ladder-error`."""
        return f"ladder-{self.value}"

    @property
    def label_color(self) -> str:
        """The color of `label`, as GitHub takes it."""
        return "b60205" if self is FailureKind.CRASH else "d93f0b"

    @property
    def label_description(self) -> str:
        """The description of `label`."""
        if self is FailureKind.CRASH:
            return "The bot crashed or timed out in an AI Arena game"
        return "The bot logged an error in an AI Arena game and played on"


@dataclass(frozen=True, slots=True)
class GameRow:
    """One game as an issue lists it: its `match`, when it `finished`, as `2026-12-31 05:12` in UTC, the `version`
    of the bot that played it, `None` where unknown, the `map`, the `opponent`, and the bot's `result`, with its cause
    where the game's rules did not decide it: `loss (crash)`."""

    match: int
    finished: str
    version: str | None
    map: str
    opponent: str
    result: str

    @classmethod
    def from_dict(cls, recorded: dict[str, Any]) -> Self:
        """The game an issue's record holds as `to_dict` wrote it."""
        return cls(
            int(recorded["match"]),
            str(recorded["finished"]),
            None if recorded["version"] is None else str(recorded["version"]),
            str(recorded["map"]),
            str(recorded["opponent"]),
            str(recorded["result"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """The game as an issue's record holds it."""
        return {
            "match": self.match,
            "finished": self.finished,
            "version": self.version,
            "map": self.map,
            "opponent": self.opponent,
            "result": self.result,
        }

    def to_table_row(self) -> str:
        """The game as a row of an issue's table, under `GAME_TABLE_HEADER`."""
        link = f"[{self.match}](https://aiarena.net/matches/{self.match}/)"
        cells = [link, self.finished, self.version or "?", self.map, self.opponent, self.result]
        return "| " + " | ".join(markdown_table_cell(cell) for cell in cells) + " |"


@dataclass(frozen=True, slots=True)
class Failure:
    """One distinct failure in one game: its `kind`, the `signature` that tells it from another, the `game`, and the
    `error` the bot logged, `None` for a crash that left no error in the log."""

    kind: FailureKind
    signature: str
    game: GameRow
    error: LoggedError | None


def markdown_table_cell(text: str) -> str:
    """`text` as the cell of a Markdown table: a `|` in it, which would end the cell, escaped."""
    return text.replace("|", "\\|")
