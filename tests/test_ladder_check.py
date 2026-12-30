"""The ladder check, on logs NachOS writes as a ladder game does: what it reads out of them, how it tells a crash from
an error, and how it keeps one issue for each failure, against a made-up GitHub."""

import importlib
import io
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from loguru import logger

from sc2nachos import Api, Computer, Difficulty, GameTime, Race, Result, run_from_command_line
from sc2nachos.aiarena.__main__ import main
from sc2nachos.aiarena._check._command_line import error_text
from sc2nachos.aiarena._check._failure import Failure, FailureKind, GameRow
from sc2nachos.aiarena._check._game_log import GameLog
from sc2nachos.aiarena._check._github_issues import GitHubIssues
from sc2nachos.aiarena._check._issue_record import IssueRecord
from sc2nachos.aiarena._check._issue_update import IssueUpdate, LadderBot
from sc2nachos.aiarena._check._ladder_game import LadderGame
from sc2nachos.aiarena._check._logged_error import LoggedError
from sc2nachos.events import TurnEvent
from sc2nachos.events._event_bus import _EventBus
from sc2nachos.match import Participant
from sc2nachos.protocol import Client, WebSocketTransport
from sc2nachos.run import GameProcess, MapFile, MapNotFoundError, _runners, free_port
from sc2nachos.run._zipped_bot import ZippedBot

# The format of loguru's own handler, which a bot that keeps it writes its log in.
LOGURU_DEFAULT_FORMAT = "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}"

MY_BOT = ZippedBot("MyBot", "1.4.0", ("my_bot",))

MY_BOT_ARMY = """\
def attack(radius):
    _draw_circle(radius)


def _draw_circle(radius):
    if radius <= 0:
        raise ValueError(f"a circle must have a positive radius, not {radius}")


def pick_target(targets):
    return targets["scv"]
"""


@pytest.fixture
def my_bot_army(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The module `my_bot.army` of a bot's own package, `my_bot`, in a folder of its own, as the ladder unpacks it."""
    (tmp_path / "bot" / "my_bot").mkdir(parents=True)
    (tmp_path / "bot" / "my_bot" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "bot" / "my_bot" / "army.py").write_text(MY_BOT_ARMY, encoding="utf-8")
    (tmp_path / "bot" / "ladder_zip.json").write_text(MY_BOT.to_json(), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path / "bot"))
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "bot" / "run.py")])
    yield importlib.import_module("my_bot.army")
    sys.modules.pop("my_bot.army", None)
    sys.modules.pop("my_bot", None)


