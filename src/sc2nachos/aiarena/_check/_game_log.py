import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from sc2nachos.aiarena._check._logged_error import LoggedError
from sc2nachos.run._zipped_bot import ZippedBot


@dataclass(frozen=True, slots=True)
class _LogEntry:
    level: str
    header: str
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GameLog:
    """The log a bot wrote in one game, which AI Arena keeps, read from the texts of its files: what the bot wrote to
    stdout and to stderr, and any file of its own in its `logs` folder. `zipped_bot` is the bot that played the game,
    as the first line `run_from_command_line` logs of it at the start of a ladder game records it, `None` where no line
    does."""

    _entries: tuple[_LogEntry, ...]
    zipped_bot: ZippedBot | None

    @classmethod
    def from_texts(cls, texts: Sequence[str]) -> Self:
        """The log in the `texts` of its files."""
        entries = tuple(entry for text in texts for entry in _entries_of_text(text))
        zipped_bots = (ZippedBot.from_log_message(entry.header) for entry in entries)
        return cls(entries, next((zipped_bot for zipped_bot in zipped_bots if zipped_bot is not None), None))

    @classmethod
    def from_folder(cls, folder: Path) -> Self:
        """The log in the files ending in `.log` under `folder`, in the order of their paths."""
        files = sorted(path for path in folder.rglob("*.log") if path.is_file())
        return cls.from_texts([file.read_text(encoding="utf-8", errors="replace") for file in files])

    def errors(self) -> list[LoggedError]:
        """Every entry logged at ERROR or CRITICAL, file by file, each file's oldest first, the bot's own frames
        being those of the packages `zipped_bot` names."""
        own_packages = self.zipped_bot.packages if self.zipped_bot is not None else ()
        return [
            LoggedError.from_entry(entry.level, entry.header, entry.lines, own_packages=own_packages)
            for entry in self._entries
            if entry.level in ("ERROR", "CRITICAL")
        ]


def _entries_of_text(text: str) -> list[_LogEntry]:
    """The entries of one log file, each with the lines that continue it; lines before the first are left out.

    An entry's first line starts with loguru's default time and level columns, `2026-12-31 05:12:03.114 | ERROR    |`,
    whatever follows them. Every other line continues the entry above it, as a traceback does. The colors loguru writes
    to a terminal are left out, should a log have them.
    """
    entries: list[tuple[str, str, list[str]]] = []
    for line in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines():
        if match := re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} \| (?P<level>[A-Z]+) *\|(?P<header>.*)$", line):
            entries.append((match.group("level"), match.group("header").strip(), [line]))
        elif entries:
            entries[-1][2].append(line)
    return [_LogEntry(level, header, tuple(lines)) for level, header, lines in entries]
