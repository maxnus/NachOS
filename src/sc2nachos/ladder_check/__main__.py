import json
import os
import sys
import urllib.error
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from pathlib import Path

from sc2nachos.ladder_check._github_issues import GitHubIssues
from sc2nachos.ladder_check._ladder_check import LadderCheck
from sc2nachos.ladder_check._ladder_games import LadderGames
from sc2nachos.ladder_zip._shared import github_annotation


def main(argv: Sequence[str] | None = None) -> int:
    """Check a bot's ladder games as the command line `argv` asks, the process's own by default, and return the exit
    status."""
    arguments = command_line_parser().parse_args(argv)
    try:
        repository = repository_of_issues(arguments)
        check = LadderCheck.of_games(LadderGames.from_folder(arguments.games))
        print(check.to_text())
        actions = []
        if repository is not None:
            actions = check.keep_issues(GitHubIssues(repository, github_token()), dry_run=arguments.dry_run)
        if arguments.github:
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                summary.write(check.to_summary(actions))
    except (FileNotFoundError, ValueError, urllib.error.URLError) as error:
        if arguments.github:
            print(github_annotation("error", error_text(error)))
        else:
            print(f"error: {error_text(error)}", file=sys.stderr)
        return 1
    return 0


def error_text(error: Exception) -> str:
    """What `main` says of `error`: for a request GitHub refused, its address and GitHub's reason."""
    if not isinstance(error, urllib.error.HTTPError):
        return str(error)

    try:
        answer = json.loads(error.read().decode() or "{}")
    except (OSError, ValueError):
        answer = {}
    reason = f"{answer.get('message', error.reason)}" if isinstance(answer, dict) else str(error.reason)
    if isinstance(answer, dict) and answer.get("errors"):
        reason += f": {json.dumps(answer['errors'])}"
    return f"GitHub refused {error.url} with {error.code}, {reason}"


def command_line_parser() -> ArgumentParser:
    """The parser of `main`'s command line."""
    parser = ArgumentParser(
        prog="python -m sc2nachos.ladder_check",
        description="Find what went wrong in a bot's games on AI Arena, as `aiarena-api bot-games` fetched them, and "
        "keep one GitHub issue for each distinct failure, with a token that may write issues in GITHUB_TOKEN.",
    )
    parser.add_argument("games", type=Path, help="the folder aiarena-api bot-games wrote the games to")
    parser.add_argument("--repository", help="the GitHub repository whose issues to keep, owner/name")
    parser.add_argument("--dry-run", action="store_true", help="say what would change on GitHub, and change nothing")
    parser.add_argument(
        "--github",
        action="store_true",
        help="run as a step of a GitHub Actions workflow: keep the issues of the workflow's repository, unless "
        "--repository names another, write what was found in the step's summary, and an error as an annotation",
    )
    return parser


def repository_of_issues(arguments: Namespace) -> str | None:
    """The repository whose issues to keep, `None` for none. Raises `ValueError` for `--github` outside a step of
    GitHub Actions."""
    if not arguments.github:
        return arguments.repository

    if "GITHUB_REPOSITORY" not in os.environ or "GITHUB_STEP_SUMMARY" not in os.environ:
        raise ValueError("--github reads GITHUB_REPOSITORY and writes GITHUB_STEP_SUMMARY, which GitHub Actions sets")
    return arguments.repository or os.environ["GITHUB_REPOSITORY"]


def github_token() -> str:
    """The token in `GITHUB_TOKEN`, else `GH_TOKEN`. Raises `ValueError` where neither is set."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise ValueError("set GITHUB_TOKEN to a token that may write the repository's issues; --dry-run reads them")
    return token


if __name__ == "__main__":
    raise SystemExit(main())