@pytest.fixture
def play_ladder_game(my_bot_army: Any, monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Play a ladder game with `run_from_command_line`, logged by loguru to a log file as a bot keeping loguru's own
    handler logs on the ladder: a handler whose exception is caught each `turns` and logged, the bot attacking with a
    radius of 0, and, where the game `crashes`, an exception out of the game, a radius of -1."""

    def play_game(log_file: Path, *, turns: int = 1, crashes: bool = False) -> None:
        bus = _EventBus()

        @bus.on(TurnEvent, catch_exceptions=True)
        def attack_on_turn(_: TurnEvent) -> None:
            my_bot_army.attack(0)

        def run_ladder(api: Api, **_: Any) -> Result:
            for step in range(turns):
                bus.emit(TurnEvent(time=GameTime(steps=step)))
            if crashes:
                my_bot_army.attack(-1)
            return Result.DEFEAT

        monkeypatch.setattr(_runners, "run_ladder", run_ladder)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        sink = logger.add(log_file, format=LOGURU_DEFAULT_FORMAT, colorize=False, backtrace=True, diagnose=True)
        try:
            if crashes:
                with pytest.raises(ValueError, match="positive radius, not -1"):
                    run_from_command_line(Api(), ["--GamePort", "5000"], race=Race.TERRAN)
            else:
                run_from_command_line(Api(), ["--GamePort", "5000"], race=Race.TERRAN)
        finally:
            logger.remove(sink)

    return play_game


ENDED = "The game ended on an exception nothing caught"


def log_entry(level: str, message: str, *, raised: str | None = None) -> str:
    """One entry of a log in loguru's default format, at `level`, with a traceback of `raised` out of the bot's army
    where given."""
    lines = [f"2026-12-29 21:40:00.000 | {level: <8} | my_bot.army:attack:2 - {message}"]
    if raised is not None:
        lines += ["Traceback (most recent call last):", '  File "/bot/my_bot/army.py", line 7, in _draw_circle']
        lines += ["    raise", f"{raised}: boom"]
    return "\n".join(lines) + "\n"


ZIP_LINE = log_entry("INFO", MY_BOT.log_message("0.13.0"))
HANDLER_ERROR = log_entry("ERROR", "attack_on_turn raised on TurnEvent", raised="KeyError")
ENDED_THE_GAME = log_entry("CRITICAL", ENDED, raised="ValueError")


def ladder_game(
    *entries: str, result: str | None = "loss", cause: str | None = "game_rules", match: int = 5030848
) -> LadderGame:
    """A game whose log holds the ladder zip's line and `entries`."""
    log = GameLog.from_texts(["".join([ZIP_LINE, *entries])])
    return LadderGame(match, datetime(2026, 12, 29, 21, 44, tzinfo=UTC), "PylonAIE_v4", "Opponent", result, cause, log)


class TestReadingTheLog:
    def test_a_handler_s_exception_is_read_with_where_in_the_bot_it_was_raised(
        self, play_ladder_game: Callable[..., None], tmp_path: Path
    ) -> None:
        play_ladder_game(tmp_path / "game" / "stderr.log")
        (error,) = GameLog.from_folder(tmp_path / "game").errors()
        assert (error.level, error.exception) == ("ERROR", "ValueError")
        assert error.signature == "ValueError in my_bot/army.py:_draw_circle"
        assert error.message == "a circle must have a positive radius, not 0"
        assert error.header.endswith("attack_on_turn raised on TurnEvent(time=GameTime(steps=0))")
        assert not error.ended_the_game

    def test_the_exception_that_ended_the_game_is_read_as_such(
        self, play_ladder_game: Callable[..., None], tmp_path: Path
    ) -> None:
        play_ladder_game(tmp_path / "game" / "stderr.log", turns=0, crashes=True)
        (error,) = GameLog.from_folder(tmp_path / "game").errors()
        assert (error.level, error.header, error.ended_the_game) == ("CRITICAL", ENDED, True)
        assert error.signature == "ValueError in my_bot/army.py:_draw_circle"
        assert error.traceback.splitlines()[-1] == "ValueError: a circle must have a positive radius, not -1"

    def test_the_traceback_keeps_the_frames_without_the_values_loguru_adds(
        self, play_ladder_game: Callable[..., None], tmp_path: Path
    ) -> None:
        play_ladder_game(tmp_path / "game" / "stderr.log", turns=0, crashes=True)
        log_text = (tmp_path / "game" / "stderr.log").read_text(encoding="utf-8")
        assert "└" in log_text
        (error,) = GameLog.from_folder(tmp_path / "game").errors()
        assert "└" not in error.traceback and "│" not in error.traceback
        # The traceback keeps the paths as the system wrote them.
        assert 'my_bot/army.py", line 7, in _draw_circle' in error.traceback.replace("\\", "/")

    def test_the_bot_the_zip_records_is_read_from_its_line(
        self, play_ladder_game: Callable[..., None], tmp_path: Path
    ) -> None:
        play_ladder_game(tmp_path / "game" / "stderr.log", turns=0)
        assert GameLog.from_folder(tmp_path / "game").zipped_bot == MY_BOT
        assert GameLog.from_texts(["2026-12-31 05:12:03.114 | INFO     | x:y:1 - Expanding\n"]).zipped_bot is None

    def test_every_log_file_is_read_and_an_error_recurring_in_a_game_counts_once(
        self, play_ladder_game: Callable[..., None], tmp_path: Path
    ) -> None:
        play_ladder_game(tmp_path / "game" / "stderr.log", turns=3)
        (tmp_path / "game" / "stdout.log").write_text("Starting\n", encoding="utf-8")
        log = GameLog.from_folder(tmp_path / "game")
        assert len(log.errors()) == 3
        game = LadderGame(1, datetime.now(UTC), "PylonAIE_v4", "Opponent", "win", "game_rules", log)
        assert [(failure.kind, failure.signature) for failure in game.failures()] == [
            (FailureKind.ERROR, "ValueError in my_bot/army.py:_draw_circle")
        ]

    def test_an_entry_is_one_that_starts_with_loguru_s_time_and_level_whatever_follows(self) -> None:
        log = GameLog.from_texts(
            [
                "a line before any entry\n"
                "\x1b[32m2026-12-31 05:12:03.114\x1b[0m | \x1b[31mERROR   \x1b[0m | "
                "[1344|01:00][army|attack] Lost 3 tanks\n"
                "2026-12-31 05:12:04.000 | WARNING  | my_bot.army:retreat:12 - Retreating\n"
                "2026-12-31 05:12:05.000 | ERROR    | my_bot.army:retreat:14 - Order 4 failed for unit 391\n"
                "    on the second line of the message\n",
            ]
        )
        lost, failed = log.errors()
        assert lost.header == "[1344|01:00][army|attack] Lost 3 tanks"
        assert lost.signature == "[N|N:N][army|attack] Lost N tanks"
        assert (failed.header, failed.exception) == ("Order 4 failed for unit 391", None)
        assert failed.signature == "Order N failed for unit N"

    def test_the_exception_that_ended_the_game_is_read_whatever_the_bot_s_format_writes_around_it(self) -> None:
        log = GameLog.from_texts([f"2026-12-31 05:12:03.114 | CRITICAL | [1344|01:00][run|play] {ENDED} (bot 1.4.0)\n"])
        (error,) = log.errors()
        assert error.ended_the_game

    def test_a_header_s_signature_is_cut_to_500_characters(self) -> None:
        (error,) = GameLog.from_texts([log_entry("ERROR", "No placement for " + "x" * 1000)]).errors()
        assert len(error.signature) == 500


TRACEBACK_OF_THE_ARMY = [
    "2026-12-31 05:12:03.114 | ERROR    | x:y:1 - handler raised",
    "Traceback (most recent call last):",
    '  File "/bot/my_bot/army.py", line 3, in plan',
    "    call()",
]


class TestReadingATraceback:
    def test_a_message_of_several_lines_is_read_from_its_first(self) -> None:
        lines = [
            *TRACEBACK_OF_THE_ARMY,
            "pydantic_core.ValidationError: 1 validation error for Plan",
            "target",
            "  Field required [type=missing]",
        ]
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("my_bot",))
        assert (error.signature, error.message) == (
            "ValidationError in my_bot/army.py:plan",
            "1 validation error for Plan",
        )
        assert error.traceback.endswith("  Field required [type=missing]")

    def test_output_after_the_traceback_is_not_part_of_it(self) -> None:
        lines = [
            *TRACEBACK_OF_THE_ARMY,
            "KeyError: 'scv'",
            "",
            "Unclosed client session",
            "client_session: <aiohttp.client.ClientSession object at 0x7f>",
            # Python's own traceback, as it writes it to stderr after the bot's exception escapes run.py.
            "Traceback (most recent call last):",
            '  File "/bot/run.py", line 12, in <module>',
            "RuntimeError: Event loop is closed",
        ]
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("my_bot",))
        assert (error.signature, error.traceback.splitlines()[-1]) == (
            "KeyError in my_bot/army.py:plan",
            "KeyError: 'scv'",
        )

    @pytest.mark.parametrize(
        "chained_by",
        [
            "During handling of the above exception, another exception occurred:",
            "The above exception was the direct cause of the following exception:",
        ],
    )
    def test_a_chained_exception_is_the_last_of_the_chain(self, chained_by: str) -> None:
        lines = [
            *TRACEBACK_OF_THE_ARMY,
            "KeyError: 'scv'",
            "",
            chained_by,
            "",
            "Traceback (most recent call last):",
            '  File "/bot/my_bot/economy.py", line 8, in expand',
            "    plan()",
            "RuntimeError: no plan",
        ]
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("my_bot",))
        assert error.signature == "RuntimeError in my_bot/economy.py:expand"

    @pytest.mark.parametrize("chained", [True, False], ids=["raised from", "raised while handling"])
    def test_a_chained_exception_loguru_logs_is_the_last_of_the_chain(self, tmp_path: Path, chained: bool) -> None:
        def inner() -> None:
            raise KeyError("scv")

        def outer() -> None:
            try:
                inner()
            except KeyError as error:
                if chained:
                    raise RuntimeError("no plan") from error
                raise RuntimeError("no plan")  # noqa: B904

        log_file = tmp_path / "stderr.log"
        sink = logger.add(log_file, format=LOGURU_DEFAULT_FORMAT, colorize=False, backtrace=True, diagnose=True)
        try:
            outer()
        except RuntimeError:
            logger.exception("handler raised")
        finally:
            logger.remove(sink)
        (error,) = GameLog.from_folder(tmp_path).errors()
        assert (error.exception, error.location and error.location.endswith(":outer")) == ("RuntimeError", True)
        assert error.traceback.splitlines()[-1] == "RuntimeError: no plan"

    def test_each_line_is_cut_to_300_characters(self) -> None:
        lines = [*TRACEBACK_OF_THE_ARMY, "ValueError: " + "x" * 1000]
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("my_bot",))
        assert len(error.traceback.splitlines()[-1]) == 300


