"""How what a plan starts is made."""

from enum import Enum


class ProductionKind(Enum):
    """How a unit or an upgrade is made, which says what a bot commands to start it."""

    TRAIN = "train"
    """A unit a structure trains."""
    BUILD = "build"
    """A structure a worker builds, where the bot places it."""
    ADD_ON = "add-on"
    """An add-on a structure builds beside itself."""
    MORPH = "morph"
    """A structure another one morphs into, as a command center into an orbital command."""
    RESEARCH = "research"
    """An upgrade a structure researches."""
