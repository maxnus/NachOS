import re
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from sc2nachos.ladder_check._logged_error import LoggedError
from sc2nachos.ladder_zip._zipped_bot import ZippedBot


@dataclass(frozen=True, slots=True)
class _LogEntry:
    level: str
    header: str
    lines: list[str]


@dataclass(frozen=True, slots=True)
class GameLog:
    """The log a bot wrote in one game, as the `texts` of its files, which AI Arena keeps: what the bot wrote to stdout
    and to stderr, and any file of its own in its `logs` folder."""

    texts: tuple[str, ...]

    @classmethod
    def from_folder(cls, folder: Path) -> Self:
        """The log in the files ending in `.log` under `folder`, in the order of their paths."""
        files = sorted(path for path in folder.rglob("*.log") if path.is_file())
        return cls(tuple(file.read_text(encoding="utf-8", errors="replace") for file in files))

    @property
    def zipped_bot(self) -> ZippedBot | None:
        """The bot that played the game, as the line `run_from_command_line` logs at the start of a ladder game records
        it, the first such line; `None` where no line does."""
        for text in self.texts:
            for entry in _entries_of_text(text):
                if (zipped_bot := ZippedBot.from_log_message(entry.header)) is not None:
                    return zipped_bot
        return None

    def errors(self) -> list[LoggedError]:
        """Every entry logged at ERROR or CRITICAL, file by file, each file's oldest first, the bot's own frames
        being those of the packages `zipped_bot` names."""
        zipped_bot = self.zipped_bot
        own_packages = zipped_bot.packages if zipped_bot is not None else ()
        return [
            LoggedError.from_entry(entry.level, entry.header, entry.lines, own_packages=own_packages)
            for text in self.texts
            for entry in _entries_of_text(text)
            if entry.level in ("ERROR", "CRITICAL")
        ]


def _entries_of_text(text: str) -> list[_LogEntry]:
    """The entries of one log file, each with the lines that continue it; lines before the first are left out.

    An entry's first line starts with loguru's default time and level columns, `2026-12-31 05:12:03.114 | ERROR    |`,
    whatever follows them. Every other line continues the entry above it, as a traceback does. The colors loguru writes
    to a terminal are left out, should a log have them.
    """
    entries: list[_LogEntry] = []
    for line in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines():
        if match := re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} \| (?P<level>[A-Z]+) *\|(?P<header>.*)$", line):
            entries.append(_LogEntry(match.group("level"), match.group("header").strip(), [line]))
        elif entries:
            entries[-1].lines.append(line)
    return entries