def frames_raising(*files: str) -> list[str]:
    """An entry whose traceback runs through `files`, the last raising a KeyError."""
    lines = ["2026-12-31 05:12:03.114 | ERROR    | x:y:1 - handler raised", "Traceback (most recent call last):"]
    for number, file in enumerate(files):
        lines += [f'  File "{file}", line {number + 1}, in function_{number}', "    call()"]
    return [*lines, "KeyError: 'scv'"]


class TestWhereAnExceptionWasRaised:
    @pytest.mark.parametrize(
        ("files", "location"),
        [
            pytest.param(
                ["/bot/run.py", "/bot/my_bot/army.py", "/bot/sc2nachos/events/_event_bus.py"],
                "my_bot/army.py:function_1",
                id="the innermost of the bot's own frames",
            ),
            pytest.param(
                ["/bot/run.py", "/bot/sc2nachos/events/_event_bus.py"],
                "sc2nachos/events/_event_bus.py:function_1",
                id="the innermost without one, from the zip's root",
            ),
            pytest.param(
                ["/bot/my_bot/army.py", "/usr/local/lib/python3.12/site-packages/numpy/linalg.py"],
                "my_bot/army.py:function_0",
                id="an own frame before one in site-packages",
            ),
            pytest.param(
                ["/usr/local/lib/python3.12/site-packages/numpy/linalg.py"],
                "numpy/linalg.py:function_0",
                id="from site-packages",
            ),
            pytest.param(
                ["/home/me/my_bot/src/my_bot/army.py"], "my_bot/army.py:function_0", id="the innermost package folder"
            ),
            pytest.param(["/bot/helpers.py"], "helpers.py:function_0", id="a module of its own"),
            pytest.param(
                ["/usr/lib/python3.12/asyncio/runners.py"], "/usr/lib/python3.12/asyncio/runners.py:function_0"
            ),
            pytest.param(
                [
                    "C:\\Users\\me\\MyBot\\src\\my_bot\\army.py",
                    "C:\\Users\\me\\MyBot\\.venv\\Lib\\site-packages\\numpy\\linalg.py",
                ],
                "my_bot/army.py:function_0",
                id="on Windows",
            ),
            pytest.param(
                ["C:\\Users\\me\\MyBot\\.venv\\Lib\\site-packages\\numpy\\linalg.py"],
                "numpy/linalg.py:function_0",
                id="from site-packages on Windows",
            ),
        ],
    )
    def test_its_location_is_the_innermost_of_the_bot_s_frames_else_the_innermost(
        self, files: list[str], location: str
    ) -> None:
        lines = frames_raising(*files)
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("my_bot", "helpers"))
        assert error.location == location

    @pytest.mark.parametrize(
        "dependency",
        ["/usr/local/lib/python3.12/site-packages/torch/utils/data.py", "/bot/torch/utils/data.py"],
    )
    def test_a_dependency_s_folder_named_as_an_own_package_is_not_the_bot_s(self, dependency: str) -> None:
        lines = frames_raising("/bot/utils/army.py", dependency)
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("utils",))
        assert error.location == "utils/army.py:function_0"

    def test_a_package_named_bot_is_told_from_the_zip_s_root(self) -> None:
        lines = frames_raising("/bot/bot/army.py", "/bot/sc2nachos/events/_event_bus.py")
        error = LoggedError.from_entry("ERROR", "handler raised", lines, own_packages=("bot",))
        assert error.location == "bot/army.py:function_0"


