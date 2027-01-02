"""A local game between two apis in this process, each on a game client of its own."""

from contextlib import ExitStack, closing
from pathlib import Path
from threading import Event, Thread

from loguru import logger

from sc2nachos.api import Api
from sc2nachos.gametime import GameTime
from sc2nachos.match import Participant, Race, Result
from sc2nachos.protocol import Client, ConnectionClosedError, GamePorts, PortPair
from sc2nachos.protocol._connection import connect_client
from sc2nachos.run._api_opponent import ApiOpponent
from sc2nachos.run._game_process import GameProcess, free_ports
from sc2nachos.run._installation import Installation
from sc2nachos.run._map_file import MapFile

# How long an interrupted program waits for the opponent's handlers to return, in seconds.
_INTERRUPTED_OPPONENT_TIMEOUT = 5.0


class _ApiPlayer:
    """One of the game's two players: its api, the client it plays on, and how its play ended.

    In a game of two, each join waits for the other and each step for the other's, so a player that stops without
    leaving the game would keep the other waiting for ever.
    """

    def __init__(
        self,
        api: Api[object],
        process: GameProcess,
        client: Client,
        *,
        race: Race,
        name: str | None,
        save_replay_to: Path | str | None,
    ) -> None:
        self.result: Result | None = None
        self.error: BaseException | None = None
        self._api = api
        self._process = process
        self._client = client
        self._race = race
        self._name = name
        self._save_replay_to = save_replay_to
        self._has_played = Event()
        self._was_stopped = False

    @property
    def error_of_its_own(self) -> BaseException | None:
        """What ended its play, unless that was only its client being stopped."""
        return None if self._was_stopped and isinstance(self.error, ConnectionClosedError) else self.error

    def play(
        self,
        other: "_ApiPlayer",
        *,
        ports: GamePorts,
        steps_per_turn: int,
        realtime: bool,
        time_limit: GameTime | None,
    ) -> None:
        """Join the game, play it out and leave it, keeping the `result`, or the `error` raised. Where it cannot leave,
        `other` is stopped."""
        has_joined = False
        try:
            try:
                self._client.join_game(self._race, name=self._name, ports=ports)
                has_joined = True
                self.result = self._api.play(
                    self._client,
                    steps_per_turn=steps_per_turn,
                    realtime=realtime,
                    time_limit=time_limit,
                    save_replay_to=self._save_replay_to,
                )
            finally:
                self._has_played.set()
                # A realtime game runs on without the player at its time limit, whose leave before the other is there
                # too would make the other win (in game).
                if realtime and self.result is Result.TIE:
                    other._has_played.wait()
                self._client.leave_game()
        except BaseException as error:
            self.error = error
        # Still in the game after leaving it: the connection is gone, and the game never heard of the leave.
        if not has_joined or self._client.in_game:
            other.stop()

    def stop(self) -> None:
        """Stop the client, unless its api has played, so that the request it waits for raises
        `ConnectionClosedError`."""
        if not self._has_played.is_set():
            self._was_stopped = True
            self._process.terminate()

    def quit(self) -> None:
        """Ask the client to exit."""
        self._client.quit()


def play_two_api_game(
    map_file: MapFile,
    api: Api[object],
    opponent: ApiOpponent,
    *,
    race: Race,
    name: str | None,
    steps_per_turn: int,
    realtime: bool,
    time_limit: GameTime | None,
    random_seed: int | None,
    record_to: Path | str | None,
    save_replay_to: Path | str | None,
    installation: Installation,
    base_build: int,
    window: tuple[int, int],
) -> Result:
    """Start a client for each of the two apis, play them against each other as `run_local` says, and return how the
    game ended for `api`."""
    with ExitStack() as stack:
        process, opponent_process = (
            stack.enter_context(GameProcess.launch(installation, base_build=base_build, window=window))
            for _ in range(2)
        )
        client = stack.enter_context(closing(connect_client(process.url, record_to)))
        opponent_client = stack.enter_context(closing(connect_client(opponent_process.url, opponent.record_to)))
        player = _ApiPlayer(api, process, client, race=race, name=name, save_replay_to=save_replay_to)
        opponent_player = _ApiPlayer(
            opponent.api,
            opponent_process,
            opponent_client,
            race=opponent.race,
            name=opponent.name,
            save_replay_to=opponent.save_replay_to,
        )
        try:
            client.create_game(
                map_file.path, [Participant(), Participant()], realtime=realtime, random_seed=random_seed
            )
            _play_at_once(
                player, opponent_player, steps_per_turn=steps_per_turn, realtime=realtime, time_limit=time_limit
            )
        finally:
            player.quit()
            opponent_player.quit()
    return _result_of(player, opponent_player)


def _play_at_once(
    player: _ApiPlayer,
    opponent: _ApiPlayer,
    *,
    steps_per_turn: int,
    realtime: bool,
    time_limit: GameTime | None,
) -> None:
    """Play `player` in this thread and `opponent` in one of its own, until both have ended."""
    server_game, server_base, guest_game, guest_base = free_ports(4)
    ports = GamePorts(PortPair(server_game, server_base), (PortPair(guest_game, guest_base),))

    def play_opponent() -> None:
        opponent.play(player, ports=ports, steps_per_turn=steps_per_turn, realtime=realtime, time_limit=time_limit)

    # A daemon, so that an opponent whose handler never returns does not keep an interrupted program running.
    thread = Thread(target=play_opponent, name="opponent", daemon=True)
    thread.start()
    try:
        player.play(opponent, ports=ports, steps_per_turn=steps_per_turn, realtime=realtime, time_limit=time_limit)
        thread.join()
    except BaseException:
        # Interrupted while leaving the game, or while waiting for the opponent.
        opponent.stop()
        thread.join(timeout=_INTERRUPTED_OPPONENT_TIMEOUT)
        raise


def _result_of(player: _ApiPlayer, opponent: _ApiPlayer) -> Result:
    """How the game ended for `player`. Raises what either raised, `player`'s over `opponent`'s, which is then
    logged."""
    error, opponent_error = player.error_of_its_own, opponent.error_of_its_own
    if error is not None and opponent_error is not None:
        logger.opt(exception=opponent_error).error("The opponent raised an exception too")
    if error is None and opponent_error is not None:
        opponent_error.add_note("Raised by the opponent's api.")
    if (raised := error or opponent_error or player.error) is not None:
        raise raised
    assert player.result is not None
    return player.result
