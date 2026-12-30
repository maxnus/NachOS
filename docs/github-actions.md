# Running StarCraft II on GitHub Actions

NachOS ships four pieces a bot repository can use in its own GitHub Actions:

- **`match.yml`**, a reusable workflow that plays your bot against the built-in AI and reports how it went: a few
  lines of YAML in your repository, games on GitHub's runners or on your own machines.
- **`setup-sc2`**, the action under it, which provides the Linux StarCraft II 4.10 client (build 75689, the one the
  ladder plays) and your maps. Use it directly for anything else that needs the game, such as tests or sweeps.
- **`ladder-release.yml`**, a reusable workflow that builds your bot's zip for AI Arena on a GitHub release and
  deploys it there.
- **`ladder-check.yml`**, a reusable workflow that reports what went wrong in your bot's games on AI Arena as issues
  of its repository.

A bot made from the [NachOS bot template](https://github.com/maxnus/nachos-bot-template) calls `match.yml`,
`ladder-release.yml` and `ladder-check.yml` already; this guide says what each of them takes.

## Playing matches

Three files in your bot repository.

### 1. A game script

For a NachOS bot, the script hands the bot's api to `run_from_command_line`, with the race it plays and its name,
and that does the rest:

```python
# scripts/run_game.py
from sc2nachos import Race, run_from_command_line

from my_bot.api import api

if __name__ == "__main__":
    run_from_command_line(api, race=Race.TERRAN, name="MyBot")
```

[`examples/run_game.py`](../examples/run_game.py) is the same, with a bot that does nothing. `run_from_command_line`
reads the arguments below, saves the replay, and leaves any other argument to your script; the same script plays a
ladder's games ([playing on the ladder](ladder.md)).

What the workflow asks of the script, for a bot not built on NachOS or a script of your own: it runs
`uv run python <script>` with these arguments, any of which may be left out, the values being NachOS's member names
of `Race`, `Difficulty` and `AIBuild`.

| Argument | Values |
|---|---|
| `--ComputerRace` | `RANDOM`, `TERRAN`, `ZERG`, `PROTOSS` |
| `--ComputerDifficulty` | `VERY_EASY`, `EASY`, `MEDIUM`, `MEDIUM_HARD`, `HARD`, `HARDER`, `VERY_HARD`, `CHEAT_VISION`, `CHEAT_MONEY`, `CHEAT_INSANE` |
| `--ComputerBuild` | `RANDOM`, `RUSH`, `TIMING`, `POWER`, `MACRO`, `AIR` |
| `--Map` | a map name; when absent, the script picks one |
| `--TimeLimit` | game seconds after which the game ends as a tie |
| `--ResultFile` | where to write the result |
| `--ReplayFile` | where to save the replay, if the script can |

The result file is JSON. `result` and `map` are required; the rest are optional:

```json
{"result": "VICTORY", "map": "PylonAIE_v4", "game_time": 754.384, "opponent_actual_race": "ZERG"}
```

`result` is `VICTORY`, `DEFEAT` or `TIE`, in any case, and `game_time` is in game seconds. `opponent_actual_race` is
the race the opponent played, which the report shows for a `RANDOM` one. `run_from_command_line` writes all four. A
game that writes no result file counts as crashed.

### 2. `.github/sc2-games.yml`

```yaml
run: scripts/run_game.py      # the game script, relative to the repository root
install: uv sync              # optional, the default
maps: sc2maps/AIE             # optional, a folder of .SC2Map files in your repository
checkouts:                    # optional, repositories placed next to yours
  - repository: you/your-library
    path: your-library
```

The maps in `maps` are copied straight into the client's `maps` folder, where `MapFile.find` and python-sc2 find a
map by its name alone, and a replay saved there names the bare map file, as AI Arena's do, so it opens with the map at
the top of a viewer's `Maps`. Two folders holding a map of the same file name fail the step. NachOS's own
[`sc2maps/AIE`](../sc2maps/AIE) holds the AIE ladder pool, if you want a copy.

### 3. A workflow

```yaml
# .github/workflows/sc2.yml
name: sc2
on:
  workflow_dispatch:
  pull_request:

jobs:
  match:
    permissions:
      contents: read
      actions: read            # for the replay links in the report
    uses: maxnus/NachOS/.github/workflows/match.yml@main
    with:
      games: 2                 # per opponent race
      opponent-race: all
      opponent-difficulty: HARD
```

Each run plays the games, two per race here, all at once on GitHub-hosted runners. Its summary page shows the tally, a
table per race and one per game, each game linking its replay.

`@main` follows NachOS as it changes. To stay on a version you have checked, pin a commit instead, and pass the same
commit as `nachos-ref`, which the workflow takes its own scripts from: GitHub does not tell a called workflow the ref
it was called at.

```yaml
    uses: maxnus/NachOS/.github/workflows/match.yml@<sha>
    with:
      nachos-ref: <sha>
```

### Inputs

| Input | Default | |
|---|---|---|
| `repo` | the calling repository | the bot to play, `owner/name` |
| `ref` | the commit the workflow runs on, or another `repo`'s default branch | branch, tag or commit to play |
| `config` | `.github/sc2-games.yml` | where the config file is |
| `games` | `1` | games per opponent race, 1 to 10 |
| `opponent-race` | `all` | `all`, or a comma-separated list of `RANDOM`, `TERRAN`, `ZERG`, `PROTOSS` |
| `opponent-difficulty` | `VERY_HARD` | as the game script takes it |
| `opponent-build` | `RANDOM` | as the game script takes it |
| `map` | empty | one map for every game; empty leaves it to the script |
| `time-limit` | empty | game seconds before a game ends as a tie, `0` at once; empty plays it out |
| `runner` | `"ubuntu-latest"` | where games run, as JSON for `runs-on`; see below |
| `max-parallel` | `15` | games at once |
| `nachos-ref` | `main` | the NachOS ref the workflow's scripts come from; the one in `uses:` |

The secret `token` is needed only when the bot repository or a `checkouts` repository is private and is not the
calling repository. It needs Contents read on each.

### Outputs

| Output | |
|---|---|
| `sha` | the commit played |
| `tally` | e.g. `5W 3L 1T`, with `, 1 crashed` when a game wrote no result |
| `state` | `success`, `failure` when a game wrote no result (losses and ties are not failures), `error` when the games were cancelled |
| `report` | the report in Markdown |

To post the report on the pull request, add a job after the match:

```yaml
  comment:
    needs: match
    if: github.event_name == 'pull_request' && needs.match.outputs.report != ''
    runs-on: ubuntu-latest
    permissions:
      pull-requests: write
    steps:
      - env:
          GH_TOKEN: ${{ github.token }}
          REPORT: ${{ needs.match.outputs.report }}
        run: gh pr comment ${{ github.event.pull_request.number }} --repo ${{ github.repository }} --body "$REPORT"
```

## Running on your own machines

`runner` takes any `runs-on` value, so games can run on a self-hosted runner you registered on the bot repository:

```yaml
    with:
      runner: '["self-hosted", "sc2"]'
      max-parallel: 1            # one game at a time, if the machine plays one at a time
```

On a self-hosted runner, `setup-sc2` uses the client already installed there and never downloads one. Install the
[Linux 4.10 client](https://github.com/Blizzard/s2client-proto#downloads) on the machine, and set `SC2PATH` to it
unless it is at `~/StarCraftII`. The runner must be version 2.327.1 or later, which the actions these jobs use need
and a runner that updates itself already is. Your maps are still copied in for each game. uv keeps the packages it
downloads in the runner user's `~/.cache/uv`, where later games find them; `uv cache prune` clears out the ones no
longer used.

Keep self-hosted runners off public repositories: a pull request from a fork could run its code on your machine.

A runner registered on a repository serves only the workflows that run as that repository; an organization can
share one among its repositories, a personal account cannot. To play several bots on one machine without a runner
per bot, keep one private repository that owns the runner and calls `match.yml` with `repo:` set to each bot, passing
a `token` that reads them. maxnus/sc2-games is set up this way.

## Anything else that needs the game

`setup-sc2` works in any job, for tests or tools that start the game themselves:

```yaml
jobs:
  sweep:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: maxnus/NachOS/.github/actions/setup-sc2@main
        with:
          maps: sc2maps/AIE        # optional, one folder per line, their maps copied into the client's maps
      - uses: astral-sh/setup-uv@v7
      - run: uv sync && uv run python tools/my_tool.py
```

It sets `SC2PATH`, which NachOS's `Installation.find` and python-sc2 both read. Its outputs are `path`, `build` (e.g.
`Base75689`) and `source` (`installed`, `cache` or `download`). NachOS's own [`sc2.yml`](../.github/workflows/sc2.yml)
runs its sweep tools this way.

## Releasing to the ladder

**`ladder-release.yml`** builds your bot's zip for AI Arena on every GitHub release and deploys it there. It builds
with [`sc2nachos.aiarena`](ladder.md#building-the-ladder-zip), from the NachOS your bot locks. One workflow in your
bot repository:

```yaml
# .github/workflows/release.yml
name: release
on:
  release:
    types: [published]
  workflow_dispatch:
    inputs:
      tag:
        description: The release to deploy, such as v1.4.5
        required: true

jobs:
  ladder:
    permissions:
      contents: write          # to attach the zip to the release
    uses: maxnus/NachOS/.github/workflows/ladder-release.yml@v0.13.0
    with:
      tag: ${{ inputs.tag }}   # empty on a release, which builds and deploys itself
      bot-name: MyBot
      aiarena-bot-id: ${{ vars.AIARENA_BOT_ID }}
      description: ladder/description.md
    secrets:
      aiarena-token: ${{ secrets.AIARENA_API_TOKEN }}
```

- **A published release** is installed at its tag, tested on Python 3.12, the ladder's, and built as
  `MyBot_<version>.zip`, which is attached to the release. Its tag must be `v` and the bot's version, as `v1.4.5`:
  a zip of another version is refused. Then the latest release is deployed: this one, unless a newer one was built
  meanwhile, so that of two releases published close together the newer one ends up on the ladder.
- **A pre-release** is held: built and attached, but not deployed.
- **A run by hand**, `gh workflow run release.yml -f tag=v1.4.5`, deploys the zip attached to that release: a held
  one, or an older one to go back to, which puts on the ladder the very zip that played there before.
- **Any other event**, such as a pull request, builds the zip and keeps it as an artifact of the zip's name,
  deploying nothing.

Only a release version deploys, never one such as `v1.5.0rc1`. The run's summary says which NachOS built the zip,
its size, and each package the bot locks at another version than the ladder's image carries.

To set it up:

1. Publish a first release with no `AIARENA_BOT_ID` yet: it builds and attaches the zip, and deploys nothing. Create
   the bot on aiarena.net with that zip.
2. Set the bot's id, the number in `aiarena.net/bots/<id>/`, as the repository's variable `AIARENA_BOT_ID`, and an
   API token of your AI Arena account as its secret `AIARENA_API_TOKEN`.
3. Optionally, make an environment named `aiarena` and require a reviewer in it, to approve each deploy. Deploys run
   in it, one at a time.

| Input | Default | |
|---|---|---|
| `bot-name` | required | names the zip, `<bot-name>_<version>.zip` |
| `tag` | empty | the release to deploy; empty on a release, which deploys itself |
| `aiarena-bot-id` | empty | the bot's id on aiarena.net; empty deploys nothing |
| `run` | `run.py` | the game script, which the zip holds as `run.py` |
| `include` | empty | files and folders to put in the zip at their places, one a line |
| `install` | `uv sync --locked` | how to install the bot and what its tests need |
| `test` | `uv run pytest` | how to test it; empty runs no tests |
| `description` | empty | a Markdown file, the text of the bot's page on aiarena.net, where `{VERSION}` reads as the version deployed; empty leaves the page as it is |
| `zip-public`, `data-public`, `data-enabled` | empty | `true` or `false` sets the bot's setting on aiarena.net; empty leaves it as it is |

Its output `zip` is the zip's file name, which is also the artifact's. The bot's tests run on the ladder's Python, so its `requires-python` must
admit 3.12.

The workflow's ref and the NachOS your bot locks are bumped apart, as dependabot's `github-actions` and `uv` updates
do. The zip is built by the bot's NachOS, so the workflow names the oldest it can build with, 0.13.0, and refuses an
older one, saying to bump it. A workflow older than v0.13.0 cannot build with NachOS 0.13.0 or later, which moved the
zip builder from `sc2nachos.ladder_zip` to `sc2nachos.aiarena`: bump the two together across that release.

## Checking the ladder games

**`ladder-check.yml`** reports what went wrong in your bot's games on AI Arena as issues of its repository, one issue
for each distinct failure. One workflow in your bot repository, on a schedule of its own:

```yaml
# .github/workflows/ladder-check.yml
name: ladder check
on:
  schedule:
    - cron: "17 5 * * *"       # each night
  workflow_dispatch:

jobs:
  ladder:
    permissions:
      contents: read
      issues: write            # to open, update and reopen the issues
    uses: maxnus/NachOS/.github/workflows/ladder-check.yml@v0.13.0
    with:
      aiarena-bot-id: ${{ vars.AIARENA_BOT_ID }}
    secrets:
      aiarena-token: ${{ secrets.AIARENA_API_TOKEN }}
```

It fetches the games that finished in the last 26 hours, with
[`aiarena-api bot-games`](https://github.com/maxnus/aiarena-api#a-bots-recent-games), and their logs, which only the
bot's owner may download. Then `sc2nachos.aiarena`, from the NachOS your bot locks, finds in them:

- **a crash**, labeled `ladder-crash`: a game the bot lost by a crash, a timeout or a race mismatch, or with an
  exception out of the game, which `run_from_command_line` logs at critical;
- **an error**, labeled `ladder-error`: anything the bot logged at error or critical and played on after, such as a
  handler's exception that `catch_exceptions` caught.

Two failures share an issue where their exception was raised in the same function, the innermost of the bot's own
packages, whatever its message, or, without an exception, where their messages differ in their numbers alone. Each
issue counts the games and the bot's versions that hit it, lists the latest games and shows the latest traceback. An
open issue gets a comment for each run that finds new games of it. Close an issue as completed once it is fixed: a
newer version hitting it reopens it. Close it as not planned to stop hearing about it. The run's summary lists what
was found and what was done to the issues.

The check reads a log in loguru's default format: an entry starts with loguru's time and level columns,
`2026-12-31 05:12:03.114 | ERROR    |`, and what follows them is the bot's to choose. The bot's version, and which
frames of a traceback are its own, come from the line a ladder game logs at its start
([ladder](ladder.md#what-a-ladder-game-logs)), which a zip built by NachOS 0.13.0 or later gives: in a game of an older
zip, the version is unknown, and an exception's place is its innermost frame.

It takes the same `AIARENA_BOT_ID` variable and `AIARENA_API_TOKEN` secret as the release workflow, and checks nothing
while the id is empty. GitHub turns off a public repository's scheduled workflows after 60 days without activity in it;
turn the workflow on again in the Actions tab.

| Input | Default | |
|---|---|---|
| `aiarena-bot-id` | empty | the bot's id on aiarena.net; empty checks nothing |
| `hours` | `26` | how far back to look, by when a game finished; a game counted already is not counted again |
| `install` | `uv sync --locked --no-dev` | how to install the bot, whose NachOS reads the logs |

To see what it would do, changing nothing:

```bash
AIARENA_API_TOKEN=... uvx aiarena-api bot-games 961 --hours 26 --out games
GITHUB_TOKEN=$(gh auth token) uv run python -m sc2nachos.aiarena check games --repository you/MyBot --dry-run
```

Without `--repository` it prints what it found and reads no issues. The workflow names the oldest NachOS it can check
with, 0.13.0, and refuses an older one, saying to bump it.

## Limits

- **The client**: the first run downloads it from Blizzard and keeps it in the repository's Actions cache, which
  later runs restore it from. It takes 4.1 GB of the 10 GB cache a repository gets. A cache entry unused for 7 days is
  dropped, and the next run downloads it again. The match workflow downloads it once before its games start, not once
  per game.
- **Cache scope**: a cache saved on a pull request serves only that pull request. Every branch can use one saved on
  the default branch, so a run there fills it for all.
- **Games**: at most 10 per opponent race, each with an hour before it is cut off.
- **Licence**: the client's download is protected by a password that accepts Blizzard's AI and Machine Learning
  License, and setup-sc2 enters it for you; using the action is accepting the licence. Download the client from
  Blizzard as the action does, rather than publishing a copy of it.
