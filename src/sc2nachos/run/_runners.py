"""Playing a game on a client this library starts, or on one a ladder started."""

import json
import random
import sys
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

from loguru import logger

from sc2nachos.__about__ import __version__
from sc2nachos.api import Api, NoEnemyError, NotPlayingError
from sc2nachos.gamedata._techtree import TECH_TREE
from sc2nachos.gametime import GameTime
from sc2nachos.match import Computer, Participant, PlayerSetup, Race, Result
from sc2nachos.protocol import (
    Client,
    ConnectionClosedError,
    GamePorts,
    PermissivePlaybackTransport,
    PlaybackTransport,
    Recording,
    Transport,
)
from sc2nachos.protocol._connection import connect_client
from sc2nachos.run._api_opponent import ApiOpponent
from sc2nachos.run._command_line_arguments import _CommandLineArguments
from sc2nachos.run._game_process import GameProcess
from sc2nachos.run._installation import Installation
from sc2nachos.run._map_file import MapFile, MapNotFoundError
from sc2nachos.run._replay import open_replay_recording
from sc2nachos.run._runner_checks import check_output_files, check_output_files_differ, check_time_limit
from sc2nachos.run._two_api_game import play_two_api_game
from sc2nachos.run._zipped_bot import ZippedBot

# What `run_from_command_line` logs at CRITICAL, with the traceback, for an exception that escapes the game.
UNCAUGHT_EXCEPTION_MESSAGE = "The game ended on an exception nothing caught"


def run_local(
    map_file: MapFile | str,
    api: Api[object],
    opponent: Computer | ApiOpponent | None = None,
    *,
    race: Race,
    name: str | None = None,
    steps_per_turn: int = 1,
    realtime: bool = False,
    time_limit: GameTime | None = None,
    random_seed: int | None = None,
    record_to: Path | str | None = None,
    save_replay_to: Path | str | None = None,
    installation: Installation | None = None,
    window: tuple[int, int] = (1024, 768),
) -> Result:
    """Start a game client, create a match on `map_file` for `api` against `opponent`, and play it out.

    `map_file` is a file or the name of one under the installation. The api takes the first slot, playing `race` under
    `name`, and without an `opponent` it plays the map alone, which on a melee map, such as the ladder's, ends at once
    in a victory (in game). `realtime` creates the game in real time and plays it so.

    An `ApiOpponent` is another api, which plays in a thread of its own, on a second client. `steps_per_turn`,
    `realtime`, `time_limit` and `window` are then for both, and a `time_limit` is a tie for both. What is returned is
    how the game ended for `api`; the opponent reads its own result in its `GameEndEvent`. A player whose api raises
    leaves the game, which the other then wins, and the exception is raised once both have ended, `api`'s if both
    raised, the opponent's being logged. Raises `ValueError` if the two are one api, or share a file to write.

    `record_to` is a file to record the whole conversation into, and `save_replay_to` one to save the game's replay to,
    as `Api.play` says. Each must be in a folder that exists, or `FileNotFoundError` is raised before the game starts,
    and `IsADirectoryError` if it names a folder; so is `TypeError` for a `time_limit` that is not a `GameTime`. However
    the game ends, the client is stopped and its temporary directory removed. The newest build installed is played, with
    a warning if it is not the one the tech tree was swept on. Raises `RuntimeError` before anything else if `api` has
    played its game, and before the game starts if the opponent's has.
    """
    api._check_has_not_played()
    check_output_files(record_to, save_replay_to)
    check_time_limit(time_limit)
    if isinstance(opponent, ApiOpponent):
        _check_api_opponent(api, opponent, record_to=record_to, save_replay_to=save_replay_to)
    installation = installation or Installation.find()
    if isinstance(map_file, str):
        map_file = MapFile.find(map_file, installation=installation)
    base_build = installation.build_to_launch()
    TECH_TREE.warn_if_not_swept_on(base_build)

    if isinstance(opponent, ApiOpponent):
        return play_two_api_game(
            map_file,
            api,
            opponent,
            race=race,
            name=name,
            steps_per_turn=steps_per_turn,
            realtime=realtime,
            time_limit=time_limit,
            random_seed=random_seed,
            record_to=record_to,
            save_replay_to=save_replay_to,
            installation=installation,
            base_build=base_build,
            window=window,
        )

    # A participant tells the game a client will fill the slot; who fills it is settled at the join.
    players: list[PlayerSetup] = [Participant()] if opponent is None else [Participant(), opponent]
    with (
        GameProcess.launch(installation, base_build=base_build, window=window) as game,
        closing(connect_client(game.url, record_to)) as client,
    ):
        try:
            client.create_game(map_file.path, players, realtime=realtime, random_seed=random_seed)
            client.join_game(race, name=name)
            return api.play(
                client,
                steps_per_turn=steps_per_turn,
                realtime=realtime,
                time_limit=time_limit,
                save_replay_to=save_replay_to,
            )
        finally:
            client.leave_game()
            client.quit()


