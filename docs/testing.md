# Testing a bot

A bot is tested without a game client in two ways: a test of code that reads units makes the units it needs
([making units for a unit test](#making-units-for-a-unit-test)), and the whole bot plays a recorded game. With one, it
can also play another api ([playing against another api](#playing-against-another-api)).

A bot runs from start to end with no game client by playing a recorded game. The bot is the player recorded, and its
handlers run on every recorded observation, a turn at each, whether the game was played stepped, `steps_per_turn` steps
apart, or in real time. `run_recording` plays a recording in one of two ways:
- **exactly**, by default, for a bot playing its own game back, as it asked then, with the game's own answers;
- **permissively**, for any bot, or one whose code has changed since, which makes the recording a smoke test that runs
  anywhere, CI included.

## Recording a game

Both runners take `record_to`, a file to write the whole conversation with the game to:

```python
run_local("PylonAIE_v4", api, Computer(Race.ZERG), race=Race.TERRAN, record_to="tests/games/pylon.sc2rec")
```

`run_from_command_line` takes the file as `--RecordFile`, in a ladder game too
([playing on the ladder](ladder.md#replays-recordings-and-results)). The file is complete once the runner returns; a
run killed before then leaves only part of it.

Record games of the bot itself for its tests: a game in which it builds, fights and loses units gives its code those
turns to run on. The corpus in NachOS's repository, `tests/corpus`, is NachOS's own test data and does not ship with
the package: a bare api that never acts, whose recorded side only ever has its townhall and workers.

A recording plays back only on a NachOS that asks the same kinds of question, in the same order, as the one that
recorded it, permissively too: NachOS's own requests, such as for the tables and each observation, are answered from the
file in turn. One recorded before NachOS came to ask otherwise raises `ProtocolError`, and is recorded again.

## Playing a bot's own game back exactly

```python
from sc2nachos import run_recording

from my_bot import api

run_recording("games/ladder.sc2rec", api, enemy_ladder_id="5a1f")
```

The bot must ask what it asked when the game was recorded, in the same order, so it must read what it read then, its
own files included, and it gets the game's own answers: to its commands, its queries and everything else. That
reproduces a crash as it happened, its handler's exception raising out of `run_recording` as out of the game. A
request of another kind than the recording holds next raises `ProtocolError`; only the kind of each request is
checked, not its contents. The game is created and played in real time as recorded.

`run_recording(recording, api, *, permissive=False, time_limit=None, enemy_ladder_id=None, save_replay_to=None)`
returns how the recorded game ended for the player recorded, or `TIE` at `time_limit`. The three keywords must be what
the game was played with:
- `time_limit`, without which a game its time limit ended raises `ProtocolError` at its end;
- `enemy_ladder_id`, without which a bot that reads `api.enemy.ladder_id` reads `None`;
- `save_replay_to`, without which a game the bot left after saving its replay raises at the leave. Given, it holds the
  replay recorded.

A game cut short by its connection closing, as a ladder closes it when either bot crashes, plays back up to the close
and then raises `ProtocolError`: the recording holds no answer to the request the close cut off. A replay played back
by `run_replay` or `open_replay` and recorded plays back exactly too, as the player it was played for, through
`run_recording` for an api, or `open_replay_recording` for a tool that reads the observations itself
([playing back a replay](replays.md#playing-it-back-again-with-no-game)).

Underneath, `run_recording` plays the file through a `PlaybackTransport`.

## Playing any bot through a recording

An api plays one game, so a bot's tests play each recording in a process of its own, where the bot's modules load
afresh with an api of their own:

```python
# tests/play_recording.py
import sys

from sc2nachos import run_recording

from my_bot import api

run_recording(sys.argv[1], api, permissive=True)
```

```python
# tests/test_recorded_games.py
import subprocess
import sys
from pathlib import Path

import pytest

_PLAYER = Path(__file__).with_name("play_recording.py")


@pytest.mark.parametrize("recording", sorted(Path(__file__).with_name("games").glob("*.sc2rec")))
def test_the_bot_plays_a_whole_recorded_game(recording: Path) -> None:
    played = subprocess.run([sys.executable, str(_PLAYER), str(recording)], capture_output=True, text=True)
    assert played.returncode == 0, played.stderr
```

A handler's exception ends the process, and its traceback is in `played.stderr`.

With `permissive=True`, it returns `UNDECIDED` if the recording stops before the game's end, as one made with a time
limit does, and `DEFEAT` if the bot leaves first. The bot sees the game as recorded, whatever it does: its commands
change nothing that comes after them. A game an older version of the bot played still tests a newer one: where the newer
one decides otherwise, it sees what the older one did. What it asks of the game of its own accord is answered as if the
game had answered:
- **Commands, the camera and chat** are accepted: every command reads as sent, and `api.action_failures` stays empty.
- **Debug requests** are accepted, and draw nothing.
- **`api.pathing.query_distance` and `query_distances`** answer the straight line between each pair of ends, from a
  unit where the last observation had it.
- **`api.pathing.grid`** is the grid as last recorded: the one from the start, unless the recorded bot read the grid
  itself.
- **No replay is saved**: a recording holds none, and `Api.play` logs a save asked of it as failed.

A query for abilities or placements through `api.client.query` raises `ProtocolError`, as does anything else the
recording holds no answer to.

Underneath, `run_recording` plays the file through a `PermissivePlaybackTransport`.

## Making units for a unit test

`MadeUpUnits` makes units as NachOS makes them in a game, from the reports of one observation after another, so the
code under test reads the same `Unit` and `OwnUnit` objects it reads in a game:

```python
from sc2nachos.ids import UnitTypeId
from sc2nachos.testing import MadeUpUnits, UnitReport
from sc2nachos.units import Alliance


def test_the_marine_targets_the_nearer_zergling() -> None:
    marine, near_zergling, far_zergling = MadeUpUnits().observe(
        UnitReport(1, UnitTypeId.MARINE, at=(10, 10)),
        UnitReport(2, UnitTypeId.ZERGLING, at=(13, 10), alliance=Alliance.ENEMY),
        UnitReport(3, UnitTypeId.ZERGLING, at=(20, 10), alliance=Alliance.ENEMY),
    )
    assert pick_target(marine, [near_zergling, far_zergling]) is near_zergling
```

- **A `UnitReport`** is this player's finished unit in sight unless its fields say otherwise, and each field reads back
  as the unit's property of the same name. Health, shield and energy read zero unless given, and each maximum reads as
  its value. An order is the ability and its target, and its progress if any: `(AbilityId.MOVE, (20, 10))`, aimed at a
  point, at another unit's report, at a tag, or at `None`.
- **`observe`** returns the units of its reports in their order. A report under a tag seen before is of the same unit,
  read anew: `dataclasses.replace(report, at=(12, 10))` moves it, at the velocity the steps between give. A unit not
  reported again is no longer listed, `dead` reports units dead, and `units` lists every unit of the latest
  observation. Each observation is a step after the one before unless `step` says otherwise.
- **The game's data** the units read their types from is by default that of build 75689, StarCraft II 4.10 for Linux,
  which NachOS ships, read afresh in about 15 ms for each `MadeUpUnits`. `load_game_data(base_build=75689)` reads it
  once for many, and raises `ValueError` for a build NachOS ships no data of. A test may pass game data of its own.

The units belong to no game: there is no map and no event, and nothing is sent. What the code under test commands
goes into `made_up.staged_commands`, as a turn's goes into `api.staged_commands`, and stays there, every command
since the units were made up:

```python
def test_the_marine_attacks_the_nearer_zergling() -> None:
    made_up = MadeUpUnits()
    marine, near_zergling, far_zergling = made_up.observe(
        UnitReport(1, UnitTypeId.MARINE, at=(10, 10)),
        UnitReport(2, UnitTypeId.ZERGLING, at=(13, 10), alliance=Alliance.ENEMY),
        UnitReport(3, UnitTypeId.ZERGLING, at=(20, 10), alliance=Alliance.ENEMY),
    )
    attack_the_nearest(marine, [near_zergling, far_zergling])
    (command,) = marine.staged_commands
    assert command.target is near_zergling
```

Code that reads the api is tested by playing a recorded game, as above.

## Playing against another api

`run_local` plays an api against another one, which needs StarCraft II installed:

```python
from sc2nachos import AbilityId, Api, ApiOpponent, Race, run_local
from sc2nachos.events import TurnEvent

from my_bot import api

enemy_api = Api()


@enemy_api.on(TurnEvent, once=True)
def rush(_: TurnEvent) -> None:
    enemy_api.units.own.workers.command(AbilityId.ATTACK, target=enemy_api.map.opponent_start_locations[0])


result = run_local("PylonAIE_v4", api, ApiOpponent(enemy_api, race=Race.PROTOSS), race=Race.TERRAN)
```

Each api plays on a game client of its own, which takes about 1 GB of memory. `steps_per_turn`, `realtime`, `time_limit`
and `window` are for both, and `ApiOpponent` takes the opponent's `name`, `record_to` and `save_replay_to`.

`run_local` returns how the game ended for `api`, once both have ended. The opponent reads its own result in its
`GameEndEvent`. However one side's game ends, the other's ends too:
- **An api that leaves the game** loses it, and the other wins a step or two later.
- **An api that raises** leaves the game, so the other wins it. Then `run_local` raises the exception, either api's; if
  both raised, it raises `api`'s and logs the opponent's.
- **The time limit** is a tie for both.
- **A lost connection**, such as a game client that died, raises `ConnectionClosedError`, and the other's client is
  stopped.

The two share one process:
- Their handlers take turns on the processor, so a slow one slows both, and their logs mix.
- Both are `Api` instances, so a bot whose modules share one api made at import can play another bot this way, but not
  itself.
