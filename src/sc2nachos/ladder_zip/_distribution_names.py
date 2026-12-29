import re


def normalized_distribution_name(name: str) -> str:
    """`name` as PEP 503 normalizes a distribution's name, under which two spellings of one name are equal:
    `Websocket_Client` is `websocket-client`."""
    return re.sub(r"[-_.]+", "-", name).lower()
