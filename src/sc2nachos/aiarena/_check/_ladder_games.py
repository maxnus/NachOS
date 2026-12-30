import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Self

from sc2nachos.aiarena._check._failure import Failure
from sc2nachos.aiarena._check._ladder_game import LadderGame


@dataclass(frozen=True, slots=True)
class LadderGames:
    """The games of one bot that `aiarena-api bot-games` wrote to a folder: the bot's id on AI Arena, `bot_id`, the
    time `since` which the games finished, and the `games`, oldest first."""

    bot_id: int
    since: datetime
    games: tuple[LadderGame, ...]

    @classmethod
    def from_folder(cls, folder: Path) -> Self:
        """The games in `folder`, with their logs. Raises `FileNotFoundError` for a folder without `games.json`, and
        `ValueError` for one that lists them otherwise than `bot-games` does."""
        listing_file = folder / "games.json"
        if not listing_file.is_file():
            raise FileNotFoundError(f"{folder} holds no games.json, as aiarena-api bot-games writes it")

        try:
            listing = json.loads(listing_file.read_text(encoding="utf-8"))
            games = tuple(LadderGame.from_listing(listed, folder) for listed in listing["games"])
            return cls(int(listing["bot"]), datetime.fromisoformat(listing["since"]), games)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{listing_file} lists no games as aiarena-api bot-games does: {error!r}") from error

    @property
    def bot_name(self) -> str:
        """The bot's name, as the newest game whose log records it gives it, else `bot <bot_id>`."""
        for game in reversed(self.games):
            zipped_bot = game.log.zipped_bot if game.log is not None else None
            if zipped_bot is not None:
                return zipped_bot.name
        return f"bot {self.bot_id}"

    @property
    def first_match(self) -> int | None:
        """The lowest match id of the games, `None` for no games."""
        return min((game.match for game in self.games), default=None)

    def failures(self) -> list[Failure]:
        """The failures in all the games, game by game."""
        return [failure for game in self.games for failure in game.failures()]