class TestTellingACrashFromAnError:
    # AI Arena can record a game the bot's process left by crashing as lost by the game's rules, or give no cause.
    @pytest.mark.parametrize("cause", ["crash", "game_rules", None])
    def test_a_game_lost_with_the_exception_that_ended_it_is_a_crash(self, cause: str | None) -> None:
        failures = ladder_game(HANDLER_ERROR, ENDED_THE_GAME, cause=cause).failures()
        assert [(failure.kind, failure.signature) for failure in failures] == [
            (FailureKind.CRASH, "ValueError in my_bot/army.py:_draw_circle"),
            (FailureKind.ERROR, "KeyError in my_bot/army.py:_draw_circle"),
        ]

    def test_an_error_of_the_crash_s_signature_is_the_crash(self) -> None:
        handler_error = log_entry("ERROR", "attack_on_turn raised on TurnEvent", raised="ValueError")
        (failure,) = ladder_game(handler_error, ENDED_THE_GAME).failures()
        assert failure.kind is FailureKind.CRASH
        assert failure.error is not None and failure.error.level == "CRITICAL"

    @pytest.mark.parametrize("result", ["win", "tie"])
    def test_the_exception_that_ended_a_game_already_decided_is_an_error(self, result: str) -> None:
        (failure,) = ladder_game(ENDED_THE_GAME, result=result).failures()
        assert (failure.kind, failure.signature) == (FailureKind.ERROR, "ValueError in my_bot/army.py:_draw_circle")

    def test_a_lost_game_whose_errors_did_not_end_it_is_no_crash(self) -> None:
        (failure,) = ladder_game(HANDLER_ERROR).failures()
        assert failure.kind is FailureKind.ERROR

    def test_a_crash_that_left_no_error_is_reported(self) -> None:
        (failure,) = ladder_game(cause="crash").failures()
        assert (failure.kind, failure.signature, failure.error) == (
            FailureKind.CRASH,
            "crash with no error in the log",
            None,
        )

    def test_a_timeout_is_never_blamed_on_an_exception(self) -> None:
        failures = ladder_game(ENDED_THE_GAME, cause="timeout").failures()
        assert [(failure.kind, failure.signature) for failure in failures] == [
            (FailureKind.CRASH, "timeout with no error in the log"),
            (FailureKind.ERROR, "ValueError in my_bot/army.py:_draw_circle"),
        ]

    @pytest.mark.parametrize(("result", "cause"), [("win", "crash"), (None, "initialization_failure")])
    def test_only_a_lost_game_is_a_crash(self, result: str | None, cause: str) -> None:
        failures = ladder_game(HANDLER_ERROR, result=result, cause=cause).failures()
        assert [failure.kind for failure in failures] == [FailureKind.ERROR]

    def test_its_row_gives_the_version_and_the_cause_where_the_game_s_rules_did_not_decide_it(self) -> None:
        assert ladder_game(cause="crash").row == GameRow(
            5030848, "2026-12-29 21:44", "1.4.0", "PylonAIE_v4", "Opponent", "loss (crash)"
        )
        assert ladder_game(cause="race_mismatch").row.result == "loss (race mismatch)"
        assert ladder_game(cause="game_rules").row.result == "loss"
        assert ladder_game(result=None, cause=None).row.result == "none"


