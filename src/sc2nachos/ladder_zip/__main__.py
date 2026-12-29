import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from pathlib import Path

from sc2nachos.ladder_zip._ladder_zip import build_ladder_zip
from sc2nachos.ladder_zip._shared import LadderZipError


def main(argv: Sequence[str] | None = None) -> int:
    """Build a bot's ladder zip as the command line `argv` asks, the process's own by default, print its path, and
    return the exit status."""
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
    arguments = parser.parse_args(argv)
    try:
        ladder_zip = build_ladder_zip(
            arguments.name,
            project=arguments.project,
            run_script=arguments.run,
            include=arguments.include,
            out_directory=arguments.out,
        )
    except (FileNotFoundError, ValueError, LadderZipError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(ladder_zip.path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
