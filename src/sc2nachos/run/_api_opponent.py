"""Another api as the opponent of a local game."""

from dataclasses import KW_ONLY, dataclass
from pathlib import Path

from sc2nachos.api import Api
from sc2nachos.match import Race


@dataclass(frozen=True, slots=True)
class ApiOpponent:
    """An api for `run_local` to play against, on a game client of its own, playing `race` under `name`.

    `record_to` and `save_replay_to` are the opponent's own files, as `run_local` takes them for its api. The two apis
    share the process, so their handlers take turns on the processor, and their logs mix. A bot whose modules share one
    api made at import cannot play itself this way.
    """

    api: Api[object]
    _: KW_ONLY
    race: Race
    name: str | None = None
    record_to: Path | str | None = None
    save_replay_to: Path | str | None = None
