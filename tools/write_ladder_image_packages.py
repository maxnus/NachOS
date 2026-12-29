"""Write what the AI Arena ladder's image carries, which `sc2nachos.ladder_zip` leaves out of a bot's zip: its Python,
the platform its wheels are built for, and its packages, read from aiarena/aiarena-docker-base at a release tag.

    uv run python tools/write_ladder_image_packages.py --tag bot-v0.9.0

The packages are those of the image's `uv.lock` that its `docker/Dockerfile.bot` installs on Linux for its Python, as
`uv export` writes them for it. Three more it installs beside the lock, at versions the lock does not say, are listed
with no version: protobuf, reinstalled at its latest, Blizzard's s2clientprotocol, from git, and torchvision. A
Dockerfile that no longer installs them so is refused, as is one built on another Python image.
"""

import json
import re
import subprocess
import tempfile
import urllib.request
from argparse import ArgumentParser
from pathlib import Path

from packaging.markers import Marker

from sc2nachos.ladder_zip._distribution_names import normalized_distribution_name

REPO = Path(__file__).parents[1]
OUTPUT = REPO / "src" / "sc2nachos" / "ladder_zip" / "ladder_image.json"
IMAGE_SOURCE_REPOSITORY = "aiarena/aiarena-docker-base"
DOCKER_IMAGE = "aiarena/arenaclient-bot-base"
DEFAULT_TAG = "bot-v0.9.0"

# What Dockerfile.bot installs besides the lock, by distribution, each with the text of the line that installs it.
INSTALLED_BESIDE_THE_LOCK = {
    "protobuf": "pip install --force-reinstall protobuf",
    "s2clientprotocol": "git clone https://github.com/Blizzard/s2client-proto.git",
    "torchvision": "install --no-cache-dir torchvision",
}

# The glibc of each Debian release a `python` image is built on, which decides the manylinux wheels that run on it.
GLIBC_OF_DEBIAN_RELEASE = {"bookworm": "2_36"}

# A marker's variables on the image, but the Python version, which its Dockerfile names.
LINUX_MARKER_ENVIRONMENT = {
    "sys_platform": "linux",
    "platform_system": "Linux",
    "platform_machine": "x86_64",
    "os_name": "posix",
    "implementation_name": "cpython",
    "platform_python_implementation": "CPython",
}


def image_source_file(tag: str, path: str) -> str:
    """The text of `path` in the image's source repository at `tag`."""
    url = f"https://raw.githubusercontent.com/{IMAGE_SOURCE_REPOSITORY}/{tag}/{path}"
    with urllib.request.urlopen(url) as response:
        return response.read().decode("utf-8")


def python_version_and_debian_release(dockerfile: str) -> tuple[str, str]:
    """The Python version the Dockerfile builds on, such as 3.12, and the Debian release of its `python` image."""
    version = re.search(r"^ARG PYTHON_VERSION=(\d+\.\d+)$", dockerfile, re.MULTILINE)
    base = re.search(r"^FROM python:\$PYTHON_VERSION-slim-(\w+)$", dockerfile, re.MULTILINE)
    if version is None or base is None:
        raise SystemExit("Dockerfile.bot no longer builds on python:$PYTHON_VERSION-slim-<release>; read it again")
    return version.group(1), base.group(1)


def check_installed_beside_the_lock(dockerfile: str) -> None:
    """Refuse a Dockerfile that installs the packages beside its lock otherwise than this tool knows."""
    for distribution, installing_text in INSTALLED_BESIDE_THE_LOCK.items():
        if installing_text not in dockerfile:
            raise SystemExit(f"Dockerfile.bot no longer holds {installing_text!r}, for {distribution}; read it again")


def exported_requirements(pyproject: str, lock: str) -> list[str]:
    """The requirements `uv export` writes from the image's lock, as Dockerfile.bot exports them, one a line."""
    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary)
        (project / "pyproject.toml").write_text(pyproject, encoding="utf-8")
        (project / "uv.lock").write_text(lock, encoding="utf-8")
        export = subprocess.run(
            ["uv", "export", "--frozen", "--format", "requirements.txt", "--no-hashes", "--no-header", "--no-annotate"],
            cwd=project,
            capture_output=True,
            text=True,
            check=True,
        )
    return [line for line in export.stdout.splitlines() if line and not line.startswith(("#", "-"))]


def packages_installed_on_linux(requirements: list[str], python_version: str) -> dict[str, str]:
    """The version of each distribution `requirements` install on Linux for `python_version`, by normalized name."""
    environment = {**LINUX_MARKER_ENVIRONMENT, "python_version": python_version, "python_full_version": python_version}
    installed: dict[str, str] = {}
    for requirement in requirements:
        pin, _, marker = requirement.partition(";")
        name, version = pin.strip().split("==")
        if not marker.strip() or Marker(marker.strip()).evaluate(environment):
            installed[normalized_distribution_name(name)] = version
    return installed


def main() -> None:
    """Read the image's source at the tag asked for, and write what it carries where the package reads it."""
    parser = ArgumentParser(description="Write what the AI Arena ladder's image carries, for sc2nachos.ladder_zip.")
    parser.add_argument("--tag", default=DEFAULT_TAG, help=f"a release of the image's source, {DEFAULT_TAG} by default")
    arguments = parser.parse_args()
    if not arguments.tag.startswith("bot-"):
        raise SystemExit(f"{arguments.tag} is not a release of the bot image, such as {DEFAULT_TAG}")

    dockerfile = image_source_file(arguments.tag, "docker/Dockerfile.bot")
    python_version, debian_release = python_version_and_debian_release(dockerfile)
    check_installed_beside_the_lock(dockerfile)
    requirements = exported_requirements(
        image_source_file(arguments.tag, "pyproject.toml"), image_source_file(arguments.tag, "uv.lock")
    )
    packages: dict[str, str | None] = dict(packages_installed_on_linux(requirements, python_version))
    packages.update(dict.fromkeys(INSTALLED_BESIDE_THE_LOCK))
    image = {
        "name": f"{DOCKER_IMAGE}:{arguments.tag.removeprefix('bot-')}",
        "source": f"{IMAGE_SOURCE_REPOSITORY} at {arguments.tag}",
        "python_version": python_version,
        "python_platform": f"x86_64-manylinux_{GLIBC_OF_DEBIAN_RELEASE[debian_release]}",
        "packages": dict(sorted(packages.items())),
    }
    OUTPUT.write_text(json.dumps(image, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(REPO)}: {len(packages)} packages of {image['name']}")


if __name__ == "__main__":
    main()
