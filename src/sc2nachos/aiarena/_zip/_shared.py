import re

from sc2nachos._shared.errors import NachOSError


class LadderZipError(NachOSError, RuntimeError):
    """A ladder zip could not be built: uv failed, or wrote a requirement the zip cannot hold."""


def normalized_distribution_name(name: str) -> str:
    """`name` as PEP 503 normalizes a distribution's name, under which two spellings of one name are equal:
    `Websocket_Client` is `websocket-client`."""
    return re.sub(r"[-_.]+", "-", name).lower()
