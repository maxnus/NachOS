"""Write what the AI Arena ladder's image carries, which `sc2nachos.aiarena` leaves out of a bot's zip: its Python,
the platform its wheels are built for, and every distribution its Python has installed, read in the image itself.

    uv run python tools/write_ladder_image_packages.py aiarena/arenaclient-bot-base:v0.9.0

It needs Docker, and pulls the image, a few GB. NachOS's ladder release check runs it on GitHub's runner and fails where
what it writes differs from the file shipped, keeping what it wrote as the run's `ladder-image` artifact, so that the
file can be corrected with no Docker here: download the artifact over it.
"""

import json
import subprocess
from argparse import ArgumentParser
from pathlib import Path

REPO = Path(__file__).parents[1]
OUTPUT = REPO / "src" / "sc2nachos" / "aiarena" / "_zip" / "ladder_image.json"

# Run by the image's Python. A distribution installed twice is read where the image's Python imports it from: first on
# its path.
READ_IN_THE_IMAGE = """
import importlib.metadata, json, platform, re
packages = {}
for distribution in importlib.metadata.distributions():
    if distribution.metadata["Name"]:
        name = re.sub(r"[-_.]+", "-", distribution.metadata["Name"]).lower()
        packages.setdefault(name, distribution.version)
print(json.dumps({
    "python_version": platform.python_version(),
    "machine": platform.machine(),
    "libc": platform.libc_ver(),
    "packages": packages,
}))
"""


def docker_output(*arguments: str) -> str:
    """What `docker` prints running `arguments`, exiting with what it said where it fails."""
    completed = subprocess.run(["docker", *arguments], capture_output=True, encoding="utf-8", check=False)
    if completed.returncode != 0:
        raise SystemExit(f"docker {arguments[0]} failed:\n{completed.stderr.strip()}")
    return completed.stdout


def main() -> None:
    """Read the image asked for, and write what it carries where the package reads it."""
    parser = ArgumentParser(description="Write what the AI Arena ladder's image carries, for sc2nachos.aiarena._zip.")
    parser.add_argument("image", help="the image, such as aiarena/arenaclient-bot-base:v0.9.0")
    image = parser.parse_args().image

    docker_output("pull", "--quiet", image)
    digest = docker_output("image", "inspect", "--format", "{{index .RepoDigests 0}}", image).strip()
    in_the_image = ["run", "--rm", "--network", "none", "--entrypoint", "python", image, "-c", READ_IN_THE_IMAGE]
    read = json.loads(docker_output(*in_the_image))
    libc, glibc = read["libc"]
    if libc != "glibc":
        raise SystemExit(f"{image}'s Python is linked against {libc or 'no libc it names'}, not glibc")

    written = {
        "name": image,
        "source": digest,
        "python_version": read["python_version"],
        "python_platform": f"{read['machine']}-manylinux_{glibc.replace('.', '_')}",
        "packages": dict(sorted(read["packages"].items())),
    }
    OUTPUT.write_text(json.dumps(written, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(REPO)}: {len(written['packages'])} packages of {digest}")


if __name__ == "__main__":
    main()
