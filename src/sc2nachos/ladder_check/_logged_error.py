import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from sc2nachos.run._runners import UNCAUGHT_EXCEPTION_MESSAGE


@dataclass(frozen=True, slots=True)
class LoggedError:
    """One entry of a game's log at ERROR or CRITICAL: its `level`, its `header`, the message on its first line, and,
    where it has a traceback, the `exception` that closes it, that exception's `message`, and its `location`, as
    `file:function`, the innermost frame in the bot's own packages, else the innermost frame. `traceback` is the whole
    entry without blank lines and the values of variables loguru adds, cut to its first line and its last 58 where it
    is longer than 60."""

    level: str
    header: str
    exception: str | None
    message: str | None
    location: str | None
    traceback: str

    @classmethod
    def from_entry(cls, level: str, header: str, lines: Sequence[str], *, own_packages: Sequence[str]) -> Self:
        """The error of the entry at `level` whose first line's message is `header`, `lines` being all its lines,
        the first one included, the bot's own frames being those in `own_packages`."""
        # What loguru's default format writes between the level and the message: `module:function:line - `.
        header = re.sub(r"^\S+:\S+:\d+ - ", "", header)
        traceback_start = next((index for index, line in enumerate(lines) if line.startswith("Traceback ")), None)
        traceback = [] if traceback_start is None else lines[traceback_start:]
        # loguru marks the frame that caught the exception with `>`.
        frame_lines = [
            re.match(r'^[\s>]+File "(?P<file>[^"]+)", line \d+, in (?P<function>\S+)', line) for line in traceback
        ]
        # The exception closing a traceback, such as `ValueError: a circle must have a positive radius`, is the last
        # line of it that starts with a dotted name directly followed by a colon or the end of the line.
        exception_lines = [re.match(r"^(?P<type>[A-Za-z_][\w.]*)(?::\s?(?P<message>.*))?$", line) for line in traceback]
        frames = [frame for frame in frame_lines if frame is not None]
        raised = next((exception for exception in reversed(exception_lines) if exception is not None), None)
        return cls(
            level,
            header,
            raised.group("type").rsplit(".", 1)[-1] if raised else None,
            raised.group("message") if raised else None,
            _location_of_frames(frames, own_packages),
            _traceback_without_variable_values(lines),
        )

    @property
    def signature(self) -> str:
        """What makes two errors the same bug: the exception and where it was raised, not its message, or, for an
        error without an exception, its header with each number written `N`."""
        if self.exception is not None:
            return f"{self.exception} in {self.location}" if self.location else self.exception
        return re.sub(r"\d+", "N", self.header)

    @property
    def ended_the_game(self) -> bool:
        """Whether this is the exception `run_from_command_line` logs as it ends the game."""
        return self.level == "CRITICAL" and self.header == UNCAUGHT_EXCEPTION_MESSAGE


def _location_of_frames(frames: Sequence[re.Match[str]], own_packages: Sequence[str]) -> str | None:
    """The innermost of `frames` in `own_packages`, else the innermost, as `file:function`, the file from the folder of
    its package on; `None` for no frames."""
    if not frames:
        return None

    files_and_ownership = [_file_from_package_folder(frame.group("file"), own_packages) for frame in frames]
    own_frame_indexes = [index for index, (_, is_own) in enumerate(files_and_ownership) if is_own]
    innermost = own_frame_indexes[-1] if own_frame_indexes else len(frames) - 1
    return f"{files_and_ownership[innermost][0]}:{frames[innermost].group('function')}"


def _file_from_package_folder(file: str, own_packages: Sequence[str]) -> tuple[str, bool]:
    """`file` from the folder of its package on, and whether that package is one of `own_packages`: after the last
    `site-packages/`, or after the ladder zip's root, `/bot/`, that it starts with, and from there from the innermost
    folder of one of `own_packages`, or a module of one; `file` itself where none of these is in it."""
    if "/site-packages/" in file:
        file = file[file.rindex("/site-packages/") + len("/site-packages/") :]
    elif file.startswith("/bot/"):
        file = file.removeprefix("/bot/")
    *folders, file_name = file.split("/")
    own_starts = [index for index, folder in enumerate(folders) if folder in own_packages]
    if file_name.removesuffix(".py") in own_packages and file_name.endswith(".py"):
        own_starts.append(len(folders))
    if not own_starts:
        return file, False

    return "/".join([*folders, file_name][own_starts[-1] :]), True


def _traceback_without_variable_values(lines: Sequence[str]) -> str:
    """`lines` without blank lines and the lines loguru adds below a frame to show the values of its variables, the
    first and its last 58 where more than 60 are left."""
    kept = [line for line in lines if line.strip() and not re.match(r"^\s*[│└]", line)]
    if len(kept) > 60:
        kept = [kept[0], "    ...", *kept[-58:]]
    return "\n".join(kept)