BOT = LadderBot("MyBot", 961)


def game_row(match: int, *, version: str | None = "1.4.0") -> GameRow:
    return GameRow(match, "2026-12-29 21:44", version, "PylonAIE_v4", "Opponent", "loss (crash)")


def crash_failures(*games: GameRow) -> list[Failure]:
    (error,) = GameLog.from_texts([ENDED_THE_GAME]).errors()
    return [Failure(FailureKind.CRASH, "ValueError in my_bot/army.py:_draw_circle", game, error) for game in games]


def issue_update(*games: GameRow, issue: dict[str, Any] | None = None, first_match: int = 5) -> IssueUpdate:
    update = IssueUpdate.for_failures(crash_failures(*games), issue, first_match=first_match, bot=BOT)
    assert update is not None
    return update


def record_of(body: str) -> IssueRecord:
    record = IssueRecord.from_issue_body(body)
    assert record is not None
    return record


def issue_on_github(body: str, *, state: str = "open", reason: str | None = None) -> dict[str, Any]:
    return {"number": 7, "body": body, "state": state, "state_reason": reason}


class TestKeepingTheIssue:
    def test_a_new_failure_opens_an_issue_that_records_its_games(self) -> None:
        update = issue_update(game_row(5), game_row(6))
        assert (update.number, update.kind.label) == (None, "ladder-crash")
        assert update.title == "Ladder crash: ValueError in my_bot/army.py:_draw_circle"
        assert record_of(update.body) == IssueRecord(
            "ValueError in my_bot/army.py:_draw_circle", 2, ("1.4.0",), (5, 6), (game_row(6), game_row(5))
        )
        assert "in **2** games of [MyBot](https://aiarena.net/bots/961/) on AI Arena, in 1.4.0." in update.body
        assert "### Traceback from match 6" in update.body

    def test_games_counted_already_are_not_counted_again(self) -> None:
        opened = issue_on_github(issue_update(game_row(5), game_row(6)).body)
        assert IssueUpdate.for_failures(crash_failures(game_row(6)), opened, first_match=6, bot=BOT) is None
        again = issue_update(game_row(6), game_row(8), issue=opened, first_match=6)
        assert (again.number, again.new_games) == (7, (game_row(8),))
        assert again.comment is not None and again.comment.startswith("1 more game:")
        # 5 is below the check's first match, so it cannot come up again.
        assert (record_of(again.body).games, record_of(again.body).recent) == (3, (6, 8))

    def test_a_fixed_issue_reopens_when_a_newer_version_hits_it(self) -> None:
        fixed = issue_on_github(issue_update(game_row(5)).body, state="closed", reason="completed")
        update = issue_update(game_row(9, version="1.4.1"), issue=fixed)
        assert update.reopen
        assert update.comment is not None and update.comment.startswith("Seen again in 1.4.1, after this was closed")
        assert record_of(update.body).versions == ("1.4.0", "1.4.1")

    @pytest.mark.parametrize("version", ["1.4.0", "1.3.9", None])
    def test_a_fixed_issue_stays_closed_while_an_older_version_still_plays(self, version: str | None) -> None:
        fixed = issue_on_github(issue_update(game_row(5)).body, state="closed", reason="completed")
        update = issue_update(game_row(9, version=version), issue=fixed)
        assert (update.reopen, update.comment) == (False, None)
        assert record_of(update.body).games == 2

    def test_an_issue_closed_as_not_planned_is_never_reopened(self) -> None:
        dismissed = issue_on_github(issue_update(game_row(5)).body, state="closed", reason="not_planned")
        update = issue_update(game_row(9, version="2.0.0"), issue=dismissed)
        assert (update.reopen, update.comment, update.action) == (
            False,
            None,
            "quietly update #7, 'Ladder crash: ValueError in my_bot/army.py:_draw_circle', with 1 game new to it",
        )

    def test_the_record_keeps_an_error_s_text_from_closing_its_comment(self) -> None:
        row = GameRow(5, "2026-12-29 21:44", "1.4.0", "PylonAIE_v4", "Bot --> Two", "loss")
        update = issue_update(row)
        assert update.body.count("-->") == 2
        assert record_of(update.body).latest[0].opponent == "Bot --> Two"

    def test_a_long_signature_gives_a_title_github_takes_and_is_recorded_whole(self) -> None:
        signature = "No placement for " + "x" * 300
        (error,) = GameLog.from_texts([log_entry("ERROR", signature)]).errors()
        failure = Failure(FailureKind.ERROR, error.signature, game_row(5), error)
        update = IssueUpdate.for_failures([failure], None, first_match=5, bot=BOT)
        assert update is not None and len(update.title) == 256 and update.title.endswith("x…")
        assert record_of(update.body).signature == signature

    def test_a_pipe_in_a_table_s_cell_is_escaped(self) -> None:
        row = GameRow(5, "2026-12-29 21:44", "1.4.0", "PylonAIE_v4", "Bot|Two", "loss")
        assert row.to_table_row().endswith("| PylonAIE_v4 | Bot\\|Two | loss |")

    def test_a_crash_with_no_error_says_its_cause_in_words(self) -> None:
        (failure,) = ladder_game(cause="race_mismatch").failures()
        update = IssueUpdate.for_failures([failure], None, first_match=5, bot=BOT)
        assert update is not None and "MyBot lost by race mismatch, and its log has no error" in update.body

    def test_an_edited_record_is_read_as_none(self) -> None:
        assert IssueRecord.from_issue_body('<!-- ladder-check {"signature": "x"} -->') is None
        assert IssueRecord.from_issue_body("no record") is None


