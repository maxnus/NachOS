"""Fakes and builders shared by the tests that run the library without a game."""

import dataclasses
import importlib.util
import lzma
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from importlib import resources
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy
from s2clientprotocol import common_pb2, data_pb2, debug_pb2, error_pb2, raw_pb2, sc2api_pb2, score_pb2
from websocket import WebSocketConnectionClosedException

from sc2nachos import GameTime
from sc2nachos.api._game import _chat_event_types_by_player, _Game
from sc2nachos.camera import Camera
from sc2nachos.commands._command_book import CommandBook
from sc2nachos.debug import DebugCommands
from sc2nachos.events import (
    AlertEvent,
    EnemyUnitCloakChangedEvent,
    EnemyUnitDamagedEvent,
    EnemyUnitDiedEvent,
    EnemyUnitEnergyLostEvent,
    EnemyUnitEnteredSightEvent,
    EnemyUnitFirstSeenEvent,
    EnemyUnitGainedBuffEvent,
    EnemyUnitLeftSightEvent,
    EnemyUnitLostBuffEvent,
    EnemyUnitTypeChangedEvent,
    Event,
    EventFilter,
    NeutralUnitDiedEvent,
    OpponentChatEvent,
    OwnActionEvent,
    OwnChatEvent,
    OwnConstructionFinishedEvent,
    OwnConstructionStartedEvent,
    OwnUnitBecameIdleEvent,
    OwnUnitCloakChangedEvent,
    OwnUnitCreatedEvent,
    OwnUnitDamagedEvent,
    OwnUnitDiedEvent,
    OwnUnitEnergyLostEvent,
    OwnUnitGainedBuffEvent,
    OwnUnitLostBuffEvent,
    OwnUnitTypeChangedEvent,
    OwnUpgradeFinishedEvent,
    OwnUpgradeStartedEvent,
    OwnUpgradeStoppedEvent,
    OwnWarpInFinishedEvent,
    OwnWarpInStartedEvent,
    UnitAllianceChangedEvent,
    UnitFoundDeadEvent,
)
from sc2nachos.events._event_bus import _EventBus
from sc2nachos.gamedata import GameData
from sc2nachos.gamemap import Expansion, GameMap, StartLocation
from sc2nachos.geometry import Point
from sc2nachos.ids import UnitTypeId
from sc2nachos.ids._id_enum import IdEnum
from sc2nachos.match import Enemy, Player, Race, Result
from sc2nachos.pathing import Pathing
from sc2nachos.placement import PlacementGrids
from sc2nachos.protocol import Client, Exchange, Recording, RecordingTransport, Status
from sc2nachos.state._state import _State
from sc2nachos.units import Alliance, Unit, Units, Visibility
from sc2nachos.units._tracking import _Tracker
from sc2nachos.vision import Vision


class FakeTransport:
    """A `Transport` that returns prepared responses in order and records every request."""

    def __init__(self, *responses: sc2api_pb2.Response) -> None:
        self.requests: list[sc2api_pb2.Request] = []
        self.closed = False
        self._responses = deque(responses)

    def request(self, request: sc2api_pb2.Request) -> sc2api_pb2.Response:
        self.requests.append(request)
        if not self._responses:
            raise AssertionError("the client asked more of the transport than the test prepared")
        return self._responses.popleft()

    def close(self) -> None:
        self.closed = True


