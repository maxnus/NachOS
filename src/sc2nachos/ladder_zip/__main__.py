import os
import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from pathlib import Path

from sc2nachos.ladder_zip._ladder_image import LadderImage
from sc2nachos.ladder_zip._ladder_zip import build_ladder_zip
from sc2nachos.ladder_zip._shared import LadderZipError, github_annotation


def main(argv: Sequence[str] | None = None) -> int:
    """Build a bot's ladder zip as the command line `argv` asks, the process's own by default, print its path, and
    return the exit status."""
    arguments = command_line_parser().parse_args(argv)
    try:
        if arguments.github:
            check_github_step()
        ladder_zip = build_ladder_zip(
            arguments.name,
            project=arguments.project,
            run_script=arguments.run,
            include=arguments.include,
            out_directory=arguments.out,
        )
        if arguments.github:
            summary, output = Path(os.environ["GITHUB_STEP_SUMMARY"]), Path(os.environ["GITHUB_OUTPUT"])
            ladder_zip.report_to_github(summary=summary, output=output)
    except (FileNotFoundError, ValueError, LadderZipError) as error:
        if arguments.github:
            print(github_annotation("error", str(error)))
        else:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print(ladder_zip.path)
    return 0


def command_line_parser() -> ArgumentParser:
    """The parser of `main`'s command line."""
    parser = ArgumentParser(
        prog="python -m sc2nachos.ladder_zip",
        description="Build the zip a ladder such as AI Arena plays a bot from, with uv, from its project and lock.",
    )
    parser.add_argument("--name", required=True, help="the bot's name, which names the zip: <name>_<version>.zip")
    parser.add_argument("--project", type=Path, default=Path(), help="the bot's project, the current folder by default")
    parser.add_argument(
        "--run",
        type=Path,
        help="the bot's game script in the project, which the zip holds as run.py; run.py by default",
    )
    parser.add_argument(
        "--include",
        type=Path,
        action="append",
        default=[],
        help="a file or folder in the project to put in the zip at its place there; may be given again",
    )
    parser.add_argument("--out", type=Path, help="the folder to write the zip to; <project>/build/ladder by default")
    parser.add_argument(
        "--github",
        action="store_true",
        help="run as a step of a GitHub Actions workflow that tested the bot on the Python running this: refuse "
        "another Python than the ladder's, and report the zip's warnings as annotations, the zip in the step's "
        "summary, and its file name as the step's output zip",
    )
    return parser


def check_github_step() -> None:
    """Refuse a step GitHub Actions did not start, which names no summary and output files, and one on another
    Python than the ladder's, where the bot's tests ran: they say nothing certain of the ladder."""
    if "GITHUB_STEP_SUMMARY" not in os.environ or "GITHUB_OUTPUT" not in os.environ:
        raise ValueError("--github reports to GITHUB_STEP_SUMMARY and GITHUB_OUTPUT, which GitHub Actions sets")

    image = LadderImage.shipped()
    running = f"{sys.version_info.major}.{sys.version_info.minor}"
    if image.marker_environment["python_version"] != running:
        raise ValueError(
            f"the ladder runs Python {image.python_version}, but the bot is tested and built on {running}: test "
            "and build it on the ladder's"
        )


if __name__ == "__main__":
    raise SystemExit(main())