@dataclass
class MadeUpGitHub:
    """GitHub's REST API for one repository, answering what `urlopen` sends with what it was set up to answer."""

    issues: list[dict[str, Any]] = field(default_factory=list)
    labels: set[str] = field(default_factory=set)
    requests: list[tuple[str, str, Any]] = field(default_factory=list)
    issues_per_page: int = 100
    next_page_host: str = "https://api.github.com"

    def urlopen(self, request: urllib.request.Request, timeout: float) -> "MadeUpResponse":
        method, url = request.get_method(), request.full_url
        payload = json.loads(request.data) if isinstance(request.data, bytes) else None
        self.requests.append((method, url, payload))
        assert request.get_header("Authorization") == "Bearer the-token"
        path = url.removeprefix("https://api.github.com/repos/maxnus/MyBot")
        answer, link = self._answer(method, path, payload)
        headers = Message()
        if link is not None:
            headers["Link"] = link
        return MadeUpResponse(json.dumps(answer).encode(), headers)

    def _answer(self, method: str, path: str, payload: Any) -> tuple[Any, str | None]:
        if method == "POST" and path == "/labels":
            if payload["name"] in self.labels:
                raise urllib.error.HTTPError(path, 422, "Unprocessable Entity", Message(), None)
            self.labels.add(payload["name"])
            return payload, None
        if method == "GET" and path.startswith("/issues?"):
            return self._page_of_issues(path)
        if method == "POST" and path == "/issues":
            if len(payload["title"]) > 256:
                raise refused_by_github(path, "title", "title is too long (maximum is 256 characters)")
            self.issues.append({"number": 100 + len(self.issues), "state": "open", "state_reason": None, **payload})
            return self.issues[-1], None
        number = int(path.split("/")[2])
        (issue,) = [issue for issue in self.issues if issue["number"] == number]
        if method == "PATCH":
            issue.update(payload)
        return issue, None

    def _page_of_issues(self, path: str) -> tuple[Any, str | None]:
        label = path.split("labels=")[1].split("&")[0]
        page = int(path.split("page=")[1].split("&")[0]) if "&page=" in path else 1
        labeled = [issue for issue in self.issues if label in issue.get("labels", [])]
        start = (page - 1) * self.issues_per_page
        link = None
        if start + self.issues_per_page < len(labeled):
            next_url = f"{self.next_page_host}/repos/maxnus/MyBot/issues?labels={label}&page={page + 1}"
            link = f'<{next_url}>; rel="next", <https://api.github.com/x>; rel="last"'
        return labeled[start : start + self.issues_per_page], link


def refused_by_github(path: str, field_name: str, reason: str) -> urllib.error.HTTPError:
    """The error `urlopen` raises for a request GitHub refuses as invalid, with the answer GitHub gives."""
    errors = [{"resource": "Issue", "code": "custom", "field": field_name, "message": reason}]
    answer = io.BytesIO(json.dumps({"message": "Validation Failed", "errors": errors}).encode())
    return urllib.error.HTTPError(f"https://api.github.com{path}", 422, "Unprocessable Entity", Message(), answer)


@dataclass
class MadeUpResponse:
    body: bytes
    headers: Message

    def __enter__(self) -> "MadeUpResponse":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self) -> bytes:
        return self.body


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Iterator[MadeUpGitHub]:
    made_up = MadeUpGitHub()
    monkeypatch.setattr(urllib.request, "urlopen", made_up.urlopen)
    monkeypatch.setenv("GITHUB_TOKEN", "the-token")
    yield made_up