class ScriptedGame:
    """A game that answers every request by its kind: the map `game_info`, or `make_game_info`'s; the tables `data`, or
    none; an observation from `observations` in turn, the last ending the game in a victory; and success for every
    action and debug command. It records every request."""

    def __init__(
        self,
        observations: Sequence[sc2api_pb2.ResponseObservation],
        *,
        game_info: sc2api_pb2.ResponseGameInfo | None = None,
        data: sc2api_pb2.ResponseData | None = None,
    ) -> None:
        self.observations = deque(observations)
        self.requests: list[sc2api_pb2.Request] = []
        self.info = make_game_info() if game_info is None else game_info
        self.data = sc2api_pb2.ResponseData() if data is None else data

    def request(self, request: sc2api_pb2.Request) -> sc2api_pb2.Response:
        self.requests.append(request)
        match request.WhichOneof("request"):
            case "join_game":
                return make_response(join_game=sc2api_pb2.ResponseJoinGame(player_id=1))
            case "game_info":
                return make_response(game_info=self.info)
            case "data":
                return make_response(data=self.data)
            case "observation":
                observation = self.observations.popleft()
                if not self.observations:
                    observation.player_result.add(player_id=1, result=Result.VICTORY.value)
                return make_response(Status.ENDED if not self.observations else Status.IN_GAME, observation=observation)
            case "step":
                return make_response(step=sc2api_pb2.ResponseStep())
            case "action":
                results = [error_pb2.Success] * len(request.action.actions)
                return make_response(action=sc2api_pb2.ResponseAction(result=results))
            case "debug":
                return make_response(debug=sc2api_pb2.ResponseDebug())
            case other:
                raise AssertionError(f"the test game was asked for {other}")

    def close(self) -> None: ...

    def joined(self) -> Client:
        """A client over this game, joined as player one."""
        client = Client(self)
        client.join_game(Race.TERRAN)
        return client

    def commands_by_turn(self) -> list[list[raw_pb2.ActionRawUnitCommand]]:
        """The unit commands each turn sent, by the observation the turn read, counting from the first."""
        commands: list[list[raw_pb2.ActionRawUnitCommand]] = []
        for request in self.requests:
            if request.HasField("observation"):
                commands.append([])
            elif request.HasField("action"):
                commands[-1] += [
                    action.action_raw.unit_command
                    for action in request.action.actions
                    if action.action_raw.HasField("unit_command")
                ]
        return commands


def shipped_game_data() -> sc2api_pb2.ResponseData:
    """The game's answer to `RequestData` that `sc2nachos.testing` ships, build 75689's."""
    shipped_file = resources.files("sc2nachos.testing").joinpath("game_data_75689.binpb.xz")
    return sc2api_pb2.ResponseData.FromString(lzma.decompress(shipped_file.read_bytes()))


class FakeWebSocket:
    """The three methods `WebSocketTransport` uses, over prepared payloads, or raising `failure` from `recv`; once
    closed, it refuses to send."""

    def __init__(self, *payloads: str | bytes, failure: Exception | None = None) -> None:
        self.sent: list[bytes] = []
        self.closed = False
        self._payloads: deque[str | bytes] = deque(payloads)
        self._failure = failure

    def send_binary(self, payload: bytes) -> int:
        if self.closed:
            raise WebSocketConnectionClosedException("socket is already closed.")
        self.sent.append(payload)
        return len(payload)

    def recv(self) -> str | bytes:
        if self._failure is not None:
            raise self._failure
        if not self._payloads:
            raise WebSocketConnectionClosedException("Connection to remote host was lost.")
        return self._payloads.popleft()

    def close(self, *, timeout: float | None = 3) -> None:
        self.closed = True


TOOLS = Path(__file__).parents[1] / "tools"


def load_tool(name: str) -> ModuleType:
    """The module `tools/<name>.py`, loaded by path since `tools` is not a package. One that imports another tool, as
    a sweep imports `_sandbox`, needs `TOOLS` on `sys.path`."""
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_response(status: Status | None = Status.IN_GAME, **fields: Any) -> sc2api_pb2.Response:
    """A response with `fields`, and `status` unless that is `None`."""
    response = sc2api_pb2.Response(**fields)
    if status is not None:
        response.status = status.value
    return response


def make_bits(*rows: str, drawn: str = "#") -> common_pb2.ImageData:
    """A one-bit image from `rows` of characters, top row first, set where the character is in `drawn`."""
    bits = [char in drawn for row in reversed(rows) for char in row]
    size = common_pb2.Size2DI(x=len(rows[0]), y=len(rows))
    return common_pb2.ImageData(bits_per_pixel=1, size=size, data=numpy.packbits(bits).tobytes())


def make_bytes(*rows: list[int]) -> common_pb2.ImageData:
    """A one-byte image from `rows` of values, top row first."""
    data = bytes(value for row in reversed(rows) for value in row)
    return common_pb2.ImageData(bits_per_pixel=8, size=common_pb2.Size2DI(x=len(rows[0]), y=len(rows)), data=data)


