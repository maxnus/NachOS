import re
from dataclasses import dataclass
from pathlib import Path
from typing import Self
from urllib.parse import urlparse
from urllib.request import url2pathname

from packaging.markers import Marker

from sc2nachos.ladder_zip._distribution_names import normalized_distribution_name
from sc2nachos.ladder_zip._errors import LadderZipError
from sc2nachos.ladder_zip._ladder_image import LadderImage


@dataclass(frozen=True, slots=True)
class LockedRequirement:
    """A requirement of a bot's lock as `uv export` writes it: its `text` on one line, with any marker and hashes, the
    normalized `name` of the distribution, the `version` it pins, and its `marker`, if it has one. A URL pins no
    version, and a local path, which `text` gives as an absolute path alone, names no distribution either."""

    text: str
    name: str | None
    version: str | None
    marker: str | None

    @classmethod
    def from_line(cls, line: str, *, project: Path) -> Self:
        """Read one requirement as `uv export` writes it: a relative local path is read against `project`, and an
        absolute one is written as a `file:` URL. Raises `LadderZipError` for an option, such as an index URL."""
        if line.startswith("-"):
            raise LadderZipError(f"uv export wrote {line!r}, which a ladder zip is not built with")

        specifier, _, marker_and_hashes = line.partition(" ;")
        marker = re.sub(r"\s--hash=\S+", "", marker_and_hashes).strip() or None
        pinned = re.match(r"(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;]+)", specifier)
        if pinned is not None:
            return cls(line, normalized_distribution_name(pinned["name"]), pinned["version"], marker)
        named_url = re.match(r"(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*@", specifier)
        if named_url is not None:
            return cls(line, normalized_distribution_name(named_url["name"]), None, marker)
        location = specifier.strip()
        local_path = Path(url2pathname(urlparse(location).path)) if location.startswith("file:") else project / location
        return cls(str(local_path.resolve()), None, None, marker)

    def is_installed_on(self, image: LadderImage) -> bool:
        """Whether `image` installs the requirement: whether its marker, if it has one, holds there."""
        return self.marker is None or Marker(self.marker).evaluate(image.marker_environment)

    def is_carried_by(self, image: LadderImage) -> bool:
        """Whether the zip may leave the distribution out, `image` carrying it. Only one pinned to a version may be:
        a URL may be a fork of what the image carries, and a local path names no distribution."""
        return self.name is not None and self.version is not None and image.carries(self.name)


@dataclass(frozen=True, slots=True)
class VersionDifference:
    """A distribution the ladder's image carries at another version than the bot locks: the ladder imports the
    image's."""

    name: str
    locked_versions: tuple[str, ...]
    image_version: str

    def __str__(self) -> str:
        locked = " and ".join(self.locked_versions)
        return f"{self.name}: the bot locks {locked}, and the ladder imports the image's {self.image_version}"


@dataclass(frozen=True, slots=True)
class LockedRequirements:
    """The requirements of a bot's lock, its own project left out, in the order `uv export` writes them."""

    requirements: tuple[LockedRequirement, ...]

    @classmethod
    def from_export(cls, export: str, *, project: Path) -> Self:
        """Read what `uv export --no-editable --no-emit-project` writes, a local path read against `project`. Raises
        `LadderZipError` for an option, such as an index URL."""
        return cls(tuple(LockedRequirement.from_line(line, project=project) for line in _joined_lines(export)))

    def installed_on(self, image: LadderImage) -> Self:
        """Those `image` installs, by their markers."""
        return type(self)(tuple(requirement for requirement in self.requirements if requirement.is_installed_on(image)))

    def carried_by(self, image: LadderImage) -> Self:
        """Those of a distribution `image` carries."""
        return type(self)(tuple(requirement for requirement in self.requirements if requirement.is_carried_by(image)))

    def not_carried_by(self, image: LadderImage) -> Self:
        """Those of a distribution `image` does not carry, and every URL and local path."""
        return type(self)(
            tuple(requirement for requirement in self.requirements if not requirement.is_carried_by(image))
        )

    def version_differences_from(self, image: LadderImage) -> tuple[VersionDifference, ...]:
        """Each distribution `image` carries at a version none of these pins. One the image carries at a version its
        lock does not say differs in nothing."""
        locked_versions: dict[str, list[str]] = {}
        for requirement in self.carried_by(image).requirements:
            if requirement.name is not None and requirement.version is not None:
                locked_versions.setdefault(requirement.name, []).append(requirement.version)
        differences = []
        for name, versions in locked_versions.items():
            image_version = image.packages[name]
            if image_version is not None and image_version not in versions:
                differences.append(VersionDifference(name, tuple(versions), image_version))
        return tuple(differences)


def _joined_lines(export: str) -> list[str]:
    """Each requirement of `export` on one line, its continuation lines joined to it, with no comment or blank line."""
    joined: list[str] = []
    current = ""
    for line in export.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        continued = stripped.removesuffix("\\").strip()
        current = f"{current} {continued}" if current else continued
        if not stripped.endswith("\\"):
            joined.append(current)
            current = ""
    return joined