class TestGitHubIssues:
    def test_every_page_of_issues_is_listed_but_pull_requests(self, github: MadeUpGitHub) -> None:
        github.issues = [{"number": n, "labels": ["ladder-crash"]} for n in range(5)]
        github.issues.append({"number": 5, "labels": ["ladder-crash"], "pull_request": {}})
        github.issues_per_page = 2
        listed = GitHubIssues("maxnus/MyBot", "the-token").with_label("ladder-crash")
        assert [issue["number"] for issue in listed] == [0, 1, 2, 3, 4]

    def test_a_next_page_off_github_s_api_is_not_followed_with_the_token(self, github: MadeUpGitHub) -> None:
        github.issues = [{"number": n, "labels": ["ladder-crash"]} for n in range(3)]
        github.issues_per_page = 2
        github.next_page_host = "https://example.com"
        listed = GitHubIssues("maxnus/MyBot", "the-token").with_label("ladder-crash")
        assert ([issue["number"] for issue in listed], len(github.requests)) == ([0, 1], 1)

    def test_a_request_github_refuses_is_told_with_github_s_reason(self) -> None:
        refused = refused_by_github("/repos/maxnus/MyBot/issues", "title", "title is too long")
        assert error_text(refused) == (
            "GitHub refused https://api.github.com/repos/maxnus/MyBot/issues with 422, Validation Failed: "
            '[{"resource": "Issue", "code": "custom", "field": "title", "message": "title is too long"}]'
        )

    def test_a_label_the_repository_has_is_kept(self, github: MadeUpGitHub) -> None:
        github.labels = {"ladder-crash"}
        GitHubIssues("maxnus/MyBot", "the-token").ensure_label("ladder-crash", color="b60205", description="x")


def write_games(folder: Path, games: list[dict[str, Any]]) -> None:
    """`games.json` as `aiarena-api bot-games` writes it, for bot 961."""
    since = (datetime.now(UTC) - timedelta(hours=26)).isoformat()
    listing = {"bot": 961, "since": since, "games": games}
    (folder / "games.json").write_text(json.dumps(listing), encoding="utf-8")


def listed_game(match: int, *, cause: str = "crash", log: bool = True) -> dict[str, Any]:
    return {
        "match": match,
        "participation": match * 10,
        "finished": "2026-12-29T21:44:10.123456Z",
        "map": "PylonAIE_v4",
        "opponent": "Opponent",
        "result": "loss",
        "result_cause": cause,
        "game_steps": 9000,
        "log": str(match) if log else None,
    }


