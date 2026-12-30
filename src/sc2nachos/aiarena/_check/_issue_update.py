from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Self

from sc2nachos.aiarena._check._failure import GAME_TABLE_HEADER, Failure, FailureKind, GameRow
from sc2nachos.aiarena._check._github_issues import GitHubIssues
from sc2nachos.aiarena._check._issue_record import IssueRecord, version_order_key
from sc2nachos.aiarena._check._logged_error import shortened_to


@dataclass(frozen=True, slots=True)
class LadderBot:
    """The bot whose games are checked: its `name` and its `id` on AI Arena."""

    name: str
    id: int


@dataclass(frozen=True, slots=True)
class IssueUpdate:
    """What to do to the issue of one failure, of `kind` and `title`, for the `new_games` that hit it: open it, as
    issue `number` `None`, or change its `body`, `reopen` it maybe, and `comment` on it."""

    kind: FailureKind
    title: str
    body: str
    number: int | None
    reopen: bool
    comment: str | None
    new_games: tuple[GameRow, ...]

    @classmethod
    def for_failures(
        cls, failures: Sequence[Failure], issue: dict[str, Any] | None, *, first_match: int, bot: LadderBot
    ) -> Self | None:
        """What to do to the issue of `failures`, all of one kind and signature, `issue` as GitHub gives it or `None`
        where there is none yet; `None` where none of the games is new to it. `first_match` is the lowest match of
        the check, as `IssueRecord.with_new_games` takes it.

        An open issue gets a comment listing the new games. One closed as completed is reopened, with a comment, when a
        version newer than every one it was hit in hits it, and one closed as not planned is never reopened: both
        keep count in their body, quietly.
        """
        kind = failures[0].kind
        signature = failures[0].signature
        record = IssueRecord.from_issue_body(issue["body"] or "") if issue is not None else None
        record = record or IssueRecord.of_no_games(signature)
        new_failures = [failure for failure in failures if failure.game.match not in record.recent]
        new_failures.sort(key=lambda failure: failure.game.match, reverse=True)
        if not new_failures:
            return None

        new_games = tuple(failure.game for failure in new_failures)
        updated_record = record.with_new_games(new_games, first_match=first_match)
        # GitHub refuses a title longer than 256 characters.
        title = shortened_to(f"Ladder {kind.value}: {signature}", 256)
        body = _issue_body(kind, updated_record, new_failures[0], bot)
        if issue is None:
            return cls(kind, title, body, None, False, None, new_games)

        number = int(issue["number"])
        if issue["state"] == "open":
            return cls(kind, title, body, number, False, _comment_listing(new_games), new_games)
        if issue.get("state_reason") == "completed" and record.has_newer_version_than_before(new_games):
            newest = max((game.version for game in new_games if game.version is not None), key=version_order_key)
            comment = f"Seen again in {newest}, after this was closed as fixed.\n\n" + _comment_listing(new_games)
            return cls(kind, title, body, number, True, comment, new_games)
        return cls(kind, title, body, number, False, None, new_games)

    @property
    def action(self) -> str:
        """What the update does, in words: `open a new issue, 'Ladder crash: ...', for 2 games`."""
        games = f"{len(self.new_games)} {'game' if len(self.new_games) == 1 else 'games'}"
        if self.number is None:
            return f"open a new issue, {self.title!r}, for {games}"
        verb = "reopen" if self.reopen else ("update and comment on" if self.comment else "quietly update")
        return f"{verb} #{self.number}, {self.title!r}, with {games} new to it"

    def apply_to(self, github: GitHubIssues) -> None:
        """Make the update on GitHub."""
        if self.number is None:
            github.create(title=self.title, body=self.body, labels=[self.kind.label])
            return

        fields: dict[str, Any] = {"body": self.body}
        if self.reopen:
            fields["state"] = "open"
        github.update(self.number, fields)
        if self.comment is not None:
            github.comment(self.number, self.comment)


def _issue_body(kind: FailureKind, record: IssueRecord, newest: Failure, bot: LadderBot) -> str:
    error = newest.error
    if error is None:
        cause = record.signature.split(" with ")[0].replace("_", " ")
        what = f"{bot.name} lost by {cause}, and its log has no error to explain it."
    elif error.exception is not None:
        message = f": {shortened_to(error.message, 1000)}" if error.message else ""
        what = f"**{error.exception}** in `{error.location or '?'}`{message}"
    else:
        what = f"Logged: `{shortened_to(error.header, 1000)}`"
    games = "game" if record.games == 1 else "games"
    versions = ", ".join(record.versions) or "an unknown version"
    lines = [
        record.to_marker(),
        f"The ladder check found this {kind.value} in **{record.games}** {games} of "
        f"[{bot.name}](https://aiarena.net/bots/{bot.id}/) on AI Arena, in {versions}.",
        "",
        what,
        "",
        "### Latest games",
        "",
        GAME_TABLE_HEADER,
        *(game.to_table_row() for game in record.latest),
    ]
    if error is not None:
        lines += ["", f"### Traceback from match {newest.game.match}", "", "````text", error.traceback, "````"]
    lines += [
        "",
        "---",
        "Updated by NachOS's ladder check, `sc2nachos.aiarena`, from the bot's games on AI Arena. Close this "
        "issue as completed once it is fixed: a newer version hitting it again reopens it. Close it as not planned to "
        "stop hearing about it.",
    ]
    return "\n".join(lines)


def _comment_listing(games: Sequence[GameRow]) -> str:
    """A comment listing `games`, the first ten of them."""
    shown = games[:10]
    lines = [
        f"{len(games)} more {'game' if len(games) == 1 else 'games'}:",
        "",
        GAME_TABLE_HEADER,
        *(game.to_table_row() for game in shown),
    ]
    if len(games) > len(shown):
        lines.append(f"\nand {len(games) - len(shown)} more.")
    return "\n".join(lines)
