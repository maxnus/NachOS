"""`run_local` playing one api against another, over a made-up game of two and in the real one."""

import socket
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import pytest
from s2clientprotocol import sc2api_pb2

from sc2nachos import Api, ApiOpponent, GameTime, Race, Result, run_local
from sc2nachos.events import GameEndEvent, GameStartEvent, TurnEvent
from sc2nachos.gamedata._techtree import TECH_TREE
from sc2nachos.protocol import ConnectionClosedError, ProtocolError, Recording, Status, WebSocketTransport
from sc2nachos.run import GameProcess, Installation, MapFile, MapNotFoundError
from sc2nachos.run._game_process import free_ports
from support import make_game_info, make_observation, make_response

# A map from the current AIE ladder pool, for the test games.
_LADDER_MAP = "PylonAIE_v4"
# How long a player of the made-up game waits for the other before the test fails, in seconds.
_MADE_UP_GAME_TIMEOUT = 10.0
# How long a real game may take before its clients are stopped, which fails the test, in seconds.
_REAL_GAME_TIMEOUT = 90.0


class _MadeUpGame:
    """A game between two clients that waits where the real one does: each join for the other, and each step for the
    other's until the other has left."""

    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.left_someone_waiting = False
        self.clients = [_MadeUpClient(self, player_id) for player_id in (1, 2)]

    @property
    def client(self) -> "_MadeUpClient":
        """The client of the api handed to `run_local`."""
        return self.clients[0]

    @property
    def opponent_client(self) -> "_MadeUpClient":
        return self.clients[1]


class _MadeUpClient:
    """One player's side of a `_MadeUpGame`: the process that runs it and the connection to it at once."""

    def __init__(self, game: _MadeUpGame, player_id: int) -> None:
        self.url = f"ws://127.0.0.1:{player_id}/sc2api"
        self.requests: list[sc2api_pb2.Request] = []
        self.is_running = True
        self.refuses_the_join = False
        self.raises_at_step: tuple[int, BaseException] | None = None
        self._game = game
        self._player_id = player_id
        self._is_connected = True
        self._has_joined = False
        self._has_left = False
        self._step = 0

    def request(self, request: sc2api_pb2.Request) -> sc2api_pb2.Response:
        """Answer as the game does. As over a websocket, a request that fails closes the connection."""
        with self._game.changed:
            self.requests.append(request)
            try:
                if not self._is_connected:
                    raise ConnectionClosedError("the made-up connection is closed")
                return self._answer(request)
            except BaseException:
                self._is_connected = False
                raise

    def close(self) -> None:
        self._is_connected = False

    def terminate(self) -> None:
        with self._game.changed:
            self.is_running = self._is_connected = False
            self._game.changed.notify_all()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.terminate()

    @property
    def _other(self) -> "_MadeUpClient":
        return self._game.clients[2 - self._player_id]

    def _answer(self, request: sc2api_pb2.Request) -> sc2api_pb2.Response:
        match request.WhichOneof("request"):
            case "create_game":
                return make_response(Status.INIT_GAME, create_game=sc2api_pb2.ResponseCreateGame())
            case "join_game":
                return self._join()
            case "game_info":
                players = [sc2api_pb2.PlayerInfo(player_id=n, type=sc2api_pb2.Participant) for n in (1, 2)]
                return make_response(game_info=make_game_info(players=players))
            case "data":
                return make_response(data=sc2api_pb2.ResponseData())
            case "observation":
                return self._observe()
            case "step":
                self._take_step(request.step.count)
                return make_response(step=sc2api_pb2.ResponseStep())
            case "leave_game":
                self._has_left = True
                self._game.changed.notify_all()
                return make_response(Status.LAUNCHED)
            case "quit":
                return make_response(Status.QUIT)
            case other:
                raise AssertionError(f"the made-up game was asked for {other}")

    def _join(self) -> sc2api_pb2.Response:
        if self.refuses_the_join:
            return make_response(
                Status.LAUNCHED, join_game=sc2api_pb2.ResponseJoinGame(error=sc2api_pb2.ResponseJoinGame.NetworkError)
            )
        self._has_joined = True
        self._game.changed.notify_all()
        self._wait_until(lambda: self._other._has_joined)
        return make_response(join_game=sc2api_pb2.ResponseJoinGame(player_id=self._player_id))

    def _take_step(self, count: int) -> None:
        if self.raises_at_step is not None and self._step >= self.raises_at_step[0]:
            raise self.raises_at_step[1]
        self._step += count
        self._game.changed.notify_all()
        self._wait_until(lambda: self._other._step >= self._step or self._other._has_left)

    def _observe(self) -> sc2api_pb2.Response:
        if self._other._has_left and self._other._step < self._step:
            return make_response(
                Status.ENDED, observation=make_observation(self._step, (self._player_id, Result.VICTORY))
            )
        return make_response(observation=make_observation(self._step))

    def _wait_until(self, is_met: Callable[[], bool]) -> None:
        """Wait as the real game does, for ever, but for a timeout that fails the test."""
        if not self._game.changed.wait_for(lambda: not self.is_running or is_met(), timeout=_MADE_UP_GAME_TIMEOUT):
            self._game.left_someone_waiting = True
            raise AssertionError(f"player {self._player_id} was left waiting for the other")
        if not self.is_running:
            raise ConnectionClosedError("the made-up client was stopped")


