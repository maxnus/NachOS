import json
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Self

from sc2nachos.aiarena._zip._shared import normalized_distribution_name


@dataclass(frozen=True, slots=True)
class LadderImage:
    """The Docker image AI Arena runs a Python bot in, as NachOS last read it in the image itself: its `name`, the
    `source` it was read from, the image's digest, the whole `python_version` of its Python, such as `3.12.13`, the
    `python_platform` its wheels are built for, as uv names it, and its `packages`, the version of each distribution
    its Python has installed, by its normalized name."""

    name: str
    source: str
    python_version: str
    python_platform: str
    packages: Mapping[str, str]

    @classmethod
    def shipped(cls) -> Self:
        """The image NachOS ships the packages of, written by `tools/write_ladder_image_packages.py`."""
        shipped_file = resources.files("sc2nachos.aiarena._zip").joinpath("ladder_image.json")
        return cls(**json.loads(shipped_file.read_text(encoding="utf-8")))

    @property
    def marker_environment(self) -> dict[str, str]:
        """What each variable of a requirement's marker reads on the image, for `packaging.markers.Marker.evaluate`.
        Every variable is given, so that none is read from the machine that builds the zip."""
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
            "python_version": ".".join(self.python_version.split(".")[:2]),
            "sys_platform": "linux",
        }

    def carries(self, distribution: str) -> bool:
        """Whether the image carries `distribution`, however its name is spelled."""
        return normalized_distribution_name(distribution) in self.packages
