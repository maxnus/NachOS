import re

from sc2nachos._shared.errors import NachOSError


class LadderZipError(NachOSError, RuntimeError):
    """A ladder zip could not be built: uv failed, or wrote a requirement the zip cannot hold."""


def github_annotation(level: str, message: str) -> str:
    """The line that shows `message` as an annotation of the `level` given, `warning` or `error`, when a step of a
    GitHub Actions workflow prints it, its newlines and percent signs escaped as GitHub reads them."""
    escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{level}::{escaped}"


def normalized_distribution_name(name: str) -> str:
    """`name` as PEP 503 normalizes a distribution's name, under which two spellings of one name are equal:
    `Websocket_Client` is `websocket-client`."""
    return re.sub(r"[-_.]+", "-", name).lower()