def make_game_info(
    *rows: str,
    playable: tuple[int, int, int, int] | None = None,
    heights: common_pb2.ImageData | None = None,
    start_locations: tuple[tuple[float, float], ...] = (),
    players: Iterable[sc2api_pb2.PlayerInfo] | None = None,
) -> sc2api_pb2.ResponseGameInfo:
    """A map drawn in `rows`, top row first, or eight by eight of open ground, in a game of `players`, or of
    `PLAYER_ID` playing Terran against a Zerg computer, `ENEMY_ID`.

    `#` is open ground, `~` is pathable but not buildable, `=` is buildable but not pathable, as the ground under rocks
    is, and `.` is neither. The whole map is playable unless `playable` gives a smaller area as `(x0, y0, x1, y1)`,
    and flat unless `heights` is given.
    """
    rows = rows or ("#" * 8,) * 8
    width, height = len(rows[0]), len(rows)
    x0, y0, x1, y1 = playable or (0, 0, width, height)
    return sc2api_pb2.ResponseGameInfo(
        map_name="Somewhere",
        start_raw=raw_pb2.StartRaw(
            map_size=common_pb2.Size2DI(x=width, y=height),
            pathing_grid=make_bits(*rows, drawn="#~"),
            placement_grid=make_bits(*rows, drawn="#="),
            terrain_height=heights or make_bytes(*([128] * width for _ in range(height))),
            playable_area=common_pb2.RectangleI(p0=common_pb2.PointI(x=x0, y=y0), p1=common_pb2.PointI(x=x1, y=y1)),
            start_locations=[common_pb2.Point2D(x=x, y=y) for x, y in start_locations],
        ),
        player_info=_AGAINST_THE_COMPUTER if players is None else players,
    )


def make_observation(
    game_loop: int = 0,
    *results: tuple[int, Result],
    units: Iterable[raw_pb2.Unit] = (),
    dead: Iterable[int] = (),
    score: score_pb2.Score | None = None,
    common: sc2api_pb2.PlayerCommon | None = None,
    upgrades: Iterable[int] = (),
    visibility: common_pb2.ImageData | None = None,
    creep: common_pb2.ImageData | None = None,
    effects: Iterable[raw_pb2.Effect] = (),
    chat: Iterable[tuple[int, str]] = (),
    actions: Iterable[sc2api_pb2.Action] = (),
    action_errors: Iterable[sc2api_pb2.ActionError] = (),
    alerts: Iterable[sc2api_pb2.Alert.ValueType] = (),
    camera: tuple[float, float] = (0.0, 0.0),
) -> sc2api_pb2.ResponseObservation:
    """An observation at `game_loop` with `units`, the tags of the `dead`, the `results` if the game is over, and the
    rest of what an observation reports. `chat` holds each message as the sender's player id and the text."""
    raw = raw_pb2.ObservationRaw(
        player=raw_pb2.PlayerRaw(
            upgrade_ids=[game_id_of(upgrade) for upgrade in upgrades], camera=common_pb2.Point(x=camera[0], y=camera[1])
        ),
        units=units,
        map_state=raw_pb2.MapState(visibility=visibility, creep=creep),
        event=raw_pb2.Event(dead_units=dead),
        effects=effects,
    )
    observation = sc2api_pb2.Observation(
        game_loop=game_loop, player_common=common, score=score, raw_data=raw, alerts=alerts
    )
    return sc2api_pb2.ResponseObservation(
        actions=actions,
        action_errors=action_errors,
        chat=[sc2api_pb2.ChatReceived(player_id=player, message=text) for player, text in chat],
        observation=observation,
        player_result=[sc2api_pb2.PlayerResult(player_id=player, result=result.value) for player, result in results],
    )


def game_id_of(game_id_or_member: int) -> int:
    """The game's id for a member of a curated id enum, and any other number as it is: what a message of the game's
    holds, where a test names it by either."""
    return game_id_or_member.game_id if isinstance(game_id_or_member, IdEnum) else int(game_id_or_member)


def make_order(
    ability: int, *, progress: float = 0.0, at: tuple[float, float] | None = None, at_unit_tag: int | None = None
) -> raw_pb2.UnitOrder:
    """An order a unit shows, `progress` along, aimed at the point `at` or at the unit of `at_unit_tag` if given."""
    order = raw_pb2.UnitOrder(ability_id=game_id_of(ability), progress=progress)
    if at is not None:
        order.target_world_space_pos.x, order.target_world_space_pos.y = at
    if at_unit_tag is not None:
        order.target_unit_tag = at_unit_tag
    return order


