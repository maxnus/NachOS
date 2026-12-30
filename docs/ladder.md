# Playing on the ladder

A ladder such as [AI Arena](https://aiarena.net) starts the game client itself, creates the match, and then runs your
bot's script with the client's address on the command line. One script serves the ladder and your own local games:

```python
# run.py
from sc2nachos import Race, run_from_command_line

from my_bot import api

if __name__ == "__main__":
    run_from_command_line(api, race=Race.TERRAN, name="MyBot", steps_per_turn=2)
```

Given the ladder's `--GamePort`, `run_from_command_line` joins the ladder's game. Without it, it plays a local game
against the built-in computer, with the arguments [the match workflow](github-actions.md#1-a-game-script) passes:
`--ComputerRace`, `--ComputerDifficulty` and `--ComputerBuild` as NachOS's member names, `--Map` and `--TimeLimit`.
The names follow the ladder's, and `--RealTime` plays either kind of game in real time. `steps_per_turn` is yours to
choose in the script: the command line never sets it.

## What the ladder passes

| Argument | What NachOS does with it |
|---|---|
| `--LadderServer` | the client's host, 127.0.0.1 if not given |
| `--GamePort` | the client's port; with it, the game is the ladder's |
| `--StartPort` | the ports the game's players connect on; a game against the built-in computer has none |
| `--OpponentId` | the ladder's id for your opponent, read as `api.enemy.ladder_id` |
| `--RealTime` | plays the game in real time, as the ladder created it |
| `--ComputerOpponent`, `--ComputerRace`, `--ComputerDifficulty` | nothing in a ladder game, which the ladder has created, whatever form their values take |

`api.enemy.ladder_id` is the one way to tell opponents apart: it stays the same in every game against the same bot,
while `api.enemy.name` reads `None` wherever the game gives no name, as in every game seen so far
([game behavior](reference/game-behavior/protocol.md#launching-maps-and-players)). Outside a ladder game, `ladder_id` is
`None`.

## Your own arguments

`run_from_command_line` reads only the arguments above and the match workflow's, and leaves any other for you,
listing it in the log. Read yours before the game into settings of your own, which your handlers read when they run:

```python
# my_bot/settings.py
from dataclasses import dataclass


@dataclass
class Settings:
    """The bot's own settings, read from the command line before the game."""

    build: str | None = None
    debug: bool = False


settings = Settings()
```

```python
# my_bot/opening.py, one of the modules that load with my_bot
from sc2nachos.events import TurnEvent

from my_bot import api
from my_bot.settings import settings


@api.on(TurnEvent, once=True)
def announce_the_build(event: TurnEvent) -> None:
    api.chat(f"Playing {settings.build or 'the usual build'}")
```

```python
# run.py
from argparse import ArgumentParser

from sc2nachos import Race, run_from_command_line

from my_bot import api
from my_bot.settings import settings

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--build")
    parser.add_argument("--debug", action="store_true")
    parser.parse_known_args(namespace=settings)
    run_from_command_line(api, race=Race.TERRAN, name="MyBot")
```

`parse_known_args(namespace=settings)` sets each argument given on `settings`, and leaves the dataclass's default for
one that is not. A bot built of objects can hand them the settings instead, each subscribing its own handlers with
`api.subscribe(self)` ([subscribing](events.md#subscribing)).

An argument of the other kind of game, such as `--Map` given to a ladder game, is logged as ignored.

## Replays, recordings and results

`--ReplayFile` saves the game's replay there, however the game ends: at its end, before leaving it when the bot calls
`api.leave_game()`, and after a handler raises. The ladder keeps its own replays, so this is for your own runs.
`--ResultFile` writes the result as JSON, as for [the match workflow](github-actions.md#1-a-game-script), with the
map's display name in a ladder game, where no map file is known, and `UNDECIDED` for one whose connection the ladder
closed before it ended.

`--RecordFile` records the whole conversation with the game there, as `record_to` does, so that `run_recording` can
play the bot through the game again exactly, with no game client, and reproduce a handler's exception as it was raised
([testing](testing.md#playing-a-bots-own-game-back-exactly)). The ladder passes only its own arguments, so a script
that records its ladder games adds this one to those it hands over, naming a file in a folder the ladder keeps, such as
AI Arena's `data`:

```python
# run.py
import sys

from sc2nachos import Race, run_from_command_line

from my_bot import api

if __name__ == "__main__":
    run_from_command_line(api, [*sys.argv[1:], "--RecordFile", "data/last_game.sc2rec"], race=Race.TERRAN)
```

The folder must exist: if it does not, the run raises `FileNotFoundError` before it joins the game, so the bot never
plays it. The file is overwritten by the next game, and complete once `run_from_command_line` returns or raises; a run
killed before then leaves only part of it.

To play a ladder game back, give `run_recording` the ladder's `--OpponentId` as `enemy_ladder_id`, since the recording
does not hold it, and `save_replay_to` if the game was given `--ReplayFile`. The bot must also read what it read then,
such as its own files in `data`, or it asks something else and the playback raises `ProtocolError`. A game the ladder
closed plays back up to the close, then raises `ProtocolError` where the run returned `Result.UNDECIDED`: the recording
holds no answer to the request the close cut off.

A ladder game has no time limit. A bot ends one early only by leaving it, with `api.leave_game()`, which concedes it.
A ladder may end one early by closing the connection, as AvocaDOS has seen when a bot crashes or fails to start: the
run logs a warning and its result is `Result.UNDECIDED`, leaving the ladder's own result to say whose fault it was.

## What a ladder game logs

At the start of a ladder game, `run_from_command_line` logs the bot the zip records in its `ladder_zip.json`, beside
`run.py`, which the zip builder writes, with the NachOS it plays on:

```
Ladder zip: {"name": "MyBot", "version": "1.4.0", "packages": ["my_bot"]}, sc2nachos 0.13.0
```

An exception that escapes the game, a ladder's or a local one, is logged at critical with its traceback, `The game
ended on an exception nothing caught`, and raised. AI Arena keeps the bot's log of each game for its owner, and
NachOS's [ladder check](github-actions.md#checking-the-ladder-games) reads both lines in it.

## Building the ladder zip

AI Arena plays a Python bot from a zip with its `run.py` at the root, in a Docker image that already carries a long list
of packages: of what NachOS needs, numpy, scipy, loguru and the protocol, but neither semita nor websocket-client.
`sc2nachos.ladder_zip` builds the zip from the bot's project and its `uv.lock`, with uv:

```bash
uv run python -m sc2nachos.ladder_zip --name MyBot
```

It writes `build/ladder/MyBot_<version>.zip`, the version being the one `uv build` gives the bot, which holds:

- the bot's game script as `run.py`, `run.py` of the project unless `--run` names another, such as
  `--run scripts/run.py`;
- `ladder_zip.json`, the bot's name, its version and its own packages, which a ladder game logs at its start;
- the bot's own package, from its wheel, so the project needs a build backend, as `uv init --package` gives it;
- each package of the lock the image lacks, but those of a dependency group such as `dev`, as Linux installs it for
  the image's Python, 3.12, whatever machine builds the zip, each from a wheel on PyPI with a hash the lock holds;
- each package the bot takes from a URL, such as a fork on GitHub, even of a package the image carries;
- each file or folder of the project `--include` names, at its place there: `--include data/openings`.

`--run` and `--include` are read against the project, `--project`, the current folder by default.

What the image carries is left out, and the ladder imports the image's copy, at the image's version. The build warns of
each such package the bot locks at another version, since its tests ran on a version the ladder does not run:

```
numpy: the bot locks 2.6.0, and the ladder imports the image's 2.4.4
```

To test what the ladder runs, hold the lock to the image's versions in `pyproject.toml`, and lock again:

```toml
[tool.uv]
constraint-dependencies = ["numpy==2.4.4", "scipy==1.17.1", "loguru==0.7.3"]
```

It warns too of a zip larger than 50 MiB, the most AI Arena takes from a free account.

What the image carries is what NachOS last read in `aiarena/arenaclient-bot-base:v0.9.0` itself,
`LadderImage.shipped()`: every distribution its Python has installed, at its version. NachOS's own check imports a
zip's `run.py` in that image.

The build refuses a lock that `pyproject.toml` has moved past: run `uv lock`. A source given as a local path, such as a
NachOS checkout, is built on the machine that builds the zip, so it must be pure Python, as NachOS is. A package the
lock takes from an index other than PyPI fails to install, with uv's own message: the image carries torch, the usual
reason for another index.
`build_ladder_zip` does the same from Python, and says what it left out and which versions differ.

NachOS's [release workflow](github-actions.md#releasing-to-the-ladder) builds the zip on each GitHub release of the
bot, and deploys it to AI Arena. It builds with `--github`, which you can give in a workflow of your own too: in a step
of a GitHub Actions workflow, it writes each warning as an annotation, the zip, its size and its warnings in the run's
summary, and the zip's file name as the step's output `zip`. Since a workflow tests the bot on the Python it builds
with, `--github` refuses any other Python than the ladder's.