@pytest.fixture
def made_up_game(monkeypatch: pytest.MonkeyPatch) -> _MadeUpGame:
    """A made-up game whose two clients `run_local` starts and connects to, in turn."""
    game = _MadeUpGame()
    to_launch = iter(game.clients)
    clients_by_url = {client.url: client for client in game.clients}
    monkeypatch.setattr(Installation, "find", classmethod(lambda cls, **kwargs: Installation(Path("StarCraftII"))))
    monkeypatch.setattr(Installation, "builds", lambda self: frozenset({TECH_TREE.base_build}))
    monkeypatch.setattr(GameProcess, "launch", classmethod(lambda cls, *args, **kwargs: next(to_launch)))
    monkeypatch.setattr(WebSocketTransport, "connect", classmethod(lambda cls, url, **kwargs: clients_by_url[url]))
    return game


def _play(api: Api[object], opponent_api: Api[object], **kwargs: Any) -> Result:
    """Play the two against each other in the made-up game, on a map that is never looked up."""
    map_file = MapFile(Path("Somewhere.SC2Map"))
    return run_local(map_file, api, ApiOpponent(opponent_api, race=Race.PROTOSS), race=Race.TERRAN, **kwargs)


def _api_leaving_at(step: int) -> Api[None]:
    api = Api()

    @api.on(TurnEvent, at_time=GameTime(steps=step))
    def give_up(_: TurnEvent) -> None:
        api.leave_game()

    return api


def _api_raising_at(step: int, message: str) -> Api[None]:
    api = Api()

    @api.on(TurnEvent, at_time=GameTime(steps=step))
    def fail(_: TurnEvent) -> None:
        raise LookupError(message)

    return api


def _results_read_by(api: Api[object]) -> list[Result]:
    """A list that gets the result `api` reads as its game ends."""
    results: list[Result] = []
    api.on(GameEndEvent)(lambda event: results.append(event.result))
    return results


def _requests_asked(client: _MadeUpClient) -> list[str | None]:
    return [request.WhichOneof("request") for request in client.requests]