def make_unit(
    tag: int,
    unit_type: int = UnitTypeId.MARINE,
    *,
    at: tuple[float, float] = (10.0, 10.0),
    alliance: Alliance = Alliance.OWN,
    visibility: Visibility = Visibility.VISIBLE,
    **fields: Any,
) -> raw_pb2.Unit:
    """A unit as the game reports it: this player's marine, in sight, unless the arguments say otherwise. Its type and
    its `buff_ids` are game ids or members of the curated enums."""
    if "buff_ids" in fields:
        fields["buff_ids"] = [game_id_of(buff) for buff in fields["buff_ids"]]
    return raw_pb2.Unit(
        tag=tag,
        unit_type=game_id_of(unit_type),
        pos=common_pb2.Point(x=at[0], y=at[1]),
        alliance=alliance.value,
        display_type=visibility.value,
        **fields,
    )


# The player a game `played` builds plays as, and the one observer it has.
PLAYER_ID = 1
ENEMY_ID = 2
OBSERVER_ID = 3
# This player in a game `played` builds, as against the computer of `make_game_info`.
PLAYER = Player(id=PLAYER_ID, race=Race.TERRAN, requested_race=Race.TERRAN, name=None)
_AGAINST_THE_COMPUTER = (
    sc2api_pb2.PlayerInfo(
        player_id=PLAYER_ID,
        type=sc2api_pb2.PlayerType.Participant,
        race_requested=common_pb2.Race.Terran,
        race_actual=common_pb2.Race.Terran,
    ),
    sc2api_pb2.PlayerInfo(
        player_id=ENEMY_ID,
        type=sc2api_pb2.PlayerType.Computer,
        race_requested=common_pb2.Race.Zerg,
        difficulty=sc2api_pb2.Difficulty.VeryEasy,
    ),
)


def make_enemy(game_data: GameData) -> Enemy:
    """The Zerg computer of `make_game_info`, as a game of `game_data` reads it."""
    return Enemy(
        player_id=ENEMY_ID, requested_race=Race.ZERG, name=None, race=Race.ZERG, ladder_id=None, game_data=game_data
    )


def make_tracker(game_data: GameData) -> _Tracker:
    """A tracker of a game of `game_data` against `make_enemy`'s enemy, its orders in a book of its own."""
    return _Tracker(game_data, make_enemy(game_data), command_book=CommandBook(game_data))


def require_enemy(enemy: Enemy | None) -> Enemy:
    """`enemy`, which a game of two players always has."""
    assert enemy is not None, "the game has no other player"
    return enemy


_WITH_AN_OBSERVER = sc2api_pb2.ResponseGameInfo(
    player_info=[sc2api_pb2.PlayerInfo(player_id=OBSERVER_ID, type=sc2api_pb2.PlayerType.Observer)]
)

# Every event a turn can report, in the order it reports them, but `EnemyRaceKnownEvent`, which comes once a game,
# first of its turn's events.
HAPPENINGS: tuple[type[Event], ...] = (
    OwnUnitCreatedEvent,
    EnemyUnitFirstSeenEvent,
    OwnUnitTypeChangedEvent,
    EnemyUnitTypeChangedEvent,
    UnitAllianceChangedEvent,
    OwnConstructionStartedEvent,
    OwnWarpInStartedEvent,
    OwnConstructionFinishedEvent,
    OwnWarpInFinishedEvent,
    OwnUpgradeStartedEvent,
    OwnUpgradeStoppedEvent,
    OwnUpgradeFinishedEvent,
    OwnUnitDamagedEvent,
    EnemyUnitDamagedEvent,
    OwnUnitEnergyLostEvent,
    EnemyUnitEnergyLostEvent,
    OwnUnitCloakChangedEvent,
    EnemyUnitCloakChangedEvent,
    OwnUnitGainedBuffEvent,
    EnemyUnitGainedBuffEvent,
    OwnUnitLostBuffEvent,
    EnemyUnitLostBuffEvent,
    EnemyUnitEnteredSightEvent,
    EnemyUnitLeftSightEvent,
    OwnUnitBecameIdleEvent,
    OwnUnitDiedEvent,
    EnemyUnitDiedEvent,
    NeutralUnitDiedEvent,
    UnitFoundDeadEvent,
    OwnActionEvent,
    OwnChatEvent,
    OpponentChatEvent,
    AlertEvent,
)


