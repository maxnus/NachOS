import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from sc2nachos.__about__ import __version__
from sc2nachos.aiarena._github_actions import github_annotation
from sc2nachos.aiarena._zip._ladder_image import LadderImage
from sc2nachos.aiarena._zip._ladder_zip_builder import LadderZipBuilder
from sc2nachos.aiarena._zip._locked_requirements import VersionDifference
from sc2nachos.run._zipped_bot import ZippedBot


@dataclass(frozen=True, slots=True)
class LadderZip:
    """A bot's zip for the ladder, as `build_ladder_zip` wrote it: its `path`, the bot's `version`, the `image` it was
    built for, the distributions of the bot's lock `left_out` of it, which the image carries, and those of them the
    bot locks at another version than the image's, its `version_differences`."""

    path: Path
    version: str
    image: LadderImage
    left_out: tuple[str, ...]
    version_differences: tuple[VersionDifference, ...]

    @property
    def warnings(self) -> tuple[str, ...]:
        """What a bot's author should know of the zip: each version difference, and a size larger than the 50 MiB AI
        Arena takes from a free account."""
        warnings = [str(difference) for difference in self.version_differences]
        size = self.path.stat().st_size
        if size > 50 * 1024 * 1024:
            warnings.append(
                f"{self.path.name} is {size / 2**20:.1f} MiB, more than the 50 MiB AI Arena takes from a free account"
            )
        return tuple(warnings)

    def report_to_github(self, *, summary: Path, output: Path) -> None:
        """Report the zip as a step of a GitHub Actions workflow: each of its `warnings` as an annotation, what was
        built in the step's `summary`, and the zip's file name as the step's output `zip`, `summary` and `output`
        being the files GitHub names in `GITHUB_STEP_SUMMARY` and `GITHUB_OUTPUT`."""
        warnings = self.warnings
        for warning in warnings:
            print(github_annotation("warning", warning))
        lines = [
            f"### {self.path.name}",
            "",
            f"{self.path.stat().st_size / 2**20:.1f} MiB, built by sc2nachos {__version__} for {self.image.name} on "
            f"Python {self.image.python_version}, leaving out the {len(self.left_out)} packages of the bot's lock "
            "the image carries.",
        ]
        if warnings:
            lines += ["", *(f"- {warning}" for warning in warnings)]
        with summary.open("a", encoding="utf-8") as summary_file:
            summary_file.write("\n".join(lines) + "\n")
        with output.open("a", encoding="utf-8") as output_file:
            output_file.write(f"zip={self.path.name}\n")

    def _log_what_was_built(self) -> None:
        logger.info("Built {}, leaving out {} distributions {} carries", self.path, len(self.left_out), self.image.name)
        for warning in self.warnings:
            logger.warning("{}", warning)


def build_ladder_zip(
    name: str,
    *,
    project: Path | str = ".",
    run_script: Path | str | None = None,
    include: Iterable[Path | str] = (),
    out_directory: Path | str | None = None,
) -> LadderZip:
    """Build the zip a ladder plays the bot of `project` from, as `<name>_<version>.zip` in `out_directory`,
    `<project>/build/ladder` by default, the version being the one `uv build` gives the bot's wheel.

    The zip holds `run_script`, `run.py` by default, as its `run.py`; `ladder_zip.json`, the bot's `name`, version and
    own top-level packages, which `run_from_command_line` logs at the start of a ladder game; the bot's own package,
    from that wheel; each distribution of the bot's `uv.lock`, but its dependency groups, that Linux installs for the
    ladder's Python and its image does not carry, as `LadderImage.shipped` says; and each file or folder of `project`
    that `include` names, at its place there. A relative `run_script` or `include` is read against `project`. It logs a
    warning for each distribution left out that the bot locks at another version than the image's, and for a zip larger
    than the 50 MiB AI Arena takes from a free account.

    A distribution from an index is installed from PyPI, from a wheel with a hash the lock holds. One from a URL is
    always in the zip, as it may be a fork of what the image carries. A local path is built on this machine, so it
    must be pure Python. Raises `FileNotFoundError` for a missing `run_script` or `include`, `ValueError` for an
    `include` outside `project` and for two files that would have one name in the zip, and `LadderZipError` where uv
    fails, such as for a lock that `pyproject.toml` has moved past.
    """
    project_path = Path(project).resolve()
    run_script_path = (project_path / (run_script if run_script is not None else "run.py")).resolve()
    included = tuple((project_path / path).resolve() for path in include)
    image = LadderImage.shipped()
    with tempfile.TemporaryDirectory() as temporary:
        builder = LadderZipBuilder(project_path, image, Path(temporary), run_script_path, included)
        requirements = builder.locked_requirements()
        wheel = builder.built_wheel()
        zipped_bot = ZippedBot.from_wheel(name, wheel)
        to_install = requirements.not_carried_by(image)
        builder.install_from_an_index(to_install)
        builder.install_built_here(wheel, to_install)
        zip_path = Path(out_directory or project_path / "build" / "ladder") / f"{name}_{zipped_bot.version}.zip"
        builder.write_zip(zip_path, zipped_bot)
    carried = requirements.carried_by(image)
    ladder_zip = LadderZip(
        zip_path,
        zipped_bot.version,
        image,
        tuple(sorted({requirement.name for requirement in carried.requirements if requirement.name is not None})),
        requirements.version_differences_from(image),
    )
    ladder_zip._log_what_was_built()
    return ladder_zip
