import subprocess
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from sc2nachos.ladder_zip._ladder_image import LadderImage
from sc2nachos.ladder_zip._locked_requirements import LockedRequirements
from sc2nachos.ladder_zip._shared import LadderZipError
from sc2nachos.ladder_zip._zipped_bot import ZippedBot


@dataclass(frozen=True, slots=True)
class LadderZipBuilder:
    """What builds a ladder zip with uv: the bot's `project`, the `image` the zip is for, the `work` folder it fills,
    the zip's packages installed in its `zip_folder`, the bot's `run_script`, and the files and folders of `project`
    `included` in the zip.

    Raises `FileNotFoundError` for a `run_script` or an `included` that does not exist, and `ValueError` for an
    `included` outside `project`.
    """

    project: Path
    image: LadderImage
    work: Path
    run_script: Path
    included: tuple[Path, ...]

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        if not self.run_script.is_file():
            raise FileNotFoundError(f"{self.run_script}, the bot's game script, is not a file")
        for path in self.included:
            if not path.exists():
                raise FileNotFoundError(f"{path}, to include in the zip, does not exist")
            if not path.is_relative_to(self.project):
                raise ValueError(f"{path}, to include in the zip, is not in the bot's project {self.project}")

    @property
    def zip_folder(self) -> Path:
        """The folder the zip's packages are installed in."""
        return self.work / "zip"

    def locked_requirements(self) -> LockedRequirements:
        """The requirements of the bot's lock that the image installs, with their hashes, and none of a dependency
        group, `dev` or another. Raises `LadderZipError` for a lock that `pyproject.toml` has moved past."""
        export = [
            "export",
            "--locked",
            "--no-default-groups",
            "--no-emit-project",
            "--no-editable",
            "--no-header",
            "--no-annotate",
        ]
        exported = LockedRequirements.from_export(self._uv_output(export, cwd=self.project), project=self.project)
        return exported.installed_on(self.image)

    def built_wheel(self) -> Path:
        """The bot's own wheel, as `uv build` builds it."""
        wheel_directory = self.work / "wheel"
        self._uv_output(["build", "--wheel", "--out-dir", str(wheel_directory), str(self.project)], cwd=self.project)
        (wheel,) = wheel_directory.glob("*.whl")
        return wheel

    def install_from_an_index(self, requirements: LockedRequirements) -> None:
        """Install the distributions of `requirements` pinned to a version, from wheels with the hashes they hold."""
        from_an_index = [requirement.text for requirement in requirements.requirements if requirement.version]
        if not from_an_index:
            return

        requirements_file = self.work / "from_an_index.txt"
        requirements_file.write_text("\n".join(from_an_index) + "\n", encoding="utf-8")
        install = ["pip", "install", *self._target_arguments(), "--no-build", "--require-hashes"]
        self._uv_output([*install, "-r", str(requirements_file)], cwd=self.work)

    def install_built_here(self, wheel: Path, requirements: LockedRequirements) -> None:
        """Install `wheel`, and each URL and local path of `requirements`, built on this machine where it needs
        building, and checked against the hash of a URL that has one."""
        install = ["pip", "install", *self._target_arguments(), str(wheel)]
        built_here = [requirement.text for requirement in requirements.requirements if requirement.version is None]
        if built_here:
            # A hash is an option of a line in a requirements file, which uv refuses as part of an argument.
            requirements_file = self.work / "built_here.txt"
            requirements_file.write_text("\n".join(built_here) + "\n", encoding="utf-8")
            install += ["-r", str(requirements_file)]
        self._uv_output(install, cwd=self.work)

    def write_zip(self, zip_path: Path, zipped_bot: ZippedBot) -> None:
        """Write the zip of `zipped_bot` to `zip_path`: what was installed in `zip_folder` but the scripts and the lock
        file uv leaves there, `run_script` as `run.py`, `zipped_bot` as `ladder_zip.json`, and `included` at their
        places in `project`. Raises `ValueError`, writing nothing, where two files would have one name in the zip."""
        zipped_bot_file = self.work / ZippedBot.FILE_NAME
        zipped_bot_file.write_text(zipped_bot.to_json() + "\n", encoding="utf-8")
        files_by_name: dict[str, Path] = {}
        for file, name in self._files_and_names_in_zip(zipped_bot_file):
            if name in files_by_name:
                raise ValueError(f"{files_by_name[name]} and {file} would both be {name} in the zip")
            files_by_name[name] = file
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as ladder_zip:
            for name, file in files_by_name.items():
                ladder_zip.write(file, name)

    def _files_and_names_in_zip(self, zipped_bot_file: Path) -> Iterator[tuple[Path, str]]:
        for file in _files_to_zip_under(self.zip_folder):
            if file.relative_to(self.zip_folder).parts[0] not in {"bin", ".lock"}:
                yield file, file.relative_to(self.zip_folder).as_posix()
        yield self.run_script, "run.py"
        yield zipped_bot_file, ZippedBot.FILE_NAME
        for path in self.included:
            for file in [path] if path.is_file() else _files_to_zip_under(path):
                yield file, file.relative_to(self.project).as_posix()

    def _platform_arguments(self) -> list[str]:
        return ["--python-platform", self.image.python_platform, "--python-version", self.image.python_version]

    def _target_arguments(self) -> list[str]:
        return ["--target", str(self.zip_folder), *self._platform_arguments(), "--no-deps"]

    @staticmethod
    def _uv_output(arguments: list[str], *, cwd: Path) -> str:
        """What uv prints running `arguments` in `cwd`, raising `LadderZipError` where it fails."""
        try:
            completed = subprocess.run(["uv", *arguments], cwd=cwd, capture_output=True, encoding="utf-8", check=False)
        except FileNotFoundError as error:
            raise LadderZipError("uv is not on the path, and a ladder zip is built with it") from error
        if completed.returncode != 0:
            raise LadderZipError(f"uv {' '.join(arguments)} failed in {cwd}:\n{completed.stderr.strip()}")
        return completed.stdout


def _files_to_zip_under(folder: Path) -> Iterator[Path]:
    """The files under `folder` in the order of their paths, but those of a `__pycache__`."""
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            yield path
