import json
import sys
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NoReturn

import pytest
from loguru import logger
from s2clientprotocol import sc2api_pb2

from sc2nachos import (
    AIBuild,
    Api,
    Computer,
    Difficulty,
    GameTime,
    NoEnemyError,
    Race,
    Result,
    run_from_command_line,
    run_local,
    run_recording,
    run_replay,
)
from sc2nachos.__about__ import __version__
from sc2nachos.events import (
    TurnEvent,
)
from sc2nachos.gamedata._techtree import TECH_TREE
from sc2nachos.ladder_zip._zipped_bot import ZippedBot
from sc2nachos.match import Participant
from sc2nachos.protocol import (
    Client,
    ConnectionClosedError,
    Exchange,
    ProtocolError,
    Recording,
    WebSocketTransport,
)
from sc2nachos.run import GameProcess, Installation, MapFile, MapNotFoundError, _runners, free_port
from sc2nachos.run._command_line_arguments import _CommandLineArguments
from sc2nachos.run._runners import UNCAUGHT_EXCEPTION_MESSAGE
from support import (
    PYLON_CORPUS_GAME,
    ClientStarted,
    last_recorded_step,
    make_response,
    pylon_game_stopped_after,
    write_recording,
)

# A map from the current AIE ladder pool, for the test games.
_LADDER_MAP = "PylonAIE_v4"


