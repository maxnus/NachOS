from argparse import ArgumentParser
from collections.abc import Sequence

from sc2nachos.aiarena._check._command_line import add_check_arguments, check_games_as_asked
from sc2nachos.aiarena._zip._command_line import add_zip_arguments, build_zip_as_asked


def main(argv: Sequence[str] | None = None) -> int:
    """Build a bot's zip for AI Arena, or check its games there, as the command line `argv` asks, the process's own by
    default, and return the exit status."""
    arguments = command_line_parser().parse_args(argv)
    if arguments.command == "zip":
        return build_zip_as_asked(arguments)
    return check_games_as_asked(arguments)


def command_line_parser() -> ArgumentParser:
    """The parser of `main`'s command line, a subcommand for each of its two tasks."""
    parser = ArgumentParser(
        prog="python -m sc2nachos.aiarena", description="Get a bot onto AI Arena, and see how it does."
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    add_zip_arguments(
        subcommands.add_parser(
            "zip",
            help="build the zip AI Arena plays the bot from",
            description="Build the zip AI Arena plays a bot from, with uv, from its project and lock.",
        )
    )
    add_check_arguments(
        subcommands.add_parser(
            "check",
            help="report what went wrong in the bot's games as GitHub issues",
            description="Find what went wrong in a bot's games on AI Arena, as `aiarena-api bot-games` fetched them, "
            "and keep one GitHub issue for each distinct failure, with a token that may write issues in GITHUB_TOKEN.",
        )
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
