"""Getting a bot onto the AI Arena ladder, and seeing how it does there.

**The zip** AI Arena plays a bot from holds the bot and what the ladder's image lacks:

    uv run python -m sc2nachos.aiarena zip --name MyBot

`build_ladder_zip` does the same from Python. Both need uv, and a bot whose project `uv build` builds.

**The ladder check** reports what went wrong in the bot's games on AI Arena as issues of its GitHub repository, one
issue for each distinct failure, from the games and logs `aiarena-api bot-games` fetches:

    uvx aiarena-api bot-games 961 --hours 26 --out games
    uv run python -m sc2nachos.aiarena check games --repository maxnus/MyBot --dry-run

A failure is a crash, a game the bot lost by a crash, a timeout or a race mismatch, or with the exception
`run_from_command_line` logs as it ends the game; or an error it logged, at ERROR or CRITICAL, in any game, such as a
handler's exception, after which it played on. Two failures are the same where their exception was raised in the same
function, the innermost of the bot's own, whatever its message, or, without an exception, where their messages differ
in their numbers alone. The issues are labeled `ladder-crash` and `ladder-error`. Each counts the games and the bot's
versions that hit it, as `run_from_command_line` logs the version, lists the latest games, and shows the latest
traceback. An open issue gets a comment from each check that finds new games of it, one closed as completed is
reopened when a newer version hits it, and one closed as not planned is updated quietly.

The check reads the token in `GITHUB_TOKEN` or `GH_TOKEN`; with no `--repository` it only prints what it found.
NachOS's workflows `.github/workflows/ladder-release.yml` and `.github/workflows/ladder-check.yml` run these commands
for a bot's repository, on its releases and each night.
"""

from sc2nachos.aiarena._zip._ladder_image import LadderImage
from sc2nachos.aiarena._zip._ladder_zip import LadderZip, build_ladder_zip
from sc2nachos.aiarena._zip._locked_requirements import VersionDifference
from sc2nachos.aiarena._zip._shared import LadderZipError

__all__ = ["LadderImage", "LadderZip", "LadderZipError", "VersionDifference", "build_ladder_zip"]
