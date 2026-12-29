"""Building the zip a ladder such as AI Arena plays a bot from, which holds the bot and what the ladder's image lacks.

    uv run python -m sc2nachos.ladder_zip --name MyBot

`build_ladder_zip` does the same from Python. Both need uv, and a bot whose project `uv build` builds.
"""

from sc2nachos.ladder_zip._ladder_image import LadderImage
from sc2nachos.ladder_zip._ladder_zip import LadderZip, build_ladder_zip
from sc2nachos.ladder_zip._locked_requirements import VersionDifference
from sc2nachos.ladder_zip._shared import LadderZipError

__all__ = ["LadderImage", "LadderZip", "LadderZipError", "VersionDifference", "build_ladder_zip"]