@pytest.fixture
def played(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What `run_local` was asked to play, with an installation holding two maps and no game started."""
    for name in ("PylonAIE_v4", "TorchesAIE_v4"):
        (tmp_path / "maps" / "AIE").mkdir(parents=True, exist_ok=True)
        (tmp_path / "maps" / "AIE" / f"{name}.SC2Map").write_bytes(b"")
    monkeypatch.setenv("SC2PATH", str(tmp_path))
    calls: dict[str, Any] = {}

    def run_local(map_file: MapFile, api: Api, opponent: Computer, **kwargs: Any) -> Result:
        calls.update(map_file=map_file, api=api, opponent=opponent, **kwargs)
        return Result.VICTORY

    monkeypatch.setattr(_runners, "run_local", run_local)
    monkeypatch.setattr(Api, "time", property(lambda self: GameTime(seconds=754.3841)))
    monkeypatch.setattr(Api, "enemy", property(lambda self: SimpleNamespace(race=Race.ZERG)))
    return calls


@pytest.fixture
def ladder_played(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What `run_ladder` was asked to play, with no game joined."""
    calls: dict[str, Any] = {}

    def run_ladder(api: Api, **kwargs: Any) -> Result:
        calls.update(api=api, **kwargs)
        return Result.DEFEAT

    monkeypatch.setattr(_runners, "run_ladder", run_ladder)
    monkeypatch.setattr(Api, "time", property(lambda self: GameTime(seconds=61.25)))
    monkeypatch.setattr(Api, "map", property(lambda self: SimpleNamespace(name="Pylon AIE")))
    monkeypatch.setattr(Api, "enemy", property(lambda self: SimpleNamespace(race=Race.PROTOSS)))
    return calls


class TestALadderGame:
    def test_it_joins_with_the_ladders_arguments(self, ladder_played: dict[str, Any], tmp_path: Path) -> None:
        api = Api()
        argv = ["--LadderServer", "10.0.0.7", "--GamePort", "5000", "--StartPort", "5100", "--OpponentId", "5a1f"]
        replay, record = tmp_path / "game.SC2Replay", tmp_path / "game.sc2rec"
        argv += ["--RealTime", "--ReplayFile", str(replay), "--RecordFile", str(record)]
        result = run_from_command_line(api, argv, race=Race.ZERG, name="MyBot", steps_per_turn=2)
        assert result is Result.DEFEAT
        assert ladder_played == {
            "api": api,
            "race": Race.ZERG,
            "name": "MyBot",
            "host": "10.0.0.7",
            "port": 5000,
            "start_port": 5100,
            "enemy_ladder_id": "5a1f",
            "steps_per_turn": 2,
            "realtime": True,
            "record_to": record,
            "save_replay_to": replay,
        }

    def test_against_the_computer_it_has_no_start_port_and_takes_the_computers_arguments_unused(
        self, ladder_played: dict[str, Any], logged: list[str]
    ) -> None:
        computer = ["--ComputerOpponent", "1", "--ComputerRace", "Zerg", "--ComputerDifficulty", "VeryHard"]
        run_from_command_line(Api(), ["--GamePort", "5000", *computer], race=Race.TERRAN)
        assert (ladder_played["host"], ladder_played["start_port"]) == ("127.0.0.1", None)
        assert (ladder_played["enemy_ladder_id"], ladder_played["realtime"]) == (None, False)
        assert not [message for message in logged if "ignores" in message or "left to the bot" in message]

    def test_by_default_it_saves_no_replay_and_records_nothing(self, ladder_played: dict[str, Any]) -> None:
        run_from_command_line(Api(), ["--GamePort", "5000"], race=Race.TERRAN)
        assert (ladder_played["save_replay_to"], ladder_played["record_to"]) == (None, None)

    def test_a_local_games_argument_is_logged_as_ignored(
        self, ladder_played: dict[str, Any], logged: list[str]
    ) -> None:
        argv = ["--GamePort", "5000", "--ComputerBuild", "AIR", "--Map", "Pylon", "--TimeLimit", "0"]
        run_from_command_line(Api(), argv, race=Race.TERRAN)
        assert "A ladder game ignores --ComputerBuild, --Map, --TimeLimit" in logged
        assert ladder_played

    def test_the_result_file_names_the_map_as_the_game_does(
        self, ladder_played: dict[str, Any], tmp_path: Path
    ) -> None:
        result_file = tmp_path / "result.json"
        run_from_command_line(Api(), ["--GamePort", "5000", "--ResultFile", str(result_file)], race=Race.TERRAN)
        assert json.loads(result_file.read_text(encoding="utf-8")) == {
            "result": "DEFEAT",
            "map": "Pylon AIE",
            "game_time": 61.25,
            "opponent_actual_race": "PROTOSS",
        }


class TestTheLadderClosingTheConnection:
    @staticmethod
    def _closed_by_the_ladder(monkeypatch: pytest.MonkeyPatch) -> None:
        def run_ladder(api: Api, **kwargs: Any) -> Result:
            raise ConnectionClosedError("the connection to the game closed")

        monkeypatch.setattr(_runners, "run_ladder", run_ladder)

    def test_ends_a_ladder_game_undecided_with_a_warning(
        self, ladder_played: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, logged: list[str]
    ) -> None:
        self._closed_by_the_ladder(monkeypatch)
        result_file = tmp_path / "result.json"
        argv = ["--GamePort", "5000", "--ResultFile", str(result_file)]
        assert run_from_command_line(Api(), argv, race=Race.TERRAN) is Result.UNDECIDED
        assert any(message.startswith("The ladder closed the connection") for message in logged)
        written = json.loads(result_file.read_text(encoding="utf-8"))
        assert (written["result"], written["map"]) == ("UNDECIDED", "Pylon AIE")

    def test_before_the_game_began_leaves_the_map_unknown(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        self._closed_by_the_ladder(monkeypatch)
        result_file = tmp_path / "result.json"
        argv = ["--GamePort", "5000", "--ResultFile", str(result_file)]
        assert run_from_command_line(Api(), argv, race=Race.TERRAN) is Result.UNDECIDED
        assert json.loads(result_file.read_text(encoding="utf-8")) == {
            "result": "UNDECIDED",
            "map": None,
            "game_time": None,
            "opponent_actual_race": None,
        }

    def test_in_a_local_game_is_raised(self, played: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
        def run_local(*args: Any, **kwargs: Any) -> Result:
            raise ConnectionClosedError("the connection to the game closed")

        monkeypatch.setattr(_runners, "run_local", run_local)
        with pytest.raises(ConnectionClosedError):
            run_from_command_line(Api(), [], race=Race.TERRAN)


class TestWhatTheLogTellsTheLadderCheck:
    def test_a_ladder_game_logs_the_bot_its_zip_records_beside_the_script(
        self, ladder_played: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, logged: list[str]
    ) -> None:
        zipped_bot = ZippedBot("MyBot", "1.4.0", ("my_bot",))
        (tmp_path / "ladder_zip.json").write_text(zipped_bot.to_json(), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", [str(tmp_path / "run.py"), "--GamePort", "5000"])
        run_from_command_line(Api(), race=Race.TERRAN)
        assert zipped_bot.log_message(__version__) in logged

    def test_a_ladder_game_from_a_zip_without_the_bot_s_record_says_so(
        self, ladder_played: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, logged: list[str]
    ) -> None:
        monkeypatch.setattr(sys, "argv", [str(tmp_path / "run.py")])
        run_from_command_line(Api(), ["--GamePort", "5000"], race=Race.TERRAN)
        assert f"Ladder zip: {tmp_path} has no ladder_zip.json, sc2nachos {__version__}" in logged

    def test_an_unreadable_record_is_warned_of_and_the_game_played(
        self, ladder_played: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, logged: list[str]
    ) -> None:
        (tmp_path / "ladder_zip.json").write_text("{", encoding="utf-8")
        monkeypatch.setattr(sys, "argv", [str(tmp_path / "run.py")])
        assert run_from_command_line(Api(), ["--GamePort", "5000"], race=Race.TERRAN) is Result.DEFEAT
        assert any(message.startswith("The ladder zip's ladder_zip.json is unreadable") for message in logged)

    def test_a_local_game_logs_no_ladder_zip(self, played: dict[str, Any], logged: list[str]) -> None:
        run_from_command_line(Api(), [], race=Race.TERRAN)
        assert not [message for message in logged if message.startswith("Ladder zip")]

    def test_an_exception_out_of_the_game_is_logged_at_critical_with_its_traceback_and_raised(
        self, played: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def run_local(*args: Any, **kwargs: Any) -> Result:
            raise ValueError("a circle must have a positive radius")

        monkeypatch.setattr(_runners, "run_local", run_local)
        critical: list[str] = []
        sink = logger.add(critical.append, level="CRITICAL", format="{message}")
        try:
            with pytest.raises(ValueError, match="positive radius"):
                run_from_command_line(Api(), [], race=Race.TERRAN)
        finally:
            logger.remove(sink)
        (entry,) = critical
        assert entry.startswith(f"{UNCAUGHT_EXCEPTION_MESSAGE}\nTraceback (most recent call last):")
        assert "ValueError: a circle must have a positive radius" in entry


def test_a_local_game_has_no_ladders_game_port() -> None:
    with pytest.raises(ValueError, match="a local game has no ladder's game port"):
        _ = _CommandLineArguments([]).game_port


def test_a_ladder_games_argument_in_a_local_game_is_logged_as_ignored(
    played: dict[str, Any], logged: list[str]
) -> None:
    run_from_command_line(Api(), ["--OpponentId", "5a1f", "--StartPort", "5100"], race=Race.TERRAN)
    assert "A local game ignores --StartPort, --OpponentId" in logged
    assert played


def test_an_argument_nachos_does_not_read_is_left_for_the_bot(played: dict[str, Any], logged: list[str]) -> None:
    run_from_command_line(Api(), ["--build", "bio", "--debug", "--Map", "PylonAIE_v4"], race=Race.TERRAN)
    assert "Not NachOS's arguments, left to the bot: --build bio --debug" in logged
    assert played["map_file"].name == "PylonAIE_v4"


def test_a_bots_argument_that_begins_like_one_of_nachoss_is_left_for_the_bot(
    played: dict[str, Any], logged: list[str]
) -> None:
    run_from_command_line(Api(), ["--Replay", "x.txt", "--Real", "--Computer", "abc"], race=Race.TERRAN)
    assert "Not NachOS's arguments, left to the bot: --Replay x.txt --Real --Computer abc" in logged
    assert (played["save_replay_to"], played["realtime"], played["opponent"]) == (None, False, Computer())


def test_a_local_game_takes_the_turn_length_realtime_and_the_replay_and_record_files(
    played: dict[str, Any], tmp_path: Path
) -> None:
    replay, record = tmp_path / "game.SC2Replay", tmp_path / "game.sc2rec"
    argv = ["--RealTime", "--ReplayFile", str(replay), "--RecordFile", str(record)]
    run_from_command_line(Api(), argv, race=Race.TERRAN, steps_per_turn=4)
    assert (played["steps_per_turn"], played["realtime"]) == (4, True)
    assert (played["save_replay_to"], played["record_to"]) == (replay, record)


def test_by_default_a_local_game_is_stepped_saves_no_replay_and_records_nothing(played: dict[str, Any]) -> None:
    run_from_command_line(Api(), [], race=Race.TERRAN)
    assert (played["steps_per_turn"], played["realtime"]) == (1, False)
    assert (played["save_replay_to"], played["record_to"]) == (None, None)


def test_the_arguments_are_the_enums_member_names(played: dict[str, Any]) -> None:
    api = Api()
    args = ["--ComputerRace", "ZERG", "--ComputerDifficulty", "VERY_EASY", "--ComputerBuild", "RUSH"]
    argv = [*args, "--Map", "TorchesAIE_v4", "--TimeLimit", "0"]
    result = run_from_command_line(api, argv, race=Race.TERRAN, name="MyBot")
    assert result is Result.VICTORY
    assert played["opponent"] == Computer(Race.ZERG, Difficulty.VERY_EASY, AIBuild.RUSH)
    assert played["map_file"].name == "TorchesAIE_v4"
    assert played["time_limit"] == GameTime(steps=0)
    assert (played["api"], played["race"], played["name"]) == (api, Race.TERRAN, "MyBot")


def test_without_a_map_one_of_the_installations_is_picked(played: dict[str, Any]) -> None:
    run_from_command_line(Api(), [], race=Race.TERRAN)
    assert played["map_file"].name in {"PylonAIE_v4", "TorchesAIE_v4"}
    assert played["time_limit"] is None
    assert played["opponent"] == Computer(Race.RANDOM, Difficulty.VERY_HARD, AIBuild.RANDOM)


def test_the_result_file_is_what_the_match_workflow_reads(played: dict[str, Any], tmp_path: Path) -> None:
    result_file = tmp_path / "result.json"
    run_from_command_line(Api(), ["--Map", "PylonAIE_v4", "--ResultFile", str(result_file)], race=Race.TERRAN)
    assert json.loads(result_file.read_text(encoding="utf-8")) == {
        "result": "VICTORY",
        "map": "PylonAIE_v4",
        "game_time": 754.384,
        "opponent_actual_race": "ZERG",
    }


def _raise_no_enemy(api: Api) -> NoReturn:
    """`Api.enemy` in a game with no other player."""
    raise NoEnemyError("this game has no other player")


@pytest.mark.parametrize(
    "enemy",
    [property(lambda api: SimpleNamespace(race=None)), property(_raise_no_enemy)],
    ids=["a race never known", "no enemy"],
)
def test_the_result_file_reads_an_opponents_race_not_known_as_null(
    played: dict[str, Any], enemy: property, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Api, "enemy", enemy)
    result_file = tmp_path / "result.json"
    run_from_command_line(Api(), ["--ResultFile", str(result_file)], race=Race.TERRAN)
    assert json.loads(result_file.read_text(encoding="utf-8"))["opponent_actual_race"] is None


@pytest.mark.parametrize(
    "argv",
    [["--ComputerDifficulty", "VeryEasy"], ["--ComputerRace", "NONE"], ["--ComputerBuild", "Rush"]],
    ids=["the ladder's difficulty", "no race", "the ladder's build"],
)
def test_in_a_local_game_a_name_that_is_no_member_is_refused(
    played: dict[str, Any], argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        run_from_command_line(Api(), argv, race=Race.TERRAN)
    assert f"argument {argv[0]}: invalid choice: {argv[1]!r}" in capsys.readouterr().err
    assert not played


def test_an_installation_without_maps_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SC2PATH", str(tmp_path))
    (tmp_path / "Maps").mkdir()
    assert Installation.find().maps == tmp_path / "Maps"
    with pytest.raises(MapNotFoundError, match="no maps"):
        run_from_command_line(Api(), [], race=Race.TERRAN)


@pytest.mark.parametrize(
    "run",
    [
        lambda limit: run_local("PylonAIE_v4", Api(), race=Race.TERRAN, time_limit=limit),
        lambda limit: run_replay("no such replay.SC2Replay", Api(), player_id=1, time_limit=limit),
        lambda limit: run_recording("no such recording.sc2rec", Api(), time_limit=limit),
    ],
    ids=["run_local", "run_replay", "run_recording"],
)
def test_a_time_limit_in_plain_seconds_is_refused_before_anything_starts(run: Callable[[Any], Result]) -> None:
    """Before looking for StarCraft II, which this test run has none of, or opening the file."""
    with pytest.raises(TypeError, match="time_limit is a GameTime"):
        run(600)


def _pylon_game_rewritten(*, created: bool, stepped: bool) -> Iterator[Exchange]:
    """The exchanges of the corpus game on Pylon as a recording of it holds them if it was `created` or only joined,
    and `stepped` or played in real time."""
    for exchange in Recording(PYLON_CORPUS_GAME):
        asked_kind = exchange.request.WhichOneof("request")
        if (asked_kind == "create_game" and not created) or (asked_kind == "step" and not stepped):
            continue
        if asked_kind == "create_game":
            exchange.request.create_game.realtime = not stepped
        yield exchange


def _pylon_game_left_after(observations: int) -> Iterator[Exchange]:
    """The exchanges of the corpus game on Pylon as a recording of it holds them if the bot left after `observations`,
    saving the replay first."""
    for exchange in pylon_game_stopped_after(observations):
        if exchange.request.HasField("leave_game"):
            replay = sc2api_pb2.ResponseSaveReplay(data=b"the replay recorded")
            yield Exchange(
                sc2api_pb2.Request(save_replay=sc2api_pb2.RequestSaveReplay()), make_response(save_replay=replay)
            )
        if not exchange.request.HasField("quit"):
            yield exchange


def _api_leaving_at(step: int) -> Api:
    """An api that leaves its game on its first turn at or after `step`."""
    api = Api()

    @api.on(TurnEvent)
    def leave(_: TurnEvent) -> None:
        if api.step >= step:
            api.leave_game()

    return api


class TestPlayingARecording:
    def test_by_default_a_bot_that_asks_what_the_recording_was_not_asked_raises(self) -> None:
        api = Api()

        @api.on(TurnEvent)
        def greet(_: TurnEvent) -> None:
            api.chat("hello")

        with pytest.raises(ProtocolError, match="was asked for action"):
            run_recording(PYLON_CORPUS_GAME, api)

    def test_by_default_a_handlers_exception_raises_out_as_it_is(self) -> None:
        api = Api()

        @api.on(TurnEvent)
        def crash(_: TurnEvent) -> None:
            if api.step >= 160:
                raise RuntimeError("the crash being reproduced")

        with pytest.raises(RuntimeError, match="the crash being reproduced"):
            run_recording(PYLON_CORPUS_GAME, api)

    def test_by_default_the_enemys_ladder_id_is_the_one_given(self) -> None:
        api = Api()
        ladder_ids: set[str | None] = set()

        @api.on(TurnEvent)
        def read(_: TurnEvent) -> None:
            ladder_ids.add(api.enemy.ladder_id)

        run_recording(PYLON_CORPUS_GAME, api, enemy_ladder_id="5a1f")
        assert ladder_ids == {"5a1f"}

    def test_a_permissive_bot_that_leaves_is_defeated_where_it_left(self) -> None:
        api = Api()
        left_at: list[int] = []

        @api.on(TurnEvent)
        def leave(_: TurnEvent) -> None:
            if api.step >= 160 and not left_at:
                left_at.append(api.step)
                api.leave_game()

        assert run_recording(str(PYLON_CORPUS_GAME), api, permissive=True) is Result.DEFEAT
        assert [api.step] == left_at

    @pytest.mark.parametrize("permissive", [False, True], ids=["strict", "permissive"])
    def test_at_the_time_limit_it_is_a_tie(self, permissive: bool) -> None:
        api = Api()
        assert (
            run_recording(PYLON_CORPUS_GAME, api, permissive=permissive, time_limit=GameTime(seconds=60)) is Result.TIE
        )
        assert GameTime(seconds=60) <= api.time < GameTime(seconds=61)

    def test_by_default_a_recording_that_stops_before_the_games_end_needs_its_time_limit(self, tmp_path: Path) -> None:
        stopped = write_recording(tmp_path / "stopped.sc2rec", pylon_game_stopped_after(100))
        last_step = last_recorded_step(stopped)
        with pytest.raises(ProtocolError, match="answers leave_game next, and was asked for step"):
            run_recording(stopped, Api())
        api = Api()
        assert run_recording(stopped, api, time_limit=GameTime(steps=last_step)) is Result.TIE
        assert api.step == last_step

    def test_by_default_a_bot_that_left_after_saving_its_replay_needs_where_to_save_it(self, tmp_path: Path) -> None:
        left = write_recording(tmp_path / "left.sc2rec", _pylon_game_left_after(100))
        last_step = last_recorded_step(left)
        with pytest.raises(ProtocolError, match="answers save_replay next, and was asked for leave_game"):
            run_recording(left, _api_leaving_at(last_step))
        replay = tmp_path / "game.SC2Replay"
        assert run_recording(left, _api_leaving_at(last_step), save_replay_to=replay) is Result.DEFEAT
        assert replay.read_bytes() == b"the replay recorded"

    def test_a_permissive_one_saves_no_replay_and_says_so(self, tmp_path: Path, logged: list[str]) -> None:
        replay = tmp_path / "game.SC2Replay"
        run_recording(PYLON_CORPUS_GAME, Api(), permissive=True, save_replay_to=replay)
        assert not replay.exists()
        assert any(message.startswith(f"No replay was saved to {replay}") for message in logged)

    def test_a_permissive_one_of_a_recording_that_stops_before_the_games_end_ends_undecided(
        self, tmp_path: Path
    ) -> None:
        stopped = write_recording(tmp_path / "stopped.sc2rec", pylon_game_stopped_after(100))
        api = Api()
        assert run_recording(stopped, api, permissive=True) is Result.UNDECIDED
        assert api.step == last_recorded_step(stopped)

    @pytest.mark.parametrize("permissive", [False, True], ids=["strict", "permissive"])
    @pytest.mark.parametrize(
        ("created", "stepped"), [(False, True), (True, False), (False, False)], ids=["joined", "real time", "both"]
    )
    def test_a_recording_plays_to_its_end_however_the_game_was_set_up(
        self, tmp_path: Path, permissive: bool, created: bool, stepped: bool
    ) -> None:
        rewritten = write_recording(
            tmp_path / "rewritten.sc2rec", _pylon_game_rewritten(created=created, stepped=stepped)
        )
        api = Api()
        assert run_recording(rewritten, api, permissive=permissive) is Result.DEFEAT
        assert api.step == last_recorded_step(rewritten)


@pytest.mark.parametrize(("base_build", "warned"), [(TECH_TREE.base_build, False), (TECH_TREE.base_build + 1, True)])
def test_a_local_game_on_a_build_the_tech_tree_was_not_swept_on_is_warned_of(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base_build: int, warned: bool
) -> None:
    (tmp_path / "Versions" / f"Base{base_build}").mkdir(parents=True)
    launched: list[int | None] = []

    def launch(installation: Installation, **kwargs: Any) -> GameProcess:
        launched.append(kwargs.get("base_build"))
        raise ClientStarted

    monkeypatch.setattr(GameProcess, "launch", launch)
    messages: list[str] = []
    sink = logger.add(messages.append, format="{message}", level="WARNING")
    try:
        with pytest.raises(ClientStarted):
            run_local(
                MapFile(tmp_path / "Pylon.SC2Map"),
                Api(),
                race=Race.TERRAN,
                installation=Installation(tmp_path, "Linux"),
            )
    finally:
        logger.remove(sink)
    assert launched == [base_build]
    assert any("tech tree" in message for message in messages) is warned


@pytest.mark.integration
def test_in_a_real_game_joined_from_the_ladders_command_line_the_opponent_replay_and_recording_are_read(
    tmp_path: Path,
) -> None:
    """Run with `pytest -m integration`. Plays a second of a game the bot leaves, joined as a ladder's bot joins, then
    plays it back exactly from its recording, with an api of its own."""
    try:
        game_map = MapFile.find(_LADDER_MAP)
    except MapNotFoundError as missing:
        pytest.skip(str(missing))
    api = _api_leaving_at(16)
    port = free_port()
    replay, record = tmp_path / "game.SC2Replay", tmp_path / "game.sc2rec"
    result_file = tmp_path / "result.json"
    with GameProcess.launch(port=port, window=(640, 480)) as game:
        # The ladder creates the match and disconnects; the client serves one connection at a time.
        with closing(Client(WebSocketTransport.connect(game.url))) as ladder:
            ladder.create_game(game_map.path, [Participant(), Computer(Race.ZERG, Difficulty.VERY_EASY)])
        argv = ["--GamePort", str(port), "--OpponentId", "5a1f", "--ReplayFile", str(replay)]
        argv += ["--ResultFile", str(result_file), "--RecordFile", str(record)]
        result = run_from_command_line(api, argv, race=Race.TERRAN, steps_per_turn=8)
        left_at_step = api.step

        with closing(WebSocketTransport.connect(game.url)) as transport:
            request = sc2api_pb2.Request(replay_info=sc2api_pb2.RequestReplayInfo(replay_data=replay.read_bytes()))
            read_back = transport.request(request).replay_info

    assert result is Result.DEFEAT
    assert api.enemy.ladder_id == "5a1f"
    written = json.loads(result_file.read_text(encoding="utf-8"))
    assert (written["result"], written["map"], written["opponent_actual_race"]) == ("DEFEAT", api.map.name, "ZERG")
    assert not read_back.HasField("error")
    assert read_back.game_duration_loops >= 8
    assert [entry.player_info.player_id for entry in read_back.player_info] == [1, 2]

    replayed = tmp_path / "replayed.SC2Replay"
    playing_back = _api_leaving_at(16)
    assert run_recording(record, playing_back, enemy_ladder_id="5a1f", save_replay_to=replayed) is Result.DEFEAT
    assert (playing_back.step, playing_back.enemy.ladder_id) == (left_at_step, "5a1f")
    assert replayed.read_bytes() == replay.read_bytes()
