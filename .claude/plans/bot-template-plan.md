# A template for NachOS bots: plan

A GitHub template repository that gives a new bot author everything to start a NachOS bot: the folders, a
`pyproject.toml`, a bot that does nothing yet, a test, and the workflows that test it, play it against the built-in
computer, build its AI Arena zip on a release and deploy it there, and report its crashes on the ladder as issues.
The owner asked for it on 2026-12-29, and asked how to keep it from duplicating AvocaDOS, whose release workflow
and scripts it would otherwise copy.

This page holds the decisions, what was measured for them, the design, the steps in order and what is still open. Each
step is a pull request of its own, planned with the owner before it is built.

## Decisions

1. **The shared code lives in NachOS and aiarena-api, and the template holds only what a bot author edits** (proposed
   2026-12-29; the owner: "Yes, plan it"). AvocaDOS moves onto the same code, so that what the template and AvocaDOS
   still share is the few lines of workflow that call it. This rules out:
   - a template that AvocaDOS is synced to with copier: the copies stay copies, AvocaDOS's files have moved far from
     anything a template would hold, so every update would conflict, and every bot would still keep up its own zip
     builder;
   - a package of bot tools apart from NachOS: what the zip must carry follows NachOS's own dependencies (below), so it
     would have to be released in step with NachOS anyway.
2. **NachOS builds the ladder zip**, run from the bot's own locked environment. A bot's zip has to carry what the
   ladder's image lacks, and most of that is NachOS's: `websocket-client`, and semita, compiled. When NachOS takes on
   another dependency the image lacks, as it took semita, a zip builder copied into each bot stops working with no
   error until a ladder game crashes. Run from the bot's lock, the builder is always the version of NachOS the bot
   plays with, and the shared workflow needs no checkout of NachOS to run it.
3. **aiarena-api uploads the zip, from a command line of its own.** Nothing in the upload is NachOS's: a python-sc2 bot
   uploads the same way.
4. **NachOS's shared release workflow does what AvocaDOS's `release.yml` does now**, so every bot gets all of it:
   - test the release's tag, check the installed version is the tag's and clean, build the zip, attach it to the
     release;
   - deploy the newest built release, so that of two published close together the newer one ends up on the ladder;
   - hold a release published as a pre-release, and deploy only a release version, never one such as `v1.5.0rc1`;
   - deploy any release by hand, a held one or an older one to go back to, uploading that release's own zip;
   - deploy in the caller's `aiarena` environment, where an approval can be required, one deploy at a time.
5. **AvocaDOS keeps what is its own**: the standalone executable, and its games on the private runners through
   maxnus/sc2-games. It kept its nightly ladder check too at first; that moves into aiarena-api and NachOS as steps 7
   to 10, so that a bot made from the template reports its ladder crashes as AvocaDOS does (2026-12-30: the owner
   asked whether the template should raise issues for ladder crashes as AvocaDOS does, and then: "Plan it").

## What was measured

All on 2026-12-29.

- **The ladder's image** is built from aiarena/aiarena-docker-base, whose latest bot release is `bot-v0.9.0`
  (2026-05-09). Its `Dockerfile.bot` builds on `python:3.12-slim-bookworm`, and its `uv.lock` locks numpy 2.4.4,
  scipy 1.17.1, protobuf 7.34.1, loguru 0.7.3, pys2clientprotocol 1.0.2, pandas 2.3.3 and psutil 7.2.2, and neither
  `websocket-client` nor semita. aiarena/sc2-ai-match-controller's `docker/Dockerfile` builds its bot controller on
  `aiarena/arenaclient-bot-base:v0.9.0` (its commit 626f99e). That the live ladder runs that image is not checked.
- **NachOS's own lock is newer than the image** in what both carry: numpy 2.5.2, scipy 1.18.1, protobuf 7.36.0. A bot
  that locks NachOS's versions tests with packages the ladder does not run, since the zip leaves them out and the
  image's are imported.
