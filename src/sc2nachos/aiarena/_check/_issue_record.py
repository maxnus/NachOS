import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from packaging.version import InvalidVersion, Version

from sc2nachos.aiarena._check._failure import GameRow


@dataclass(frozen=True, slots=True)
class IssueRecord:
    """What an issue records of its failure, in a comment its body starts with: the failure's `signature`, how many
    `games` hit it, the `versions` of the bot they ran, oldest first, the `recent` matches already counted, which a
    later check skips, and the `latest` ten games, newest first."""

    signature: str
    games: int
    versions: tuple[str, ...]
    recent: tuple[int, ...]
    latest: tuple[GameRow, ...]

    @classmethod
    def from_issue_body(cls, body: str) -> Self | None:
        """The record in an issue's `body`, `None` for a body without one, or with one edited past reading."""
        match = re.search(r"<!-- ladder-check (\{.*?\}) -->", body, re.DOTALL)
        if match is None:
            return None

        try:
            recorded = json.loads(match.group(1))
            return cls(
                str(recorded["signature"]),
                int(recorded["games"]),
                tuple(map(str, recorded["versions"])),
                tuple(map(int, recorded["recent"])),
                tuple(GameRow.from_dict(game) for game in recorded["latest"]),
            )
        except (KeyError, TypeError, ValueError):
            return None

    @classmethod
    def of_no_games(cls, signature: str) -> Self:
        """The record of a failure of `signature` no game has hit yet."""
        return cls(signature, 0, (), (), ())

    def with_new_games(self, new_games: Sequence[GameRow], *, first_match: int) -> Self:
        """The record with `new_games` counted, which are not among `recent`, newest first. A match below
        `first_match`, the lowest of the check that counts them, cannot come up again, and `recent` drops it."""
        versions = {*self.versions, *(game.version for game in new_games if game.version is not None)}
        recent = {*self.recent, *(game.match for game in new_games)}
        return type(self)(
            self.signature,
            self.games + len(new_games),
            tuple(sorted(versions, key=version_order_key)),
            tuple(sorted(match for match in recent if match >= first_match)),
            (*new_games, *self.latest)[:10],
        )

    def to_marker(self) -> str:
        """The comment an issue's body starts with, holding the record."""
        recorded = {
            "signature": self.signature,
            "games": self.games,
            "versions": list(self.versions),
            "recent": list(self.recent),
            "latest": [game.to_dict() for game in self.latest],
        }
        # JSON never has `>` outside a string, and escaping it inside one keeps an error's text from closing the
        # comment.
        escaped = json.dumps(recorded).replace(">", "\\u003e")
        return f"<!-- ladder-check {escaped} -->"

    def has_newer_version_than_before(self, new_games: Sequence[GameRow]) -> bool:
        """Whether one of `new_games` ran a version newer than all of `versions`."""
        newest_before = max((version_order_key(version) for version in self.versions), default=Version("0"))
        return any(version_order_key(game.version) > newest_before for game in new_games if game.version is not None)


def version_order_key(version: str) -> Version:
    """`version` as packaging orders versions, one it cannot read before every other."""
    try:
        return Version(version)
    except InvalidVersion:
        return Version("0")
