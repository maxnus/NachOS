import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self


@dataclass(frozen=True, slots=True)
class ZippedBot:
    """The bot a ladder zip holds, as the zip's `ladder_zip.json` records it: its `name`, which names the zip, the
    `version` its wheel was built at, and its own top-level `packages`, a module of its own counted as one."""

    name: str
    version: str
    packages: tuple[str, ...]

    FILE_NAME: ClassVar[str] = "ladder_zip.json"

    @classmethod
    def from_wheel(cls, name: str, wheel: Path) -> Self:
        """The bot of `name` that `wheel`, the bot's own, holds: its version from the wheel's file name, and its
        packages from the files in it, but its `.dist-info` and `.data` folders."""
        version = wheel.name.split("-")[1]
        with zipfile.ZipFile(wheel) as wheel_zip:
            top_level_names = {file_name.split("/")[0] for file_name in wheel_zip.namelist()}
        packages = sorted(
            top_level_name.removesuffix(".py")
            for top_level_name in top_level_names
            if not top_level_name.endswith((".dist-info", ".data"))
        )
        return cls(name, version, tuple(packages))

    @classmethod
    def from_json(cls, text: str) -> Self:
        """The bot `text`, as `to_json` writes it, records. Raises `ValueError` for text that records none."""
        try:
            recorded = json.loads(text)
            return cls(str(recorded["name"]), str(recorded["version"]), tuple(map(str, recorded["packages"])))
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise ValueError(f"{text!r} records no bot: {error!r}") from error

    @classmethod
    def in_folder(cls, folder: Path) -> Self | None:
        """The bot the `ladder_zip.json` in `folder` records, `None` if `folder` has none. Raises `ValueError` for one
        that records no bot."""
        path = folder / cls.FILE_NAME
        if not path.is_file():
            return None

        return cls.from_json(path.read_text(encoding="utf-8"))

    @classmethod
    def from_log_message(cls, message: str) -> Self | None:
        """The bot `message`, as `log_message` writes it, records; `None` for any other message."""
        match = re.search(r"Ladder zip: (?P<bot>\{.*\}), sc2nachos (?P<nachos>\S+)", message)
        if match is None:
            return None

        try:
            return cls.from_json(match.group("bot"))
        except ValueError:
            return None

    def to_json(self) -> str:
        """The bot as `ladder_zip.json` records it."""
        return json.dumps({"name": self.name, "version": self.version, "packages": list(self.packages)})

    def log_message(self, nachos_version: str) -> str:
        """The message that records the bot in its game's log, with the version of sc2nachos it plays on."""
        return f"Ladder zip: {self.to_json()}, sc2nachos {nachos_version}"
