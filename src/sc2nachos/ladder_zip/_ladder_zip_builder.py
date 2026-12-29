import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from sc2nachos.ladder_zip._errors import LadderZipError
from sc2nachos.ladder_zip._ladder_image import LadderImage
from sc2nachos.ladder_zip._locked_requirements import LockedRequirements

_HASH_OPTION = re.compile(r"\s--hash=\S+")


@dataclass(frozen=True, slots=True)
class LadderZipBuilder:
    """What builds a ladder zip with uv: the bot's `project`, the `image` the zip is for, and the `work` folder it
    fills, the zip's packages installed in its `zip_folder`."""

    project: Path
    image: LadderImage
    work: Path

    @property
    def zip_folder(self) -> Path:
        """The folder the zip's packages are installed in."""
        return self.work / "zip"

    def locked_requirements(self) -> LockedRequirements:
        """The requirements of the bot's lock the image's platform installs, with their hashes. Raises
        `LadderZipError` for a lock that `pyproject.toml` has moved past."""
        export = [
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--no-editable",
            "--no-header",
            "--no-annotate",
        ]
        requirements = LockedRequirements.from_export(self._uv_output(export, cwd=self.project), project=self.project)
        pinned = [requirement.text for requirement in requirements.requirements if requirement.version is not None]
        if not pinned:
            return requirements

        requirements_file = self.work / "pinned.txt"
        requirements_file.write_text("\n".join(_HASH_OPTION.sub("", text) for text in pinned) + "\n", encoding="utf-8")
        compile_for_image = ["pip", "compile", *self._platform_arguments(), "--no-deps", "--no-header", "--no-annotate"]
        on_image = self._uv_output([*compile_for_image, str(requirements_file)], cwd=self.work)
        return requirements.limited_to(LockedRequirements.from_export(on_image, project=self.project))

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
        """Install `wheel`, and each URL and local path of `requirements`, built on this machine."""
        built_here = [requirement.text for requirement in requirements.requirements if requirement.version is None]
        self._uv_output(["pip", "install", *self._target_arguments(), str(wheel), *built_here], cwd=self.work)

    def _platform_arguments(self) -> list[str]:
        return ["--python-platform", self.image.python_platform, "--python-version", self.image.python_version]

    def _target_arguments(self) -> list[str]:
        return ["--target", str(self.zip_folder), *self._platform_arguments(), "--no-deps"]

    @staticmethod
    def _uv_output(arguments: list[str], *, cwd: Path) -> str:
        """What uv prints running `arguments` in `cwd`, raising `LadderZipError` where it fails."""
        try:
            completed = subprocess.run(["uv", *arguments], cwd=cwd, capture_output=True, text=True, check=False)
        except FileNotFoundError as error:
            raise LadderZipError("uv is not on the path, and a ladder zip is built with it") from error
        if completed.returncode != 0:
            raise LadderZipError(f"uv {' '.join(arguments)} failed in {cwd}:\n{completed.stderr.strip()}")
        return completed.stdout