def _check_api_opponent(
    api: Api[object], opponent: ApiOpponent, *, record_to: Path | str | None, save_replay_to: Path | str | None
) -> None:
    """Raise, before a game starts, for an `opponent` that cannot play `api`, or whose files cannot be written beside
    the api's own."""
    if opponent.api is api:
        raise ValueError("an api cannot play against itself; make another Api for the opponent")
    opponent.api._check_has_not_played()
    check_output_files(opponent.record_to, opponent.save_replay_to)
    check_output_files_differ(record_to, save_replay_to, opponent.record_to, opponent.save_replay_to)


def run_ladder(
    api: Api[object],
    *,
    race: Race,
    name: str | None = None,
    host: str,
    port: int,
    start_port: int | None = None,
    enemy_ladder_id: str | None = None,
    steps_per_turn: int = 1,
    realtime: bool = False,
    record_to: Path | str | None = None,
    save_replay_to: Path | str | None = None,
) -> Result:
    """Join the game a ladder has set up for `api`, playing `race` under `name`, and play it out.

    The ladder starts the client, creates the match, and passes the bot the client's address, `start_port` and the
    opponent's `enemy_ladder_id` on the command line. A game against the built-in computer has no `start_port`.
    `realtime` must match the ladder's `--RealTime` flag, as `Api.play` says. There is no time limit: a bot can only
    end a game early by leaving it, which concedes. `record_to` and `save_replay_to` are as for `run_local`. Raises
    `RuntimeError` before anything else if `api` has played its game.
    """
    api._check_has_not_played()
    check_output_files(record_to, save_replay_to)
    with closing(connect_client(f"ws://{host}:{port}/sc2api", record_to)) as client:
        try:
            ports = GamePorts.from_start_port(start_port) if start_port is not None else None
            client.join_game(race, name=name, ports=ports)
            return api.play(
                client,
                steps_per_turn=steps_per_turn,
                realtime=realtime,
                enemy_ladder_id=enemy_ladder_id,
                save_replay_to=save_replay_to,
            )
        finally:
            # The client is the ladder's, so it is left running.
            client.leave_game()


def run_recording(
    recording: Recording | Path | str,
    api: Api[object],
    *,
    permissive: bool = False,
    time_limit: GameTime | None = None,
    enemy_ladder_id: str | None = None,
    save_replay_to: Path | str | None = None,
) -> Result:
    """Play `api` through the game recorded in `recording`, with no game client, a turn at each recorded observation,
    and return how it ended for the player recorded, or `TIE` at `time_limit`. `enemy_ladder_id` and `save_replay_to`
    are as for `Api.play`.

    By default the bot must ask what was asked when the game was recorded, and gets the game's own answers, as a
    `PlaybackTransport` gives them: a request of another kind raises `ProtocolError`. The game is created if the
    recording created it, and played in real time if it was, as `Recording.created_its_game` and `played_in_real_time`
    say. `time_limit`, `enemy_ladder_id` and `save_replay_to` must be what the game was played with: a game its time
    limit ended raises at its end without it, and so does one the bot left after saving its replay without
    `save_replay_to`, which then holds the replay recorded.

    With `permissive`, any bot plays the recording through, though nothing it does changes what comes next: what it
    asks of its own accord is answered as `PermissivePlaybackTransport` makes it up. It returns `UNDECIDED` if the
    recording stops before the game's end, as one made with a time limit does, and `DEFEAT` if the bot leaves first,
    and saves no replay, logging a save asked for as failed. A request the recording cannot answer raises
    `ProtocolError`.

    A replay played back by `run_replay` or `open_replay` is played back again as `open_replay_recording` plays it, as
    the player it was played for and with the fog as it was, by default only: `permissive` raises `ValueError` for
    one.

    Raises `RuntimeError` before anything else if `api` has played its game.
    """
    api._check_has_not_played()
    check_time_limit(time_limit)
    if not isinstance(recording, Recording):
        recording = Recording(Path(recording))
    if recording.start_replay_request is not None:
        if permissive:
            raise ValueError(f"{recording.path} is a replay played back, which plays back only as it was recorded")
        with open_replay_recording(recording) as playback:
            return api.play(
                playback.client, time_limit=time_limit, enemy_ladder_id=enemy_ladder_id, save_replay_to=save_replay_to
            )
    transport: Transport = PermissivePlaybackTransport(recording) if permissive else PlaybackTransport(recording)
    with closing(Client(transport)) as client:
        # A recording answers each kind of request in turn without reading it, so the setup is repeated without its
        # details. A permissive one makes up a create and every step.
        if permissive or recording.created_its_game:
            client.create_game("recorded", [Participant(), Computer()])
        client.join_game(Race.RANDOM)
        return api.play(
            client,
            realtime=not permissive and recording.played_in_real_time,
            time_limit=time_limit,
            enemy_ladder_id=enemy_ladder_id,
            save_replay_to=save_replay_to,
        )


