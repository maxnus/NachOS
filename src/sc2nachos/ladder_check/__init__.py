"""Reporting what went wrong in a bot's games on the AI Arena ladder as issues of its GitHub repository, one issue for
each distinct failure, from the games and logs `aiarena-api bot-games` fetches:

    uvx aiarena-api bot-games 961 --hours 26 --out games
    uv run python -m sc2nachos.ladder_check games --repository maxnus/MyBot --dry-run

A failure is a crash, a game the bot lost by a crash, a timeout or a race mismatch, or with the exception
`run_from_command_line` logs as it ends the game; or an error it logged, at ERROR or CRITICAL, in any game, such as a
handler's exception, after which it played on. Two failures are the same where their exception was raised in the same
function, the innermost of the bot's own, whatever its message, or, without an exception, where their messages differ
in their numbers alone. The issues are labeled `ladder-crash` and `ladder-error`. Each counts the games and the bot's
versions that hit it, as `run_from_command_line` logs the version, lists the latest games, and shows the latest
traceback. An open issue gets a comment from each check that finds new games of it, one closed as completed is
reopened when a newer version hits it, and one closed as not planned is updated quietly.

The command reads the token in `GITHUB_TOKEN` or `GH_TOKEN`; with no `--repository` it only prints what it found.
NachOS's workflow `.github/workflows/ladder-check.yml` runs both commands for a bot's repository each night.
"""
