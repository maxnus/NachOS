"""The supply a player's units take and its structures provide."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, final


@final
@dataclass(frozen=True, slots=True)
class Supply:
    """The supply this player's units take and its structures and units provide."""

    LIMIT: ClassVar[int] = 200
    """The game's supply limit: the most `cap` reaches, whatever provides supply beyond it."""

    used: float
    """The supply this player's units take, including those in production. A zergling or a baneling takes half."""
    cap: int
    """The supply this player's structures and units provide, up to `LIMIT`."""
    army: float
    """The supply this player's units other than workers take."""
    workers: int
    """The supply this player's workers take, not counting those in production."""

    @property
    def left(self) -> float:
        """The supply still free under the cap. Negative once units that provided supply are lost."""
        return self.cap - self.used