def run_from_command_line(
    api: Api[object],
    argv: Sequence[str] | None = None,
    *,
    race: Race,
    name: str | None = None,
    steps_per_turn: int = 1,
) -> Result:
    """Play one game for `api` as the command line asks, a ladder's or a local one against the built-in computer,
    playing `race` under `name`, a turn every `steps_per_turn` steps, and write how it went.

    With `--GamePort` it joins the game a ladder has set up, as `run_ladder` does, with the ladder's `--LadderServer`
    (127.0.0.1 if not given), `--StartPort` and `--OpponentId`, which `Enemy.ladder_id` reads. It takes the ladder's
    `--ComputerOpponent`, `--ComputerRace` and `--ComputerDifficulty` and uses none of them. A connection the ladder
    closes before the game ends is logged as a warning, and the game's result is `Result.UNDECIDED`.

    Without it, it plays a local game against the built-in computer, as NachOS's match workflow,
    `.github/workflows/match.yml`, asks: `--ComputerRace`, `--ComputerDifficulty` and `--ComputerBuild` as member names
    of `Race`, `Difficulty` and `AIBuild` (`ZERG`, `VERY_EASY`, `RANDOM`; by default `RANDOM`, `VERY_HARD` and
    `RANDOM`), `--Map`, by default one at random from the installation's, and `--TimeLimit` in game seconds. A value
    that names no member stops the run, as an argument argparse refuses does.

    In either, `--RealTime` plays the game in real time, `--ReplayFile` is a file to save its replay to, `--RecordFile`
    one to record the whole conversation with the game into, as `record_to` does, for `run_recording` to play back, and
    `--ResultFile` one to write the JSON the match workflow reads: the result, the map, as its file's name in a local
    game and as its display name in a ladder game, and the game time, each of those two `null` if the ladder closed the
    connection before the game began, and `opponent_actual_race`, the race the opponent played as `Enemy.race` reads at
    the end, `null` if it was never known. An argument of the other kind of game is logged as ignored, and one NachOS
    does not read is left for the bot, listed in the log. `argv` defaults to `sys.argv[1:]`.

    At the start of a ladder game it logs, at info, the bot the zip's `ladder_zip.json` records, beside the script being
    run, as `sc2nachos.aiarena` writes it, with the version of sc2nachos: `Ladder zip: {"name": "MyBot", "version":
    "1.4.0", "packages": ["my_bot"]}, sc2nachos 0.13.0`. An exception that escapes the game, local or the ladder's, is
    logged at critical with its traceback, `The game ended on an exception nothing caught`, and raised. NachOS's ladder
    check, `sc2nachos.aiarena`, reads both lines.

    Raises `RuntimeError` before anything else if `api` has played its game.
    """
    api._check_has_not_played()
    try:
        return _play_from_command_line(api, argv, race=race, name=name, steps_per_turn=steps_per_turn)
    except Exception as error:
        logger.opt(exception=error).critical(UNCAUGHT_EXCEPTION_MESSAGE)
        raise