def record(events: _EventBus, *event_types: type[Event] | EventFilter[Any]) -> list[Any]:
    """A list that collects every event of `event_types`, or matching the filters, handed out from now on, each once
    though several of them take it: a kind and its base."""
    seen: list[Any] = []

    def keep(event: Event) -> None:
        # Handlers of one priority, as these all are, are handed an event one after another.
        if not seen or seen[-1] is not event:
            seen.append(event)

    for event_type in event_types:
        events.on(event_type)(lambda event: keep(event))
    return seen


def make_tables(
    *units: data_pb2.UnitTypeData,
    abilities: Iterable[data_pb2.AbilityData] = (),
    upgrades: Iterable[data_pb2.UpgradeData] = (),
) -> GameData:
    """Game data with a row for each of `units`, each of `abilities` and each of `upgrades`."""
    return GameData(sc2api_pb2.ResponseData(units=units, abilities=abilities, upgrades=upgrades))


def played(
    game: _Game | None,
    client: Client,
    game_map: GameMap,
    tracker: _Tracker,
    observation: sc2api_pb2.ResponseObservation,
    events: _EventBus,
    *,
    player: Player = PLAYER,
) -> _Game:
    """Feed `observation` to `game` and hand its events to `events`, as `Api.play` does each turn. With `game` as
    `None`, first build a game over `tracker` the way `_Game.start` does, without asking the client, played as
    `PLAYER_ID` with `OBSERVER_ID` watching, its orders in the tracker's order book."""
    step = observation.observation.game_loop
    if game is None:
        tracker.update(observation.observation.raw_data, step)
        present_units = tracker.unit_tracker.present
        command_book = tracker.command_book
        state = _State(observation, tracker, game_map)
        expansions = Expansion._find_all(game_map, tracker.unit_tracker)
        if tracker.enemy is not None:
            tracker.enemy._learn_start_locations(StartLocation._find_at_opponent_starts(expansions, game_map))
        game = _Game(
            client=client,
            game_map=game_map,
            expansions=expansions,
            game_data=tracker.game_data,
            player=dataclasses.replace(
                player, _start_location=StartLocation._find_at(expansions, game_map.start_location)
            ),
            enemy=tracker.enemy,
            tracker=tracker,
            command_book=command_book,
            observation=observation,
            state=state,
            placement=PlacementGrids._build_at_start(
                game_map,
                present_units=present_units,
                state=state,
                step=step,
                game_data=tracker.game_data,
                command_book=command_book,
            ),
            vision=Vision._build_at_start(game_map, state=state, step=step),
            pathing=Pathing(client),
            camera=Camera._from_player(observation.observation.raw_data.player),
            debug=DebugCommands(client, game_map, opponent_id=None, step=step),
            _chat_event_types=_chat_event_types_by_player(_WITH_AN_OBSERVER, PLAYER_ID),
            step=step,
            time=GameTime(steps=step),
        )
        game._read(observation, step)
    else:
        game._take_in(observation, step)
    events._set_time(GameTime(steps=step))
    events._hand_out(game.report(events))
    return game


def write_recording(path: Path, exchanges: Iterable[Exchange]) -> Recording:
    """A recording at `path` of `exchanges`."""
    exchanges = list(exchanges)
    recorder = RecordingTransport(FakeTransport(*(exchange.response for exchange in exchanges)), path)
    for exchange in exchanges:
        recorder.request(exchange.request)
    recorder.close()
    return recorder.recording


def recorded_observations(recording: Recording) -> list[sc2api_pb2.ResponseObservation]:
    """Every observation in `recording`, in order."""
    return [exchange.response.observation for exchange in recording if exchange.response.HasField("observation")]


def make_client(*responses: sc2api_pb2.Response) -> tuple[Client, FakeTransport]:
    """A client over a transport that will answer `responses`, and that transport."""
    transport = FakeTransport(*responses)
    return Client(transport), transport