- **AI Arena takes a zip of at most 50 MB from a free account**, and up to 500 MB at the highest supporter tier
  (`BOT_ZIP_SIZE_LIMIT_IN_MB_FREE_TIER` and the five after it, in aiarena/aiarena-web's `aiarena/settings/default.py`).
  numpy and scipy alone would come close to it, so the zip leaves out what the image carries.
- **uv installs Linux wheels for the ladder's Python on any machine**: `uv pip install --target <folder>
  --python-platform x86_64-manylinux_2_28 --python-version 3.12 --no-deps sc2nachos==0.11.1 semita==0.2.1
  websocket-client` (uv 0.12.23) put the three packages in the folder, semita's `_search.abi3.so` among them, 3.2 MB
  in all. AvocaDOS's `release_helper.py` downloads and unpacks semita's wheel by hand instead, and copies the other two
  from its own environment.
- **AvocaDOS tests and builds on Python 3.13** (its `.github/actions/setup`), and the ladder runs 3.12.

## Design

### The zip builder, in NachOS

A module run as a command, `uv run python -m sc2nachos.ladder_zip --name MyBot --out build/ladder`, which builds
`MyBot_<version>.zip`:

1. builds the bot's own wheel, `uv build --wheel`, so that its build backend decides what the bot's package holds and
   writes its version into it;
2. lists the bot's locked dependencies, `uv export --locked --no-default-groups --no-emit-project --no-editable`, with
   their hashes, refusing a stale lock, and reads each marker for the image with packaging, which becomes a
   dependency of sc2nachos (the owner, review of #294: "packaging decides (Recommended)", over `uv pip compile`, which
   refused a pin needing a newer Python than the image's even where the zip leaves it out);
3. leaves out those the ladder's image carries, read from a list NachOS ships, and warns of each the bot locks at
   another version than the image's; a URL is never left out, as it may be a fork;
4. installs the rest into a folder, with `--python-platform`, `--python-version 3.12`, `--no-deps`, `--no-build` and
   `--require-hashes`, from PyPI alone (the owner, review of #294: "Document PyPI only (Recommended)"), and the bot's
   wheel, each URL and each local path from a requirements file, built on the machine;
5. adds the bot's `run.py` at the folder's root, and any file `--include` names, drops `bin/` and caches, and zips it;
6. warns if the zip is larger than the free tier's 50 MB.

The list of what the image carries is written by a tool, `tools/write_ladder_image_packages.py`, from the image's
`uv.lock` at a release tag, as `tools/write_shipped_game_data.py` writes the game's data. It names the image's
release, so a warning can say which image it compared with. Step 3 corrects it from the image itself (the owner,
2026-12-29: "The lock now, image later"); until then a `python_full_version` marker reads the image's Python as
3.12.0.

NachOS's tests check what is left out and what is warned of, from a made-up lock and image list, with no network. The
whole build is checked by the release workflow's check (below).

The module needs uv, which every bot made from the template uses, as NachOS's own docs do.

### The upload command, in aiarena-api

`aiarena-api update-bot <bot id> --zip <file> [--description <file>] [--zip-public | --zip-private] [--data-public |
--data-private] [--data-enabled | --data-disabled]`, reading the token from `AIARENA_API_TOKEN` as `AiArenaClient`
does, and sending only what it is given, as `update_bot` does. A description file may hold `{VERSION}`, which the
workflow fills in, as AvocaDOS's `ladder_files/description.md` does now.

### The release workflow, in NachOS

`.github/workflows/ladder-release.yml`, called from a bot's own workflow on a published release and by hand, beside
`match.yml`:

```yaml
# .github/workflows/release.yml in a bot's repository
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
    uses: maxnus/NachOS/.github/workflows/ladder-release.yml@v0.12.0
    permissions:
      contents: write
    with:
      tag: ${{ inputs.tag }}   # empty on a release, which builds and deploys itself
      bot-name: MyBot
      aiarena-bot-id: ${{ vars.AIARENA_BOT_ID }}
      description: ladder/description.md
    secrets:
      aiarena-token: ${{ secrets.AIARENA_API_TOKEN }}
```

Its inputs say how to install and test the bot (`uv sync --locked` and `uv run pytest` by default), on Python 3.12, and
which of the bot's flags on AI Arena to set (none by default, leaving them as the author set them on the site). While
`aiarena-bot-id` is empty, it builds and attaches the zip and skips the deploy with a notice, so a new bot's first
release gives the zip to create the bot on aiarena.net with.

On any other event, such as a pull request, it builds the zip as an artifact of the zip's name and deploys nothing,
which the check needs and gives a bot a pull-request check of its zip.

The workflow's ref and the bot's pinned NachOS are bumped apart, by dependabot's `github-actions` and `uv` updates.
Since GitHub does not tell a called workflow the ref it was called at, the workflow refuses a bot whose NachOS has no
`sc2nachos.ladder_zip`, which 0.12.0 brings, saying what to bump.

**The workflow holds no Python** (the owner, of its first version: "quite long and contains python code; could such
code be placed into python files next to it", then "Yes, move it", 2026-12-30). Files beside it could not be fetched
at its ref, so the code is in the bot's own NachOS, which builds the zip and is installed already:
`python -m sc2nachos.ladder_zip --github` refuses another Python than the ladder's, which the tests ran on, and
reports each warning as an annotation, the zip in the run's summary, and its file name as the step's output `zip`.

`ladder-release-check.yml` calls it the way a bot would, with `examples/run_game.py` as the bot, as `match-check.yml`
calls `match.yml`. It builds the zip, then imports the zip's `run.py` inside `aiarena/arenaclient-bot-base`, the
ladder's own image, which loads every module of the bot without starting a game: the game starts under
`if __name__ == "__main__"`, and an api is built with no connection. That proves the zip carries what the image lacks,
and that NachOS's lower bounds admit the image's versions. Beside the release, `read-the-image` reads the image
with `tools/write_ladder_image_packages.py` and fails where `ladder_image.json` differs, keeping what it read as an
artifact whatever the tests say; the import runs once both pass. The image's list is read in the image itself, as the
owner chose for step 3 ("The lock now, image later"): 119 packages at
`sha256:e06dc81bbdc52126e5ce9eaeb9e5fdae1a1d254903d4c5dd1a8d122c6556faca`, Python 3.12.13. The lock's reading had
every package right; the image added protobuf, s2clientprotocol and torchvision's versions, and pip.

### The template

```
.github/workflows/test.yml       ruff, ruff format, pyright and pytest, on Python 3.12
.github/workflows/sc2.yml        a game a race against the EASY computer, by NachOS's match.yml at main
.github/workflows/release.yml    the call above
.github/sc2-games.yml            how match.yml plays the bot, on the maps of a shallow clone of NachOS (Open 5)
.github/dependabot.yml           uv and github-actions
src/my_bot/__init__.py           the bot's api, which does nothing (Open 4)
tests/test_my_bot.py             a test that the game script loads the bot, with no game client
run.py                           run_from_command_line(api, race=..., name=...)
ladder/description.md            the bot's page on aiarena.net
pyproject.toml                   sc2nachos pinned, the version from the git tag, ruff, pyright and pytest
uv.lock, .python-version (3.12), README.md, LICENSE (MIT-0, Open 6), .gitignore
```

`run.py` stays at the root (the owner, 2026-12-30: "Keep it at the root"), so that the repository looks like the
zip and the release workflow's default, `run.py`, needs no input; pytest's `pythonpath` and pyright's `include` name
it. Passed over: `scripts/run.py`, as AvocaDOS, which moves those settings into `release.yml` and `sc2-games.yml`,
and `src/my_bot/__main__.py`, which `match.yml` runs as a file, its folder then first on the path.

Its README is a checklist: make a repository from the template, rename the bot in its five places (Open 3), make a
release, create the bot on aiarena.net with that release's zip, then set `AIARENA_BOT_ID` and the secret
`AIARENA_API_TOKEN`, after which a release deploys itself.

Its `pyproject.toml` holds the image's versions of what the image carries as `[tool.uv] constraint-dependencies`, so
that its tests run what the ladder runs, and the builder's warning says when the image has moved on.

### AvocaDOS

Its `release.yml` becomes the call above, with `bot-name: AvocaDOS`, its bot id, its description, and its flags (the
zip and data private, data enabled). `build_ladder.py`, `deploy_ladder.py` and the zip and upload code of
`release_helper.py` go; its tournament zip, `build_local.py`, calls the builder too. What `test_ladder_package.py`
checks moves to NachOS's tests where it is not AvocaDOS's own. Its first release on the shared workflow is checked
against the zip of its last release, package by package.

### The ladder check, in aiarena-api and NachOS

AvocaDOS's `ladder-check.yml` runs each night, and its code is 536 lines in `.github/ladder-check/`, tested by
`tests/test_ladder_check.py`. It lists the bot's games that finished in the last 26 hours and downloads each game's log
archive. It keeps one issue per distinct failure: `ladder-crash` for a loss by crash, timeout or race mismatch, or one
whose log ends in the error the run script caught, and `ladder-error` for an error logged in a game the bot played on
in. An issue keeps its state in a marker comment: how many games hit it, the versions they ran, and the latest ten. It
is updated quietly, commented on while open, reopened when a newer version hits it after it was closed as fixed, and
never reopened once closed as not planned. AvocaDOS has seven such issues.

What ties it to AvocaDOS, each to become an input or general:

- the bot's id, `avocados.AIARENA_BOT_ID`;
- the version that played, from AvocaDOS's start line, `AvocaDOS(1.4.6)`. AI Arena's match participation records
  neither the bot's version nor its zip;
- the log's format, AvocaDOS's own `[ERROR   ][step|time][module|function]`, beside loguru's default;
- a crash, told by the message of loguru's `catch`, which AvocaDOS's `scripts/run.py` wraps the game in. A NachOS bot
  logs a handler's exception as `<handler> raised on <event>` and plays on, and an exception out of
  `run_from_command_line` ends the process with Python's plain traceback;
- the log file, `stdout.log`, where AvocaDOS writes. The match controller zips the bot's whole `logs` folder, with
  `stdout.log` and `stderr.log` (`bot_controller/src/main.rs` in maxnus/sc2-ai-match-controller), and loguru, as a
  template bot keeps it, writes to stderr;
- the bot's own frame in a traceback, found by `/avocados/` in its path.

The design (Open 8):

- **aiarena-api fetches.** `aiarena-api bot-games <bot_id> --hours 26 --out games` writes `games/games.json`, each game
  that finished in the window with its match, when it finished, its map's and opponent's names, its result and its
  cause, and unpacks each game's log archive into `games/<match>/`. Its command line holds a subcommand for each thing
  a bot's workflow needs, as its AGENTS.md says, and this one serves any bot, python-sc2's too.
- **NachOS reports.** `python -m sc2nachos.aiarena check games --github`, run from the bot's locked NachOS as the zip
  builder is, finds the failures in each game's logs, and opens, updates and reopens the issues of the workflow's
  repository through GitHub's REST API, with the workflow's token. It reads NachOS's own log lines: the version
  (Open 9), a handler's exception, and a crash (Open 10). The bot's own frames are those in the packages the zip's
  line in the log names, as built in step 8, so it takes no package name to rename. It needs no new
  dependency: GitHub's API through `urllib`, and aiarena-api run by `uvx` in the workflow, never imported.
- **NachOS's `ladder-check.yml`**, a reusable workflow beside `ladder-release.yml`, which the bot's own workflow calls
  on its schedule, with the bot's id and the aiarena token the release already uses. It does nothing while the id is
  empty, so a repository made from the template has it from the start (Open 12).
- **The issues stay as AvocaDOS's are**: their labels, their marker, and how one failure is told from another, so that
  AvocaDOS's issues carry over in step 10.

## Steps

A pull request each, in this order. Steps 1 and 2 need nothing of each other.

1. Done: **aiarena-api**: the `update-bot` command, its tests on respx as the client's are, and a release. Merged as
   maxnus/aiarena-api#4 and released as 0.2.0 (2026-12-29, the owner: "Release v0.2.0"), whose command runs from PyPI
   as `uvx aiarena-api@0.2.0 update-bot`. Its settings are three pairs of flags, `--zip-public` and `--zip-private`,
   `--data-public` and `--data-private`, `--data-enabled` and `--data-disabled`, each sent only if given.
2. Done: **NachOS**: the zip builder, the image's list and the tool that writes it, its tests, and a section of
   `docs/ladder.md`, "Building the ladder zip", which says what goes in and why. Merged as maxnus/NachOS#294
   (0bca01a, 2026-12-29, the owner: "Merge when green"): AvocaDOS v1.4.6's zip holds the same 264 files as its
   release's, and warns that it locks pandas 3.0.2. It is in no release yet; step 3's minor release carries it.
3. Done: **NachOS**: `ladder-release.yml`, its check, and a section of `docs/github-actions.md`.
   Merged as maxnus/NachOS#296 (cfa88ac, 2026-12-30, the owner: "Merge when green"): on GitHub, the check's import
   in the ladder's image loaded the zip's own sc2nachos, and the build's four version differences came out as
   annotations. Released as 0.12.0, a minor one, since it adds a module (2026-12-30, the owner: "Release 0.12.0"),
   with steps 1 and 2's zip builder, after its 51 in-game tests passed on cfa88ac; its wheel on PyPI ships the image's
   list and `--github`. Steps 4 and 5 can start.
4. Done: **The template**, a new repository (Open 1), made a template, once step 3 is released. Its checks: its own CI
   passes, and a repository made from it plays a game by `sc2.yml` and builds a zip on a release, which skips the
   deploy. Created as maxnus/nachos-bot-template, public, a template (d1c0a3f, 2026-12-30, the owner: "Yes, build
   it"), its `test` passing on GitHub. Locally its zip, 0.75 MiB, warned of no version, and imported in the ladder's
   image with its own sc2nachos 0.12.0, and a 120-second game tied. maxnus/nachos-bot-template-check, private, made
   from it: its release v0.1.0 tested the bot, built `MyBot_0.1.0.zip` and attached it, and skipped the deploy with
   the notice to create the bot first; its `sc2` played a game a race on NachOS's maps, three defeats at 378, 378
   and 416 seconds, none crashed, in 6 minutes with the client's download.
5. Done: **AvocaDOS**, once step 3 is released, apart from step 4: its release on the shared workflow, as above, with
   a plan in AvocaDOS's `docs/plans/`, and its Python 3.12 (Open 7, settled). Merged as maxnus/AvocaDOS#113 (70031b1,
   2026-12-30, the owner: "Merge it"): `release.yml` calls `ladder-release.yml@v0.13.0` with the bot id 961 in it, on
   NachOS 0.13.0, and AvocaDOS's own builder, deploy and their tests are gone; `test_ladder_imports.py` keeps what was
   its own, that the bot imports only what it requires to run. On 3.12, 432 tests passed and 1 skipped, the recorded
   games included; the zip's files are v1.5.1's, and its `run.py` imports in the ladder's image. Its pre-release
   v1.5.2rc1 (the owner: "Publish v1.5.2rc1") ran the workflow on GitHub: tested, built `AvocaDOS_1.5.2rc1.zip`,
   attached it and held it, the deploy skipped. The owner's v1.5.2 (be8c0e4) was the first deploy through it,
   run 52809212667: 422 tests passed in 11m49s, `AvocaDOS_1.5.2.zip` attached, and "Updated bot 961". Its executable has
   failed on every release since 2026-11-18, apart from this step: Nuitka compiles sc2nachos's generated
   `gamedata/_techtree/_build_75689.py` into one C file, which runs the compiler out of memory, on GitHub's Windows
   runner ("compiler is out of heap space"), on its Linux runner, shut down, and on the owner's machine, where `cc1`
   reached 37 GB of 59 (2026-12-30). A session of its own fixes it (the owner: "task another session with fixing
   the executable build").
6. Done: **NachOS**: the README sends a new bot author to the template, with step 4 or after it. Merged as
   maxnus/NachOS#300 (708f2bb, 2026-12-30, the owner: "Merge it"): Getting started's fourth step starts a bot from the
   template, and `docs/github-actions.md` says a bot made from it calls the three workflows already. The template's
   games run on every pull request, with nothing to turn on, which the owner asked about and kept.
7. **aiarena-api**: the `bot-games` command, its tests on respx, and a release, 0.3.0, once Open 8 is settled. Open as
   maxnus/aiarena-api#5 (2026-12-30, the owner: "Start step 7") and merged (60efe9a, the owner: "Merge it"), 58 tests
   passing, and released as aiarena-api 0.3.0 (the owner: "Release 0.3.0"), not yet run against the live API. It reads a
   week of matches past the window's start, since matches are listed by when they were created: of 766,561 ladder
   matches in ai-arena-recap's season database, created to finished took a median of 7.0 hours and at most 113.
   AvocaDOS's check reads 3 hours past, and so misses 8,055 of its 10,330 games there, roughly four in five.
8. Done: **NachOS**, after step 7: the version line (Open 9) and the crash line (Open 10), the check with its tests on
   the logs of local games, one of whose handlers raises and one of which crashes, `ladder-check.yml` and a section of
   `docs/github-actions.md`, and a minor release. Merged as maxnus/NachOS#299 (df8f1e0, 2026-12-30, the owner: "Merge
   it once CI passes"). The check and the zip builder became one package, `sc2nachos.aiarena`, with one command,
   `python -m sc2nachos.aiarena zip` and `python -m sc2nachos.aiarena check` (the owner: "Build it as
   sc2nachos.aiarena"); `sc2nachos.ladder_zip` is gone, so a `ladder-release.yml` older than v0.13.0 cannot build with
   it. The bot's own packages come from the zip's line in the log, those of the version that played, not from the
   project. Two reviews and CI's Windows jobs found a chained exception read as the first of its chain and a Windows
   path read as no package's. Released as 0.13.0 (the owner: "Release 0.13.0") after its 52 in-game tests passed on
   df8f1e0. Not yet run on GitHub, nor against the live API. Step 9 can start.
9. Done: **The template**, after step 8: its `.github/workflows/ladder-check.yml`, which calls NachOS's, a section of
   its README, and its NachOS pin bumped to step 8's release, 0.13.0, with its `ladder-release.yml` ref, since the
   v0.12.0 workflow it calls cannot build with 0.13.0. Merged as maxnus/nachos-bot-template#1 (d664c89, 2026-12-30, the
   owner: "Merge and run it"), its `test` and its three `sc2` games passing on GitHub. Its zip on 0.13.0 held 310 files,
   whose `ladder_zip.json` names `my_bot`. Run by hand on its main, the check skipped, as it does with no
   `AIARENA_BOT_ID`; it has still not checked a real game, which step 10's dry run does. The README says to bump
   NachOS's workflows in NachOS's own pull request where its notes say so, since Dependabot bumps them apart.
10. Done: **AvocaDOS**, after steps 5 and 8: its check on the shared one, `.github/ladder-check/` and its tests gone,
    its log as Open 11 settles, its issues carried over. Merged as maxnus/AvocaDOS#115 (eb4ce17, 2026-12-30, the
    owner: "Merge once CI passes"), with a plan in AvocaDOS's `docs/plans/`. Its `ladder-check.yml` calls
    `ladder-check.yml@v0.13.0` with the bot id 961; its log writes loguru's time and level columns first and lets
    NachOS's records through, stamped, which it dropped before, the critical line of a crash among them. The dry run
    of both checks over the same day's games was not made (the owner: "One PR, no live comparison"), since NachOS's
    check reads none of v1.5.1's own lines: `test_ladder_log.py` crashes AvocaDOS's own `run.py` after logging an
    error and runs NachOS's `check` over that log, one crash and one error, none on the old logger. The records of
    AvocaDOS's seven issues, all closed as completed, read with NachOS's check; an error without an exception is now
    told by its step, time and place too, so one of those that recurs opens a new issue. Until a release with the new
    log has played, the check reads only what v1.5.1 writes to `stderr.log` before its game starts; v1.5.2, deployed
    at 18:19 UTC, has it. 413 tests passed
    and 1 skipped on the branch, 422 on main after #114 merged beside it. Not yet run against live games.

## Open

Each to settle with the owner before its step; the recommendation first, and what was settled marked so.

1. Settled (the owner, 2026-12-29: "Names as proposed"). **Names**: the repository `maxnus/nachos-bot-template`,
   public; the module `sc2nachos.ladder_zip`; the workflow `ladder-release.yml`; the command `aiarena-api update-bot`.
   Step 8 moved the module into `sc2nachos.aiarena`, beside the ladder check (the owner: "Build it as
   sc2nachos.aiarena").
2. Settled (the owner, 2026-12-29: "Warn, as proposed"). **A package the image carries, which the bot locks at
   another version**: the builder warns, in the log and
   the run's summary, rather than refusing, since the image can change any day without the bot's release, so the
   check can only compare with the list NachOS last wrote. The alternative refuses, which AvocaDOS would fail today on
   numpy and scipy.
3. Settled (the owner, 2026-12-30: "README checklist"). **Renaming the bot in a repository made from the
   template**: a checklist in its README of the five places that hold the name: `pyproject.toml`'s `name`, the
   package's folder and its import in `run.py`, `run.py`'s `name`, `release.yml`'s `bot-name`, and
   `ladder/description.md`; then `uv lock`. Passed over: a `rename.py` that edits them and deletes itself, one more
   file to maintain, and a workflow that renames them on the first push, which commits to the author's repository
   unasked.
4. Settled (the owner, 2026-12-30: "A bot that does nothing"). **The starter bot**: an api that does nothing, as
   `examples/run_game.py`; the README points to NachOS's `examples/` for bots that play.
   Passed over: a small Terran bot whose SCVs speed mine and which builds supply depots, and a copy of
   `examples/terran_demo_bot.py`, a second copy to keep in step with the example.
5. Settled (the owner, 2026-12-30: "Check out NachOS"). **Maps for the template's games**: its `sc2-games.yml`
   checks out NachOS, a shallow clone of its main, and names `../NachOS/sc2maps/AIE`, as AvocaDOS's does, so NachOS
   needs no change. Step 3 did not make `match.yml` fall back to those maps when a config names none, as this item
   once proposed; that is passed over, since it needed a NachOS release before the template, and so is the template
   carrying the 7 maps, 33 MB, itself.
6. Settled (the owner, 2026-12-30: "MIT-0"). **The template's licence**: MIT-0, so that a bot made from it owes
   the template nothing, not even a notice. Passed over: MIT, as NachOS, whose notice every bot would have to keep.
7. Settled (the owner, 2026-12-30: "All on 3.12"). **Python 3.12 for AvocaDOS's tests and its executable**, as the
   shared workflow tests, in step 5: a `.python-version` of 3.12 at AvocaDOS's root, and its setup action and
   `build-executable.yml` install 3.12, so that its pull requests, its release and its executable run the ladder's
   Python, as the template does. The shared workflow tests on 3.12 whatever the bot says, with `UV_PYTHON`. On 3.12.15
   at AvocaDOS's main, 847730a: 430 tests passed and 1 skipped, its 8 recorded games passed, and pyright gave 170
   findings, its baseline. Pyright reads the environment's Python, AvocaDOS naming none, so on 3.13 a pull request
   could call a 3.13-only API and fail only at its release. Passed over: the executable kept on 3.13, two Pythons for
   no measured gain; nothing changed outside the release; and a matrix of both, which doubles the minutes of a private
   repository whose free minutes already run out.
8. Settled (the owner, 2026-12-30: "aiarena-api + NachOS"). **Where the ladder check lives**: aiarena-api fetches a
   bot's games and their logs, and NachOS finds the failures and keeps the issues, called by a reusable workflow of
   NachOS's, as the design above says. Passed over: all of it in aiarena-api, which would have an AI Arena client parse
   a bot's logs and keep GitHub issues; and a repository of its own, an action any bot could use, one more thing to
   release and keep up.
9. Settled (the owner, 2026-12-30: "Builder writes, NachOS logs"). **The version a ladder game ran**: the zip builder
   writes the bot's name and version into the zip, as `ladder_zip.json` at its root, and `run_from_command_line` logs
   them at the start of a ladder game, with NachOS's own version, so the bot changes nothing. Passed over: a `version`
   argument of `run_from_command_line`, which the bot fills from `importlib.metadata`, a sixth place to rename; or no
   version, so that an issue closed as fixed reopens on any game that finished after it was closed, the old version's
   too, until the fix is deployed.
10. Settled (the owner, 2026-12-30: "NachOS logs it"). **How a NachOS bot's crash shows in its log**:
    `run_from_command_line` logs an exception that escapes the game at CRITICAL, with its traceback, before raising it,
    so that the check reads one format, loguru's. A crash is then a loss by crash, timeout or race mismatch, or a lost
    game whose log holds that line. Passed over: the check also parsing Python's own traceback, from `stderr.log`.
11. Settled (the owner, 2026-12-30: "Loguru's columns first"). **AvocaDOS's log**: the check reads an entry as one whose
    first line starts with loguru's default time and level columns, `2026-12-31 05:12:03.114 | ERROR    |`, whatever
    follows them, which a bot that keeps loguru's default matches already. In step 10 AvocaDOS puts those columns before
    its own, which keep the game's step and time in every line, `2026-12-31 05:12:03.114 | ERROR    |
    [1344|01:00][army|attack] Lost the squad`. It also lets NachOS's records through, stamped with the step and time as
    its own are, since today it stamps only the records of its own logger and drops the rest, NachOS's handler
    exceptions among them. Passed over: the check taking the bot's loguru format as an input, which keeps AvocaDOS's
    lines as they are, but has the check turn any format into a pattern, colour tags included, and finds no errors,
    saying nothing, once the bot's format and the input drift apart. NachOS may later offer every bot the step and time
    stamp.
12. Settled (the owner, 2026-12-30: "On from the start"). **The template has the check from the start**: a nightly run
    that does nothing until `AIARENA_BOT_ID` is set. GitHub turns off a public repository's scheduled workflows after 60
    days without activity, which its README says. Passed over: the template shipping the workflow turned off, for the
    author to turn on.