def _play_from_command_line(
    api: Api[object], argv: Sequence[str] | None, *, race: Race, name: str | None, steps_per_turn: int
) -> Result:
    """Play the game `run_from_command_line` plays, and write how it went."""
    command_line_arguments = _CommandLineArguments(argv)
    command_line_arguments.log_arguments_not_used()
    if command_line_arguments.is_ladder_game:
        result, map_name = _play_ladder_game(
            api, command_line_arguments, race=race, name=name, steps_per_turn=steps_per_turn
        )
    else:
        result, map_name = _play_local_game(
            api, command_line_arguments, race=race, name=name, steps_per_turn=steps_per_turn
        )
    if command_line_arguments.result_file is not None:
        outcome = {
            "result": result.name,
            "map": map_name,
            "game_time": _game_time(api),
            "opponent_actual_race": _enemy_race_name(api),
        }
        command_line_arguments.result_file.write_text(json.dumps(outcome), encoding="utf-8")
    return result


def _play_ladder_game(
    api: Api[object],
    command_line_arguments: _CommandLineArguments,
    *,
    race: Race,
    name: str | None,
    steps_per_turn: int,
) -> tuple[Result, str | None]:
    """Join the ladder's game as `command_line_arguments` say, and return how it ended and the map's display name,
    `None` if the ladder closed the connection before the game began."""
    _log_ladder_zip(Path(sys.argv[0]).resolve().parent)
    try:
        result = run_ladder(
            api,
            race=race,
            name=name,
            host=command_line_arguments.ladder_server,
            port=command_line_arguments.game_port,
            start_port=command_line_arguments.start_port,
            enemy_ladder_id=command_line_arguments.opponent_id,
            steps_per_turn=steps_per_turn,
            realtime=command_line_arguments.realtime,
            record_to=command_line_arguments.record_file,
            save_replay_to=command_line_arguments.replay_file,
        )
    except ConnectionClosedError as closed:
        # A ladder ends a game early by closing the connection, as when either bot crashes or fails to start, and its
        # own result says whose fault it was (AvocaDOS, on the ladder).
        logger.warning("The ladder closed the connection before the game ended: {}", closed)
        result = Result.UNDECIDED
    try:
        return result, api.map.name
    except NotPlayingError:
        return result, None


def _log_ladder_zip(folder: Path) -> None:
    """Log the bot that the ladder zip's `ladder_zip.json` in `folder` records, with the version of sc2nachos, or that
    `folder` has none."""
    try:
        zipped_bot = ZippedBot.in_folder(folder)
    except ValueError as unreadable:
        logger.warning("The ladder zip's {} is unreadable: {}", ZippedBot.FILE_NAME, unreadable)
        return

    if zipped_bot is None:
        logger.info("Ladder zip: {} has no {}, sc2nachos {}", folder, ZippedBot.FILE_NAME, __version__)
    else:
        logger.info("{}", zipped_bot.log_message(__version__))


def _game_time(api: Api[object]) -> float | None:
    """The game seconds `api`'s game lasted, to the millisecond, `None` if it began none."""
    try:
        return round(api.time.seconds, 3)
    except NotPlayingError:
        return None


def _enemy_race_name(api: Api[object]) -> str | None:
    """The name of the race the enemy of `api`'s game played, `None` if it was never known, or the game had no
    enemy or never began."""
    try:
        race = api.enemy.race
    except (NotPlayingError, NoEnemyError):
        return None
    return None if race is None else race.name


def _play_local_game(
    api: Api[object],
    command_line_arguments: _CommandLineArguments,
    *,
    race: Race,
    name: str | None,
    steps_per_turn: int,
) -> tuple[Result, str]:
    """Play a local game against the built-in computer as `command_line_arguments` say, and return how it ended and
    the map file's name."""
    computer_opponent = command_line_arguments.create_computer_opponent()
    installation = Installation.find()
    if command_line_arguments.map_name is not None:
        map_file = MapFile.find(command_line_arguments.map_name, installation=installation)
    else:
        names = MapFile._names(installation)
        if not names:
            raise MapNotFoundError(f"{installation.maps} holds no maps to pick from")
        map_file = MapFile.find(random.choice(names), installation=installation)
    result = run_local(
        map_file,
        api,
        computer_opponent,
        race=race,
        name=name,
        steps_per_turn=steps_per_turn,
        realtime=command_line_arguments.realtime,
        time_limit=command_line_arguments.time_limit,
        record_to=command_line_arguments.record_file,
        save_replay_to=command_line_arguments.replay_file,
        installation=installation,
    )
    return result, map_file.name
