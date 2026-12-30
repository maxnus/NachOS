def github_annotation(level: str, message: str) -> str:
    """The line that shows `message` as an annotation of the `level` given, `warning` or `error`, when a step of a
    GitHub Actions workflow prints it, its newlines and percent signs escaped as GitHub reads them."""
    escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{level}::{escaped}"
