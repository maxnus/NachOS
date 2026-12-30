from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from sc2nachos.aiarena._check._failure import Failure, FailureKind, markdown_table_cell
from sc2nachos.aiarena._check._github_issues import GitHubIssues
from sc2nachos.aiarena._check._issue_record import IssueRecord
from sc2nachos.aiarena._check._issue_update import IssueUpdate, LadderBot
from sc2nachos.aiarena._check._ladder_games import LadderGames


@dataclass(frozen=True, slots=True)
class LadderCheck:
    """A check of a bot's `games`: the failures in them, `failures_by_issue`, keyed by their kind and signature, each
    key the issue that reports them, in the order of the kinds and then the signatures."""

    games: LadderGames
    failures_by_issue: dict[tuple[FailureKind, str], tuple[Failure, ...]]

    @classmethod
    def of_games(cls, games: LadderGames) -> Self:
        """The check of `games`."""
        grouped: dict[tuple[FailureKind, str], list[Failure]] = {}
        for failure in games.failures():
            grouped.setdefault((failure.kind, failure.signature), []).append(failure)
        keys = sorted(grouped, key=lambda key: (key[0].value, key[1]))
        return cls(games, {key: tuple(grouped[key]) for key in keys})

    @property
    def bot(self) -> LadderBot:
        """The bot whose games are checked."""
        return LadderBot(self.games.bot_name, self.games.bot_id)

    def to_text(self) -> str:
        """What the check found, as lines of plain text."""
        lines = [
            f"{len(self.games.games)} games of {self.bot.name} finished since {self.games.since:%Y-%m-%d %H:%M} UTC,"
            f" with {len(self.failures_by_issue)} distinct failures"
        ]
        for (kind, signature), failures in self.failures_by_issue.items():
            matches = ", ".join(str(failure.game.match) for failure in failures)
            lines.append(f"  {kind.value}: {signature}, in {len(failures)} of them: {matches}")
        return "\n".join(lines)

    def issue_updates(self, github: GitHubIssues) -> list[IssueUpdate]:
        """What to do to the issues of `github` that report the failures: open, change, reopen or comment on them."""
        first_match = self.games.first_match
        if first_match is None:
            return []

        issues = {}
        for kind in FailureKind:
            for issue in github.with_label(kind.label):
                record = IssueRecord.from_issue_body(issue["body"] or "")
                if record is not None:
                    issues[(kind, record.signature)] = issue
        updates = []
        for key, failures in self.failures_by_issue.items():
            update = IssueUpdate.for_failures(failures, issues.get(key), first_match=first_match, bot=self.bot)
            if update is not None:
                updates.append(update)
        return updates

    def keep_issues(self, github: GitHubIssues, *, dry_run: bool) -> list[str]:
        """Open, change, reopen and comment on the issues of `github` that report the failures, with their labels,
        and return what was done, as each was printed; with `dry_run`, only say what would be done."""
        if not dry_run:
            for kind in FailureKind:
                github.ensure_label(kind.label, color=kind.label_color, description=kind.label_description)
        actions = []
        for update in self.issue_updates(github):
            action = f"would {update.action}" if dry_run else update.action
            if not dry_run:
                update.apply_to(github)
            print(action)
            actions.append(action)
        return actions

    def to_summary(self, actions: Sequence[str]) -> str:
        """What the check found, and the `actions` it took, as the Markdown of a GitHub Actions run's summary."""
        bot = f"[{self.bot.name}](https://aiarena.net/bots/{self.bot.id}/)"
        since = f"{self.games.since:%Y-%m-%d %H:%M}"
        lines = [f"Checked **{len(self.games.games)}** games of {bot} that finished since {since} UTC.", ""]
        if self.failures_by_issue:
            lines += ["| Kind | Failure | Games |", "|---|---|---|"]
            lines += [
                f"| {kind.value} | `{markdown_table_cell(signature)}` | {len(failures)} |"
                for (kind, signature), failures in self.failures_by_issue.items()
            ]
        else:
            lines.append("No crashes and no logged errors.")
        if actions:
            lines += ["", *(f"- {action}" for action in actions)]
        return "\n".join(lines) + "\n"
