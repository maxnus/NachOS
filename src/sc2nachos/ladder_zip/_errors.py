from sc2nachos._shared.errors import NachOSError


class LadderZipError(NachOSError, RuntimeError):
    """A ladder zip could not be built: uv failed, or wrote a requirement the zip cannot hold."""
