import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from sc2nachos.ladder_zip._ladder_image import LadderImage
from sc2nachos.ladder_zip._ladder_zip_builder import LadderZipBuilder
from sc2nachos.ladder_zip._locked_requirements import VersionDifference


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

    def _log_what_was_built(self) -> None:
        logger.info("Built {}, leaving out {} distributions {} carries", self.path, len(self.left_out), self.image.name)
        for difference in self.version_differences:
            logger.warning("{}", difference)
        size = self.path.stat().st_size
        if size > 50 * 1024 * 1024:
            logger.warning(
                "{} is {:.1f} MiB, more than the 50 MiB AI Arena takes from a free account", self.path, size / 2**20
            )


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

    The zip holds `run_script`, `<project>/run.py` by default, as its `run.py`; the bot's own package, from that
    wheel; each distribution of the bot's `uv.lock` that Linux installs for the ladder's Python and its image does not
    carry, as `LadderImage.shipped` says; and each file or folder of `project` that `include` names, at its place
    there. It logs a warning for each distribution left out that the bot locks at another version than the image's,
    and for a zip larger than the 50 MiB AI Arena takes from a free account.

    A distribution from an index is installed from a wheel with a hash the lock holds. A local path is built on this
    machine, so it must be pure Python. Raises `FileNotFoundError` for a missing `run_script` or `include`,
    `ValueError` for an `include` outside `project`, and `LadderZipError` where uv fails, such as for a lock that
    `pyproject.toml` has moved past.
    """
    project_path = Path(project).resolve()
    run_script_path = Path(run_script) if run_script is not None else project_path / "run.py"
    included = [Path(path).resolve() for path in include]
    _check_files_to_zip(run_script_path, included, project_path)
    image = LadderImage.shipped()
    with tempfile.TemporaryDirectory() as temporary:
        builder = LadderZipBuilder(project_path, image, Path(temporary))
        requirements = builder.locked_requirements()
        wheel = builder.built_wheel()
        version = wheel.name.split("-")[1]
        to_install = requirements.not_carried_by(image)
        builder.install_from_an_index(to_install)
        builder.install_built_here(wheel, to_install)
        zip_path = Path(out_directory or project_path / "build" / "ladder") / f"{name}_{version}.zip"
        _write_zip(zip_path, builder.zip_folder, run_script_path, included, project_path)
    carried = requirements.carried_by(image)
    ladder_zip = LadderZip(
        zip_path,
        version,
        image,
        tuple(sorted({requirement.name for requirement in carried.requirements if requirement.name is not None})),
        requirements.version_differences_from(image),
    )
    ladder_zip._log_what_was_built()
    return ladder_zip


def _check_files_to_zip(run_script: Path, included: list[Path], project: Path) -> None:
    if not run_script.is_file():
        raise FileNotFoundError(f"{run_script}, the bot's game script, is not a file")
    for path in included:
        if not path.exists():
            raise FileNotFoundError(f"{path}, to include in the zip, does not exist")
        if not path.is_relative_to(project):
            raise ValueError(f"{path}, to include in the zip, is not in the bot's project {project}")


def _write_zip(zip_path: Path, zip_folder: Path, run_script: Path, included: list[Path], project: Path) -> None:
    """Write what was installed in `zip_folder` but the scripts and the lock file uv leaves there, `run_script` as
    `run.py`, and `included` at their places in `project`."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as ladder_zip:
        for file in _files_to_zip_under(zip_folder):
            if file.relative_to(zip_folder).parts[0] not in {"bin", ".lock"}:
                ladder_zip.write(file, file.relative_to(zip_folder).as_posix())
        ladder_zip.write(run_script, "run.py")
        for path in included:
            for file in [path] if path.is_file() else _files_to_zip_under(path):
                ladder_zip.write(file, file.relative_to(project).as_posix())


def _files_to_zip_under(folder: Path) -> Iterator[Path]:
    """The files under `folder` in the order of their paths, but those of a `__pycache__`."""
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            yield path
