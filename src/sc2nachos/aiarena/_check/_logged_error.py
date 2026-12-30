import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from sc2nachos.run._runners import UNCAUGHT_EXCEPTION_MESSAGE


@dataclass(frozen=True, slots=True)
class LoggedError:
    """One entry of a game's log at ERROR or CRITICAL: its `level`, its `header`, the message on its first line, and,
    where it has a traceback, the `exception` that closes it, that exception's `message`, and its `location`, as
    `file:function`, the innermost frame in the bot's own packages, else the innermost frame. `traceback` is the entry
    up to the end of its traceback, without blank lines and the values of variables loguru adds, each line cut to 300
    characters, and the whole cut to its first line and its last 58 where it is longer than 60."""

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
        traceback = _TracebackInEntry.of_lines(lines)
        raised = traceback.raised
        return cls(
            level,
            header,
            raised.group("type").rsplit(".", 1)[-1] if raised else None,
            raised.group("message") if raised else None,
            _location_of_frames(traceback.frames, own_packages),
            _traceback_shortened_for_an_issue(lines[: traceback.end]),
        )

    @property
    def signature(self) -> str:
        """What makes two errors the same bug: the exception and where it was raised, not its message, or, for an
        error without an exception, its header with each number written `N`, cut to 500 characters."""
        if self.exception is not None:
            return f"{self.exception} in {self.location}" if self.location else self.exception
        return re.sub(r"\d+", "N", self.header)[:500]

    @property
    def ended_the_game(self) -> bool:
        """Whether this is the exception `run_from_command_line` logs as it ends the game, whatever the bot's format
        writes around its message."""
        return self.level == "CRITICAL" and UNCAUGHT_EXCEPTION_MESSAGE in self.header


@dataclass(frozen=True, slots=True)
class _TracebackInEntry:
    """The traceback in the lines of one log entry, as Python and loguru write it: the `frames` of its last exception,
    innermost last, the line naming that exception, `raised`, as matched, and `end`, the index of the first line after
    the traceback, the length of the lines where they hold none."""

    frames: tuple[re.Match[str], ...]
    raised: re.Match[str] | None
    end: int

    @classmethod
    def of_lines(cls, lines: Sequence[str]) -> Self:
        """The traceback in `lines`, from the first line that starts one: a chained exception's traceback, after
        `During handling of the above exception, ...` or `The above exception was the direct cause ...`, continues
        it, and any other line after the message of its last exception, such as output not written by loguru, is not
        part of it."""
        start = next((index for index, line in enumerate(lines) if line.startswith("Traceback ")), None)
        if start is None:
            return cls((), None, len(lines))

        while True:
            traceback = cls._one_of_a_chain(lines, start)
            start = _start_of_chained_traceback(lines, traceback.end)
            if start is None:
                return traceback

    @classmethod
    def _one_of_a_chain(cls, lines: Sequence[str], start: int) -> Self:
        """The traceback whose first line is `lines[start]`: its frames, then the first line after them that is not
        indented, which names its exception, whose message runs to a blank line or the start of another traceback."""
        frames: list[re.Match[str]] = []
        for index in range(start + 1, len(lines)):
            line = lines[index]
            # loguru marks the frame that caught the exception with `>`.
            if frame := re.match(r'^[\s>]+File "(?P<file>[^"]+)", line \d+, in (?P<function>\S+)', line):
                frames.append(frame)
            elif line.strip() and not line[0].isspace():
                # Such as `ValueError: a circle must have a positive radius`.
                raised = re.match(r"^(?P<type>[A-Za-z_][\w.]*)(?::\s?(?P<message>.*))?$", line)
                after_message = (
                    later
                    for later in range(index + 1, len(lines))
                    if not lines[later].strip() or lines[later].startswith("Traceback ")
                )
                return cls(tuple(frames), raised, next(after_message, len(lines)))
        return cls(tuple(frames), None, len(lines))


def _start_of_chained_traceback(lines: Sequence[str], end: int) -> int | None:
    """The index of the traceback of a chained exception that continues the traceback ending before `lines[end]`,
    `None` where none does: the next line that is not blank says the chain goes on, and the next one starts the
    traceback, whatever blank lines are around them, one each side as Python writes them, two as loguru does."""
    following = (index for index in range(end, len(lines)) if lines[index].strip())
    chain_sentence, chained_traceback = next(following, None), next(following, None)
    if chain_sentence is None or chained_traceback is None:
        return None

    goes_on = lines[chain_sentence].strip() in (
        "During handling of the above exception, another exception occurred:",
        "The above exception was the direct cause of the following exception:",
    )
    return chained_traceback if goes_on and lines[chained_traceback].startswith("Traceback ") else None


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
    """`file` from the folder of its package on, with `/` between folders whatever system wrote it, and whether that
    package is one of `own_packages`. Under the last `site-packages/`, or under the ladder zip's root, `/bot/`, that it
    starts with, the package is the first folder there, or the module itself; elsewhere it is the innermost folder of
    one of `own_packages`, or a module of one, and `file` is itself where none is in it."""
    file = file.replace("\\", "/")
    if "/site-packages/" in file:
        under_root: str | None = file[file.rindex("/site-packages/") + len("/site-packages/") :]
    else:
        under_root = file.removeprefix("/bot/") if file.startswith("/bot/") else None
    if under_root is not None:
        return under_root, under_root.split("/")[0].removesuffix(".py") in own_packages

    *folders, file_name = file.split("/")
    own_starts = [index for index, folder in enumerate(folders) if folder in own_packages]
    if file_name.removesuffix(".py") in own_packages and file_name.endswith(".py"):
        own_starts.append(len(folders))
    if not own_starts:
        return file, False

    return "/".join([*folders, file_name][own_starts[-1] :]), True


def _traceback_shortened_for_an_issue(lines: Sequence[str]) -> str:
    """`lines` without blank lines and the lines loguru adds below a frame to show the values of its variables, each
    cut to 300 characters, the first and its last 58 where more than 60 are left."""
    kept = [shortened_to(line, 300) for line in lines if line.strip() and not re.match(r"^\s*[│└]", line)]
    if len(kept) > 60:
        kept = [kept[0], "    ...", *kept[-58:]]
    return "\n".join(kept)


def shortened_to(text: str, most_characters: int) -> str:
    """`text`, cut to `most_characters` with an ellipsis at the end where it is longer."""
    return text if len(text) <= most_characters else text[: most_characters - 1] + "…"