class TestBeforeTheGame:
    @pytest.fixture(autouse=True)
    def no_client_starts(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
        launched: list[bool] = []
        monkeypatch.setattr(GameProcess, "launch", classmethod(lambda cls, *args, **kwargs: launched.append(True)))
        yield
        assert not launched

    def test_an_api_cannot_play_itself(self) -> None:
        api = Api()
        with pytest.raises(ValueError, match="cannot play against itself"):
            _play(api, api)

    @pytest.mark.parametrize("file", ["record_to", "save_replay_to"])
    def test_an_opponents_file_with_no_folder_to_go_in_is_refused(self, tmp_path: Path, file: str) -> None:
        missing: dict[str, Any] = {file: tmp_path / "missing" / "file"}
        opponent = ApiOpponent(Api(), race=Race.ZERG, **missing)
        with pytest.raises(FileNotFoundError, match="there is no folder"):
            run_local(MapFile(Path("Somewhere.SC2Map")), Api(), opponent, race=Race.TERRAN)

    def test_one_file_for_both_players_is_refused(self, tmp_path: Path) -> None:
        opponent = ApiOpponent(Api(), race=Race.ZERG, record_to=str(tmp_path / "game.sc2rec"))
        with pytest.raises(ValueError, match="cannot hold two"):
            run_local(
                MapFile(Path("Somewhere.SC2Map")),
                Api(),
                opponent,
                race=Race.TERRAN,
                record_to=tmp_path / "game.sc2rec",
            )


def test_an_opponent_that_has_played_is_refused_before_a_client_starts(
    made_up_game: _MadeUpGame, monkeypatch: pytest.MonkeyPatch
) -> None:
    played = _api_leaving_at(1)
    _play(Api(), played)
    monkeypatch.setattr(GameProcess, "launch", classmethod(lambda cls, *args, **kwargs: pytest.fail("launched")))
    with pytest.raises(RuntimeError, match="has played its game"):
        _play(Api(), played)


class TestTheSetUp:
    def test_each_player_joins_as_itself_on_the_ports_both_share(self, made_up_game: _MadeUpGame) -> None:
        opponent = ApiOpponent(_api_leaving_at(1), race=Race.PROTOSS, name="Second")
        run_local(MapFile(Path("Somewhere.SC2Map")), Api(), opponent, race=Race.TERRAN, name="First")

        create = made_up_game.client.requests[0].create_game
        assert [setup.type for setup in create.player_setup] == [sc2api_pb2.Participant] * 2
        assert "create_game" not in _requests_asked(made_up_game.opponent_client)
        joined = made_up_game.client.requests[1].join_game
        opponent_joined = made_up_game.opponent_client.requests[0].join_game
        assert (joined.race, joined.player_name) == (Race.TERRAN.value, "First")
        assert (opponent_joined.race, opponent_joined.player_name) == (Race.PROTOSS.value, "Second")
        assert joined.server_ports == opponent_joined.server_ports
        assert list(joined.client_ports) == list(opponent_joined.client_ports)
        assert len(joined.client_ports) == 1

    def test_both_play_the_steps_a_turn_asked_for(self, made_up_game: _MadeUpGame) -> None:
        _play(Api(), _api_leaving_at(8), steps_per_turn=4)
        for client in made_up_game.clients:
            steps = [request.step.count for request in client.requests if request.HasField("step")]
            assert set(steps) == {4}

    def test_a_second_client_that_fails_to_start_stops_the_first(
        self, made_up_game: _MadeUpGame, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def launch(*_: object, **__: object) -> _MadeUpClient:
            monkeypatch.setattr(GameProcess, "launch", fail_to_launch)
            return made_up_game.client

        def fail_to_launch(*_: object, **__: object) -> _MadeUpClient:
            raise OSError("no second client")

        monkeypatch.setattr(GameProcess, "launch", launch)
        with pytest.raises(OSError, match="no second client"):
            _play(Api(), Api())
        assert not made_up_game.client.is_running


class TestHowItEnds:
    """Whatever ends one player's game, the other is not left waiting, and both clients are stopped."""

    @pytest.fixture(autouse=True)
    def both_clients_are_stopped(self, made_up_game: _MadeUpGame) -> Iterator[None]:
        yield
        assert not made_up_game.left_someone_waiting
        assert [client.is_running for client in made_up_game.clients] == [False, False]
        assert not [thread for thread in threading.enumerate() if thread.name == "opponent"]

    def test_an_opponent_that_leaves_loses(self, made_up_game: _MadeUpGame) -> None:
        opponent = _api_leaving_at(3)
        opponent_results = _results_read_by(opponent)
        assert _play(Api(), opponent) is Result.VICTORY
        assert opponent_results == [Result.DEFEAT]
        assert all(_requests_asked(client)[-1] == "quit" for client in made_up_game.clients)

    def test_an_api_that_leaves_loses(self) -> None:
        opponent = Api()
        opponent_results = _results_read_by(opponent)
        assert _play(_api_leaving_at(3), opponent) is Result.DEFEAT
        assert opponent_results == [Result.VICTORY]

    def test_the_time_limit_is_a_tie_for_both(self) -> None:
        opponent = Api()
        opponent_results = _results_read_by(opponent)
        assert _play(Api(), opponent, time_limit=GameTime(steps=5)) is Result.TIE
        assert opponent_results == [Result.TIE]

    def test_an_opponents_exception_is_raised_once_the_api_has_won(self) -> None:
        api = Api()
        results = _results_read_by(api)
        with pytest.raises(LookupError, match="the opponent's bug") as raised:
            _play(api, _api_raising_at(3, "the opponent's bug"))
        assert results == [Result.VICTORY]
        assert raised.traceback[-1].name == "fail"
        assert raised.value.__notes__ == ["Raised by the opponent's api."]

    def test_an_apis_exception_is_raised_once_the_opponent_has_won(self) -> None:
        opponent = Api()
        opponent_results = _results_read_by(opponent)
        with pytest.raises(LookupError, match="the bot's bug") as raised:
            _play(_api_raising_at(3, "the bot's bug"), opponent)
        assert opponent_results == [Result.VICTORY]
        assert raised.traceback[-1].name == "fail"
        assert not hasattr(raised.value, "__notes__")

    def test_of_two_exceptions_the_apis_is_raised_and_the_opponents_logged(self, logged: list[str]) -> None:
        with pytest.raises(LookupError, match="the bot's bug"):
            _play(_api_raising_at(3, "the bot's bug"), _api_raising_at(3, "the opponent's bug"))
        (message,) = [message for message in logged if "The opponent raised an exception too" in message]
        assert "LookupError: the opponent's bug" in message

    def test_an_opponent_that_raises_before_its_first_turn_loses(self) -> None:
        api, opponent = Api(), Api()
        results = _results_read_by(api)

        @opponent.on(GameStartEvent)
        def fail(_: GameStartEvent) -> None:
            raise LookupError("the opponent's bug")

        with pytest.raises(LookupError, match="the opponent's bug"):
            _play(api, opponent)
        assert results == [Result.VICTORY]

    @pytest.mark.parametrize("refused", [0, 1], ids=["the api's", "the opponent's"])
    def test_a_refused_join_is_raised(self, made_up_game: _MadeUpGame, refused: int) -> None:
        """The other's join would wait for it for ever."""
        made_up_game.clients[refused].refuses_the_join = True
        with pytest.raises(ProtocolError, match="refused the join as NetworkError"):
            _play(Api(), Api())

    @pytest.mark.parametrize("lost", [0, 1], ids=["the api's", "the opponent's"])
    def test_a_connection_lost_in_the_game_is_raised(self, made_up_game: _MadeUpGame, lost: int) -> None:
        """The player that lost it cannot leave the game, so the other would wait for its step for ever."""
        made_up_game.clients[lost].raises_at_step = (3, ConnectionClosedError("the game died"))
        with pytest.raises(ConnectionClosedError, match="the game died"):
            _play(Api(), Api())

    def test_an_interrupt_while_the_api_waits_for_the_game_ends_both(self, made_up_game: _MadeUpGame) -> None:
        """An interrupted request closes the connection, so the game cannot be left."""
        made_up_game.client.raises_at_step = (3, KeyboardInterrupt())
        with pytest.raises(KeyboardInterrupt):
            _play(Api(), Api())

    def test_an_interrupt_while_waiting_for_the_opponent_ends_both(self, monkeypatch: pytest.MonkeyPatch) -> None:
        opponent = Api()
        api_has_left = threading.Event()

        @opponent.on(TurnEvent, at_time=GameTime(steps=3))
        def think_for_long(_: TurnEvent) -> None:
            assert api_has_left.wait(_MADE_UP_GAME_TIMEOUT)
            time.sleep(0.2)

        join_thread = threading.Thread.join

        def interrupt_the_first_join(thread: threading.Thread, timeout: float | None = None) -> None:
            if thread.name == "opponent" and not api_has_left.is_set():
                api_has_left.set()
                raise KeyboardInterrupt
            join_thread(thread, timeout)

        monkeypatch.setattr(threading.Thread, "join", interrupt_the_first_join)
        with pytest.raises(KeyboardInterrupt):
            _play(_api_leaving_at(3), opponent)


@pytest.mark.integration
class TestInTheRealGame:
    """Run with `pytest -m integration`. Each plays some seconds of a game on two clients."""

    @pytest.fixture(autouse=True)
    def processes(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[GameProcess]]:
        """The clients the test starts. One that takes too long has them stopped, and fails for it; either way, none
        may be running at its end."""
        try:
            MapFile.find(_LADDER_MAP)
        except MapNotFoundError as missing:
            pytest.skip(str(missing))
        launched: list[GameProcess] = []
        launch = GameProcess.launch

        def launch_and_keep(*args: Any, **kwargs: Any) -> GameProcess:
            launched.append(process := launch(*args, **kwargs))
            return process

        def stop_all() -> None:
            for process in launched:
                process.terminate()

        monkeypatch.setattr(GameProcess, "launch", launch_and_keep)
        watchdog = threading.Timer(_REAL_GAME_TIMEOUT, stop_all)
        watchdog.daemon = True
        watchdog.start()
        yield launched
        assert watchdog.is_alive(), "the game hung"
        watchdog.cancel()
        assert [process.is_running for process in launched] == [False, False]

    def test_an_opponent_that_leaves_loses_and_each_players_files_are_written(
        self, tmp_path: Path, processes: list[GameProcess]
    ) -> None:
        opponent = _api_leaving_at(50)
        opponent_results = _results_read_by(opponent)
        replays = [tmp_path / "first.SC2Replay", tmp_path / "second.SC2Replay"]
        recordings = [tmp_path / "first.sc2rec", tmp_path / "second.sc2rec"]
        result = run_local(
            _LADDER_MAP,
            api := Api(),
            ApiOpponent(opponent, race=Race.PROTOSS, record_to=recordings[1], save_replay_to=replays[1]),
            race=Race.TERRAN,
            record_to=recordings[0],
            save_replay_to=replays[0],
            window=(640, 480),
        )
        assert result is Result.VICTORY
        assert opponent_results == [Result.DEFEAT]
        assert opponent.step == 50
        assert 50 < api.step <= 52
        assert (api.player.race, opponent.player.race) == (Race.TERRAN, Race.PROTOSS)
        assert all(replay.read_bytes()[:4] == b"MPQ\x1b" for replay in replays)
        joins = [
            exchange.request.join_game
            for recording in recordings
            for exchange in Recording(recording)
            if exchange.request.HasField("join_game")
        ]
        assert [join.race for join in joins] == [Race.TERRAN.value, Race.PROTOSS.value]
        assert joins[0].server_ports == joins[1].server_ports
        server, guest = joins[0].server_ports, joins[0].client_ports[0]
        ports = {server.game_port, server.base_port, guest.game_port, guest.base_port}
        ports |= {int(process.url.removesuffix("/sc2api").rpartition(":")[2]) for process in processes}
        assert len(ports) == 6

    def test_an_opponents_exception_is_raised_once_the_api_has_won(self) -> None:
        api = Api()
        results = _results_read_by(api)
        opponent = ApiOpponent(_api_raising_at(50, "the opponent's bug"), race=Race.ZERG)
        with pytest.raises(LookupError, match="the opponent's bug"):
            run_local(_LADDER_MAP, api, opponent, race=Race.TERRAN, window=(640, 480))
        assert results == [Result.VICTORY]

    def test_an_opponent_that_raises_before_its_first_turn_loses(self) -> None:
        api, opponent = Api(), Api()
        results = _results_read_by(api)

        @opponent.on(GameStartEvent)
        def fail(_: GameStartEvent) -> None:
            raise LookupError("the opponent's bug")

        with pytest.raises(LookupError, match="the opponent's bug"):
            run_local(_LADDER_MAP, api, ApiOpponent(opponent, race=Race.ZERG), race=Race.TERRAN, window=(640, 480))
        assert results == [Result.VICTORY]

    @pytest.mark.parametrize("realtime", [False, True], ids=["stepped", "real time"])
    def test_the_time_limit_is_a_tie_for_both(self, realtime: bool) -> None:
        """The api is still in its turn before the limit when, in real time, the opponent reaches it."""
        api, opponent = Api(), Api()
        opponent_results = _results_read_by(opponent)

        @api.on(TurnEvent, at_time=GameTime(steps=30))
        def think_for_long(_: TurnEvent) -> None:
            time.sleep(1.0)

        result = run_local(
            _LADDER_MAP,
            api,
            ApiOpponent(opponent, race=Race.ZERG),
            race=Race.TERRAN,
            realtime=realtime,
            time_limit=GameTime(steps=40),
            window=(640, 480),
        )
        assert result is Result.TIE
        assert opponent_results == [Result.TIE]

    def test_a_join_the_game_refuses_is_raised(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Something else listens on the port the opponent's client is to listen on."""
        with socket.socket() as listener:

            def draw_ports_and_take_the_last(count: int) -> list[int]:
                ports = free_ports(count)
                listener.bind(("127.0.0.1", ports[-1]))
                listener.listen()
                return ports

            monkeypatch.setattr("sc2nachos.run._two_api_game.free_ports", draw_ports_and_take_the_last)
            with pytest.raises(ProtocolError, match="refused the join as NetworkError"):
                run_local(_LADDER_MAP, Api(), ApiOpponent(Api(), race=Race.ZERG), race=Race.TERRAN, window=(640, 480))
