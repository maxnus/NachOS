import json
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Self

from sc2nachos.ladder_zip._distribution_names import normalized_distribution_name


@dataclass(frozen=True, slots=True)
class LadderImage:
    """The Docker image AI Arena runs a Python bot in, as NachOS last read it: its `name`, the `source` it was read
    from, its `python_version`, such as `3.12`, the `python_platform` its wheels are built for, as uv names it, and its
    `packages`.

    `packages` holds the version of each distribution the image carries, by its normalized name, or None for one
    installed beside the image's lock, at a version the lock does not say.
    """

    name: str
    source: str
    python_version: str
    python_platform: str
    packages: Mapping[str, str | None]

    @classmethod
    def shipped(cls) -> Self:
        """The image NachOS ships the packages of, written by `tools/write_ladder_image_packages.py`."""
        shipped_file = resources.files("sc2nachos.ladder_zip").joinpath("ladder_image.json")
        return cls(**json.loads(shipped_file.read_text(encoding="utf-8")))

    @property
    def marker_environment(self) -> dict[str, str]:
        """What each variable of a requirement's marker reads on the image, for `packaging.markers.Marker.evaluate`.
        Every variable is given, so that none is read from the machine that builds the zip. The image's Python reads
        as `python_version` with no patch level, which `python_full_version` compares as `.0`."""
        return {
            "implementation_name": "cpython",
            "implementation_version": self.python_version,
            "os_name": "posix",
            "platform_machine": self.python_platform.split("-")[0],
            "platform_python_implementation": "CPython",
            "platform_release": "",
            "platform_system": "Linux",
            "platform_version": "",
            "python_full_version": self.python_version,
            "python_version": self.python_version,
            "sys_platform": "linux",
        }

    def carries(self, distribution: str) -> bool:
        """Whether the image carries `distribution`, however its name is spelled."""
        return normalized_distribution_name(distribution) in self.packages