class TestTheCommandLine:
    @pytest.fixture
    def games(self, play_ladder_game: Callable[..., None], tmp_path: Path) -> Path:
        """A crash in a game and a handler's error in it and the next, logged as on the ladder."""
        folder = tmp_path / "games"
        play_ladder_game(folder / "5030848" / "stderr.log", crashes=True)
        play_ladder_game(folder / "5030851" / "stderr.log")
        write_games(folder, [listed_game(5030848), listed_game(5030851, cause="game_rules")])
        return folder

    def test_with_no_repository_it_prints_what_it_found(self, games: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", str(games)]) == 0
        printed = capsys.readouterr().out
        assert "2 games of MyBot finished since" in printed and "with 2 distinct failures" in printed
        assert "  crash: ValueError in my_bot/army.py:_draw_circle, in 1 of them: 5030848" in printed
        assert "  error: ValueError in my_bot/army.py:_draw_circle, in 1 of them: 5030851" in printed

    def test_it_opens_an_issue_for_each_failure_and_labels_them(self, games: Path, github: MadeUpGitHub) -> None:
        assert main(["check", str(games), "--repository", "maxnus/MyBot"]) == 0
        assert github.labels == {"ladder-crash", "ladder-error"}
        assert [(issue["title"], issue["labels"]) for issue in github.issues] == [
            ("Ladder crash: ValueError in my_bot/army.py:_draw_circle", ["ladder-crash"]),
            ("Ladder error: ValueError in my_bot/army.py:_draw_circle", ["ladder-error"]),
        ]

    def test_run_again_it_finds_the_issues_and_counts_no_game_twice(self, games: Path, github: MadeUpGitHub) -> None:
        main(["check", str(games), "--repository", "maxnus/MyBot"])
        bodies = [issue["body"] for issue in github.issues]
        assert main(["check", str(games), "--repository", "maxnus/MyBot"]) == 0
        assert [issue["body"] for issue in github.issues] == bodies

    def test_a_dry_run_changes_nothing(
        self, games: Path, github: MadeUpGitHub, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["check", str(games), "--repository", "maxnus/MyBot", "--dry-run"]) == 0
        assert [method for method, _, _ in github.requests] == ["GET", "GET"]
        assert "would open a new issue, 'Ladder crash: ValueError in my_bot/army.py:_draw_circle', for 1 game" in (
            capsys.readouterr().out
        )

    def test_as_a_workflow_step_it_keeps_the_workflow_s_issues_and_writes_the_summary(
        self, games: Path, github: MadeUpGitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        summary = tmp_path / "summary.md"
        monkeypatch.setenv("GITHUB_REPOSITORY", "maxnus/MyBot")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        assert main(["check", str(games), "--github"]) == 0
        written = summary.read_text(encoding="utf-8")
        assert written.startswith("Checked **2** games of [MyBot](https://aiarena.net/bots/961/) that finished since")
        assert "| crash | `ValueError in my_bot/army.py:_draw_circle` | 1 |" in written
        assert "- open a new issue, 'Ladder error: ValueError in my_bot/army.py:_draw_circle', for 1 game" in written

    def test_an_error_too_long_for_github_s_title_opens_its_issue(
        self, tmp_path: Path, github: MadeUpGitHub, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "5030848").mkdir()
        long_error = log_entry("ERROR", "[1344|01:00][army|attack] No placement for " + "x" * 300)
        (tmp_path / "5030848" / "stderr.log").write_text(ZIP_LINE + long_error, encoding="utf-8")
        write_games(tmp_path, [listed_game(5030848, cause="game_rules")])
        summary = tmp_path / "summary.md"
        monkeypatch.setenv("GITHUB_REPOSITORY", "maxnus/MyBot")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        assert main(["check", str(tmp_path), "--github"]) == 0
        (opened,) = github.issues
        assert opened["title"].startswith("Ladder error: [N|N:N][army|attack] No placement for xxx")
        assert "| error | `[N\\|N:N][army\\|attack] No placement for xxx" in summary.read_text(encoding="utf-8")

    def test_a_folder_without_its_games_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", str(tmp_path)]) == 1
        assert "holds no games.json, as aiarena-api bot-games writes it" in capsys.readouterr().err

    def test_as_a_workflow_step_outside_github_actions_it_says_why_and_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        write_games(tmp_path, [])
        assert main(["check", str(tmp_path), "--github"]) == 1
        assert capsys.readouterr().out.startswith("::error::--github reads GITHUB_REPOSITORY")

    def test_no_games_and_a_game_without_its_log_are_checked_too(
        self, tmp_path: Path, github: MadeUpGitHub, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_games(tmp_path, [listed_game(5030848, log=False)])
        assert main(["check", str(tmp_path), "--repository", "maxnus/MyBot"]) == 0
        (opened,) = github.issues
        assert opened["title"] == "Ladder crash: crash with no error in the log"
        assert "bot 961 lost by crash, and its log has no error to explain it." in opened["body"]


@pytest.mark.integration
def test_in_two_real_ladder_games_it_finds_a_handler_s_error_and_a_crash(
    my_bot_army: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Run with `pytest -m integration`. Plays two games joined as a ladder's bot joins, logged to a file as a bot that
    keeps loguru's own handler logs on the ladder: in the first, a handler's exception is caught and logged on each of
    three turns before the bot leaves; in the second, a handler's exception ends the game."""
    try:
        game_map = MapFile.find("PylonAIE_v4")
    except MapNotFoundError as missing:
        pytest.skip(str(missing))
    folder = tmp_path / "games"
    for match, ends_the_game in ((5030848, False), (5030851, True)):
        api = Api()

        @api.on(TurnEvent, catch_exceptions=not ends_the_game)
        def attack(_: TurnEvent) -> None:
            my_bot_army.attack(0)

        @api.on(TurnEvent)
        def leave(_: TurnEvent, api: Api = api) -> None:
            if api.step >= 16:
                api.leave_game()

        port = free_port()
        with GameProcess.launch(port=port, window=(640, 480)) as game:
            # The ladder creates the match and disconnects; the client serves one connection at a time.
            with closing(Client(WebSocketTransport.connect(game.url))) as ladder:
                ladder.create_game(game_map.path, [Participant(), Computer(Race.ZERG, Difficulty.VERY_EASY)])
            log_file = folder / str(match) / "stderr.log"
            log_file.parent.mkdir(parents=True)
            sink = logger.add(log_file, format=LOGURU_DEFAULT_FORMAT, colorize=False, backtrace=True, diagnose=True)
            try:
                run_from_command_line(api, ["--GamePort", str(port)], race=Race.TERRAN, steps_per_turn=8)
                assert not ends_the_game
            except ValueError:
                assert ends_the_game
            finally:
                logger.remove(sink)
    write_games(folder, [listed_game(5030848, cause="game_rules"), listed_game(5030851, cause="crash")])

    assert main(["check", str(folder)]) == 0

    printed = capsys.readouterr().out
    assert "2 games of MyBot finished since" in printed
    assert "  crash: ValueError in my_bot/army.py:_draw_circle, in 1 of them: 5030851" in printed
    assert "  error: ValueError in my_bot/army.py:_draw_circle, in 1 of them: 5030848" in printed
    assert len(GameLog.from_folder(folder / "5030848").errors()) == 3