class RealGame:
    """A game against the computer, stepped by hand, with its units tracked and each observation's events handed to
    `events`."""

    def __init__(self, client: Client, player: int, events: _EventBus | None = None) -> None:
        self.client = client
        self.player = player
        self.events = events or _EventBus()
        info = client.game_info()
        self.map = GameMap._from_game(info, client.observation())
        self.own_player = Player._from_game(info, player, start_location=None)
        game_data = GameData(client.game_data())
        self.enemy = Enemy._from_game(info, player, game_data=game_data)
        self.tracker = _Tracker(game_data, self.enemy, command_book=CommandBook(game_data))
        self.game: _Game | None = None
        self.state = self._observe()

    def _observe(self) -> _State:
        response = self.client.observation()
        self.step = response.observation.game_loop
        self.game = played(
            self.game, self.client, self.map, self.tracker, response, self.events, player=self.own_player
        )
        return self.game.state

    def turn(self, steps: int) -> Units[Unit[Any]]:
        """Let `steps` pass, then observe."""
        self.client.step(steps)
        self.state = self._observe()
        return self.tracker.unit_tracker.present

    def debug(self, *commands: debug_pb2.DebugCommand) -> None:
        self.client.debug(commands)

    def create(self, unit_type: UnitTypeId, at: Point, *, owner: int | None = None) -> debug_pb2.DebugCommand:
        """A debug command that creates a `unit_type` at `at`, owned by this player unless `owner` says otherwise."""
        position = common_pb2.Point2D(x=at.x, y=at.y)
        unit = debug_pb2.DebugCreateUnit(
            unit_type=unit_type.game_id, owner=owner or self.player, pos=position, quantity=1
        )
        return debug_pb2.DebugCommand(create_unit=unit)

    def kill(self, *units: Unit[Any]) -> debug_pb2.DebugCommand:
        return debug_pb2.DebugCommand(kill_unit=debug_pb2.DebugKillUnit(tag=[unit.tag for unit in units]))

    def order(self, ability: int, unit: Unit[Any], *, target: Unit[Any] | Point | None = None) -> None:
        command = raw_pb2.ActionRawUnitCommand(ability_id=game_id_of(ability), unit_tags=[unit.tag])
        if isinstance(target, Point):
            command.target_world_space_pos.x, command.target_world_space_pos.y = target
        elif target is not None:
            command.target_unit_tag = target.tag
        self.client.act([sc2api_pb2.Action(action_raw=raw_pb2.ActionRaw(unit_command=command))])

    def newest(self, unit_type: UnitTypeId) -> Unit[Any]:
        """The newest unit of `unit_type`, by id."""
        return max(self.tracker.unit_tracker.present.of_type(unit_type), key=lambda unit: unit.id)

    def open_ground(self, near: Point, *, size: int = 2) -> Point:
        """The center of the buildable `size` by `size` square nearest `near`."""
        placement = self.map.placement
        center = near.snapped(step=1) + ((0.5, 0.5) if size % 2 else (0.0, 0.0))
        half = (size - 1) / 2
        offsets = [(dx - half, dy - half) for dx in range(size) for dy in range(size)]
        for reach in range(12):
            for dx in range(-reach, reach + 1):
                for dy in range(-reach, reach + 1):
                    spot = center + (dx, dy)
                    if all(placement[spot + offset] for offset in offsets):
                        return spot
        raise AssertionError(f"no open ground near {near}")


PYLON_CORPUS_GAME = Path(__file__).parent / "corpus" / "PylonAIE_v4-TvZ.sc2rec"


def pylon_game_stopped_after(observations: int) -> Iterator[Exchange]:
    """The exchanges of the corpus game on Pylon as a recording of it holds them if it stopped after `observations`,
    as one made with a time limit does: its last observation, then leaving the game and quitting."""
    observations_kept = 0
    for exchange in Recording(PYLON_CORPUS_GAME):
        asked_kind = exchange.request.WhichOneof("request")
        if observations_kept < observations or asked_kind in ("leave_game", "quit"):
            observations_kept += asked_kind == "observation"
            yield exchange


def last_recorded_step(recording: Recording) -> int:
    """The step of the last observation in `recording`."""
    return recorded_observations(recording)[-1].observation.game_loop


class ClientStarted(Exception):
    """Raised where a client would have started."""
