"""A plan: what to make, in order, and what the planner expects of it."""

from __future__ import annotations

import dataclasses
import json
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, final

from sc2nachos.extensions.planner._milp import ProgramSize, Solver
from sc2nachos.extensions.planner._production_kind import ProductionKind
from sc2nachos.gamedata import Resources
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId, UpgradeId

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._planner_state import PlannerState

# The format `BuildPlan.to_dict` writes, which goes up when a plan written before could no longer be read.
_PLAN_FILE_FORMAT = 2


def _json_array_with_a_line_each(json_objects: Iterable[object]) -> str:
    """`json_objects` as a JSON array, each on a line of its own, so that a file under version control changes by the
    line."""
    return "[\n" + ",\n".join(json.dumps(json_object) for json_object in json_objects) + "\n]"


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanItem:
    """One item of a plan: what to make or research, when the planner expects it to start, and how long it takes."""

    product: UnitTypeId | UpgradeId
    """What to make: the unit type, or the upgrade to research."""
    kind: ProductionKind
    """How it is made, which says what a bot commands to start it: a unit a structure trains, a structure a worker
    builds, an add-on, a structure's morph, or an upgrade to research."""
    start: GameTime
    """The game time the planner expects it to start at: the start of an interval of its grid."""
    duration: GameTime
    """How long it takes from its start: its build time or its research time, from the game's data."""
    is_fluid: bool
    """Whether the planner planned it in fractions rather than whole, as it does far ahead. The plan then spreads its
    cost and its count over several intervals, and lists it once at `start`, where those fractions add up to one more
    item, rounded."""
    producer_has_add_on: bool | None = None
    """Whether the plan has it made by a barracks, factory or starport with an add-on, or by one with none, which a
    bot trains it at so that the plan's next add-on finds its structure free. `None` where the plan does not say: for
    anything but a unit such a structure trains with or without a tech lab, for one planned in fractions, and for one
    that starts later into the plan than the `add_on_hosts_apart_for` it was made with."""

    @property
    def end(self) -> GameTime:
        """The game time the planner expects it done at: `start` and `duration`. The plan itself counts it from the
        first edge of its grid at or after that."""
        return self.start + self.duration

    def to_string(self) -> str:
        """Its start as minutes and seconds and what it makes, for a log or an overlay: `"3:12 SUPPLY_DEPOT"`,
        `"5:40 MARINE (fluid)"` for one planned in fractions, and `"2:19 MARINE (add-on)"` or `"2:19 MARINE (no
        add-on)"` for one the plan has made by a structure with an add-on or with none."""
        host = {None: "", True: " (add-on)", False: " (no add-on)"}[self.producer_has_add_on]
        return f"{self.start.to_string(0)} {self.product.name}{' (fluid)' if self.is_fluid else ''}{host}"

    def to_dict(self) -> dict[str, Any]:
        """The item as a dict that `json` writes, as `BuildPlan.to_dict` holds it: its product by its member's name,
        and its times in steps."""
        return {
            "product": self.product.name,
            "kind": self.kind.value,
            "start": self.start.steps,
            "duration": self.duration.steps,
            "is_fluid": self.is_fluid,
            "producer_has_add_on": self.producer_has_add_on,
        }

    @classmethod
    def from_dict(cls, item_dict: Mapping[str, Any]) -> PlanItem:
        """The item that `to_dict` gave `item_dict` for. Raises `KeyError` for a product this NachOS has no member
        for, or for a dict that lacks a field, and `ValueError` for a kind this NachOS does not have."""
        kind = ProductionKind(item_dict["kind"])
        product_ids = UpgradeId if kind is ProductionKind.RESEARCH else UnitTypeId
        return cls(
            product=product_ids[item_dict["product"]],
            kind=kind,
            start=GameTime(steps=item_dict["start"]),
            duration=GameTime(steps=item_dict["duration"]),
            is_fluid=item_dict["is_fluid"],
            producer_has_add_on=item_dict["producer_has_add_on"],
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanCancellation:
    """A structure going up that a plan cancels at the plan's start, to get part of its cost back."""

    product: UnitTypeId
    """The unit type of the structure, as the type it counts as."""
    kind: ProductionKind
    """How the structure is made: `ProductionKind.BUILD`, by a worker, for every cancellation a plan holds."""
    time_left: GameTime
    """The build time the structure had left when the plan was made."""
    refund: Resources
    """The minerals and vespene the plan counts on getting back for it, at the plan's start."""
    unit_id: int
    """The `Unit.id` of the structure, as the planner's state held it."""

    def to_string(self) -> str:
        """The type cancelled and the build time it had left, for a log: `"cancel BARRACKS with 0:27 left"`."""
        return f"cancel {self.product.name} with {self.time_left.to_string(0)} left"

    def to_dict(self) -> dict[str, Any]:
        """The cancellation as a dict that `json` writes, as `BuildPlan.to_dict` holds it: its product by its member's
        name, and its time in steps."""
        return {
            "product": self.product.name,
            "kind": self.kind.value,
            "time_left": self.time_left.steps,
            "refund": [self.refund.minerals, self.refund.vespene],
            "unit_id": self.unit_id,
        }

    @classmethod
    def from_dict(cls, cancellation_dict: Mapping[str, Any]) -> PlanCancellation:
        """The cancellation that `to_dict` gave `cancellation_dict` for. Raises `KeyError` for a product this NachOS
        has no member for, or for a dict that lacks a field, and `ValueError` for a kind this NachOS does not have."""
        return cls(
            product=UnitTypeId[cancellation_dict["product"]],
            kind=ProductionKind(cancellation_dict["kind"]),
            time_left=GameTime(steps=cancellation_dict["time_left"]),
            refund=Resources(*cancellation_dict["refund"]),
            unit_id=cancellation_dict["unit_id"],
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanMoment:
    """What the planner expects at one game time. A plan holds one for each edge of its grid: the first is the state
    it planned from, and the last is at the horizon."""

    time: GameTime
    """The game time."""
    resources: Resources
    """The minerals and vespene expected in the bank at `time`, before what starts at `time` is paid for."""
    collected_resources: Resources
    """The minerals and vespene expected collected from the game's start to `time`, as the game's score counts them,
    whether spent or not. It is what the state the plan was made from had collected, plus what the plan expects its
    workers and MULEs to bring in from then to `time`."""
    units: Mapping[UnitTypeId, float]
    """How many finished units of each type are expected alive at `time`. A unit in production is not counted until it
    is done. A number is a fraction where the plan starts units in fractions. It holds every unit type the planner
    considered, and every type the state held or had in production, at 0 where none is expected."""
    upgrades: Mapping[UpgradeId, float]
    """How much of each upgrade is expected done at `time`: 1 for one that is done, 0 for one that is not, and a share
    between them where the plan researches an upgrade in fractions, as it does far ahead. An upgrade being researched
    counts as 0 until it is done. It holds every upgrade the planner considered, and every one the state had done or
    was researching."""

    def to_dict(self) -> dict[str, Any]:
        """The moment as a dict that `json` writes, as `BuildPlan.to_dict` holds it: each unit type and upgrade by its
        member's name, and its time in steps."""
        return {
            "time": self.time.steps,
            "resources": [self.resources.minerals, self.resources.vespene],
            "collected_resources": [self.collected_resources.minerals, self.collected_resources.vespene],
            "units": {unit_type.name: count for unit_type, count in self.units.items()},
            "upgrades": {upgrade.name: done for upgrade, done in self.upgrades.items()},
        }

    @classmethod
    def from_dict(cls, moment_dict: Mapping[str, Any]) -> PlanMoment:
        """The moment that `to_dict` gave `moment_dict` for. Raises `KeyError` for a unit type or an upgrade this
        NachOS has no member for, or for a dict that lacks a field."""
        return cls(
            time=GameTime(steps=moment_dict["time"]),
            resources=Resources(*moment_dict["resources"]),
            collected_resources=Resources(*moment_dict["collected_resources"]),
            units={UnitTypeId[name]: count for name, count in moment_dict["units"].items()},
            upgrades={UpgradeId[name]: done for name, done in moment_dict["upgrades"].items()},
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanInterval:
    """One interval of a plan's grid: what the planner expects at its start and at its end, and how many workers the
    plan has mining and collecting in between. Its `end` is the next interval's `start`, the same object."""

    start: PlanMoment
    """What the planner expects when it starts: at the first interval's, the state the plan was made from."""
    end: PlanMoment
    """What the planner expects when it ends: at the last interval's, the plan's horizon."""
    miners: float
    """The workers the plan has at mineral fields in it."""
    collectors: float
    """The workers the plan has at gas buildings in it. A bot keeps as many workers on vespene as the interval at the
    current time has."""

    @property
    def duration(self) -> GameTime:
        """How long the interval is."""
        return self.end.time - self.start.time


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class PlanDeviation:
    """How a game differs at one game time from what a plan expected of it then: the game's number less the plan's, so
    that the plan was optimistic where one is negative and pessimistic where one is positive.

    Read together, they say where a plan was off. Less in `collected_resources` than expected is the economy's: the
    workers brought in less than `EconomyModel` has them bring. As much collected and more in `resources` is the bot's,
    which started less than the plan had it start. As much of both and fewer `units` is units lost. Less of an upgrade
    is a research the bot started late or not at all.
    """

    time: GameTime
    """The game time compared at."""
    resources: Resources
    """The minerals and vespene in the bank, the game's less the plan's."""
    collected_resources: Resources
    """The minerals and vespene collected from the game's start to `time`, the game's less the plan's."""
    units: Mapping[UnitTypeId, float]
    """The number of each unit type done and alive, the game's less the plan's: every type either counts."""
    upgrades: Mapping[UpgradeId, float]
    """How much of each upgrade is done, the game's less the plan's: the game's is 1 for one done and 0 for any other,
    and the plan's the share it expected done. It holds every upgrade either counts."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class StageReport:
    """What the solver says of one stage of a plan's solve."""

    gap: float
    """The solver's bound on how far the stage's plan may fall short of the best one in its reward, relative to it.
    Compared only with plans that keep what the earlier stages decided. With `cancel_penalties`, both rewards are those
    with the penalties of what each plan cancels taken off."""
    is_optimal: bool
    """Whether the solver proved the stage's plan the best of those, to the `relative_gap` its `plan_now` was given,
    rather than stopping at a limit."""
    seconds: float
    """The wall-clock seconds the solve took."""
    solver: Solver
    """The solver that found the stage's plan: `Solver.HIGHS` where the planner's `solver` was `Solver.GUROBI` but
    Gurobi refused the program, as one larger than its license allows."""
    program_size: ProgramSize
    """How large the stage's program is as the planner wrote it, before any solver's presolve."""
    presolved_program_size: ProgramSize | None
    """How large what HiGHS's presolve left of the program is, where the planner ran that presolve itself: for a plan
    Gurobi found, unless the planner's `gurobi_presolve_with_highs` was off. `None` for a plan HiGHS found, which
    presolves the program within its solve and does not say what it left."""

    def to_dict(self) -> dict[str, Any]:
        """The report as a dict that `json` writes, as `BuildPlan.to_dict` holds it: its solver by its value."""
        presolved = self.presolved_program_size
        return {
            "gap": self.gap,
            "is_optimal": self.is_optimal,
            "seconds": self.seconds,
            "solver": self.solver.value,
            "program_size": dataclasses.asdict(self.program_size),
            "presolved_program_size": None if presolved is None else dataclasses.asdict(presolved),
        }

    @classmethod
    def from_dict(cls, report_dict: Mapping[str, Any]) -> StageReport:
        """The report that `to_dict` gave `report_dict` for. Raises `KeyError` for a dict that lacks a field, and
        `ValueError` for a solver this NachOS does not have."""
        presolved = report_dict["presolved_program_size"]
        return cls(
            gap=report_dict["gap"],
            is_optimal=report_dict["is_optimal"],
            seconds=report_dict["seconds"],
            solver=Solver(report_dict["solver"]),
            program_size=ProgramSize(**report_dict["program_size"]),
            presolved_program_size=None if presolved is None else ProgramSize(**presolved),
        )


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class SolveReport:
    """What the solver says of the solve that found a plan, stage by stage. A plan solved in one has one stage.

    Raises `ValueError` for no stages, or for more of them than `stage_count`.
    """

    stages: tuple[StageReport, ...]
    """The report of each stage that was solved, in order. The plan is the last one's."""
    stage_count: int
    """How many stages the plan was laid out in. It is more than `stages` holds where a stage found no plan, or had no
    time left to look for one."""

    def __post_init__(self) -> None:
        self._validate()

    @property
    def is_complete(self) -> bool:
        """Whether every stage was solved."""
        return len(self.stages) == self.stage_count

    @property
    def is_optimal(self) -> bool:
        """Whether every stage was solved, and its plan proven the best."""
        return self.is_complete and all(stage.is_optimal for stage in self.stages)

    @property
    def gap(self) -> float:
        """The largest gap of a stage that was solved."""
        return max(stage.gap for stage in self.stages)

    @property
    def seconds(self) -> float:
        """The wall-clock seconds the solves of all stages took."""
        return sum(stage.seconds for stage in self.stages)

    @property
    def solver(self) -> Solver:
        """The solver that found the plan of every stage, or `Solver.HIGHS` where it found that of any, as one Gurobi
        refused."""
        return Solver.HIGHS if any(stage.solver is Solver.HIGHS for stage in self.stages) else Solver.GUROBI

    def to_dict(self) -> dict[str, Any]:
        """The report as a dict that `json` writes, as `BuildPlan.to_dict` holds it."""
        return {"stage_count": self.stage_count, "stages": [stage.to_dict() for stage in self.stages]}

    @classmethod
    def from_dict(cls, report_dict: Mapping[str, Any]) -> SolveReport:
        """The report that `to_dict` gave `report_dict` for. Raises `KeyError` for a dict that lacks a field, and
        `ValueError` for a solver this NachOS does not have."""
        return cls(
            stages=tuple(StageReport.from_dict(stage) for stage in report_dict["stages"]),
            stage_count=report_dict["stage_count"],
        )

    def _validate(self) -> None:
        """Raise `ValueError` for a report no solve gives."""
        if not 1 <= len(self.stages) <= self.stage_count:
            raise ValueError(f"a report of {len(self.stages)} solved stages out of {self.stage_count}")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class BuildPlan:
    """What to make, in order, with when each is expected to start, and each interval of the grid it was made on with
    what it expects of it: the workers mining and collecting in it, and at its start and its end the minerals and
    vespene in stock, how many of each unit type are alive, and the upgrades done.

    A bot carries it out in order, each item as soon as it can be afforded, rather than to the second: the times are the
    model's, which rounds each start to an interval's start. Far ahead the plan starts items in fractions. Such an item
    is listed each time the fractions so far, rounded, come to one more, and is marked `is_fluid`.

    Of plans worth the same to within the solver's gap, which one it is is the solver's choice. So it may start an item
    worth nothing to the reward, a unit that would not be done by the horizon, say, where nothing else needs what it
    costs. And it may cancel a structure whose refund is worth next to nothing to the reward, or keep it.

    Raises `ValueError` for no intervals: a plan runs from its `time` to a horizon after it.
    """

    time: GameTime
    """The game time of the state it was planned from, which is when it starts."""
    items: tuple[PlanItem, ...]
    """What to make, in the order the planner expects each to start; of those expected at one time, in the order the
    game's data lists their types, then the upgrades."""
    cancellations: tuple[PlanCancellation, ...]
    """The structures going up that the plan cancels at its start, for a bot to cancel: none unless the plan was asked
    for with `cancellable_types`. The plan counts each one's refund from its start, and no longer counts the
    structure."""
    intervals: tuple[PlanInterval, ...]
    """The intervals of its grid in order, the first from `time` and the last to the horizon."""
    reward: float
    """What the plan is worth by the `Reward` it was planned for. The `cancel_penalties` of what the plan cancels are
    not taken off it. The solver made the reward with those taken off as large as it could."""
    solve_report: SolveReport
    """What the solver says of the solve: how near the best the plan is proven, and how long it took."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for an invalid field."""
        if not self.intervals:
            raise ValueError("a plan has no intervals")

    def to_string(self) -> str:
        """The plan as text, for a log: a line that says from when to when it runs, what it is worth and how the solve
        ended, a line for each item as `PlanItem.to_string` writes it, and a line with the units expected at the
        horizon, those of none left out. A plan that cancels a structure has a line for each before its items, as
        `PlanCancellation.to_string` writes it.

        ```
        plan from 0:00 to 5:00, reward 2981.9, proven the best in 1.62 s
        cancel ENGINEERING_BAY with 0:20 left
        0:00 SCV
        0:07 SUPPLY_DEPOT
        4:38 MARINE (fluid)
        at 5:00: 31.4 SCV, 3 SUPPLY_DEPOT, 22.5 MARINE
        ```

        A plan the solver did not prove the best reads `within 1.2% of the best after 3.00 s`, by the solver's gap, and
        one with stages left unsolved has `, 2 of 4 stages solved` after that.
        """
        report = self.solve_report
        solve = (
            f"proven the best in {report.seconds:.2f} s"
            if report.is_optimal
            else f"within {report.gap:.1%} of the best after {report.seconds:.2f} s"
        )
        if not report.is_complete:
            solve += f", {len(report.stages)} of {report.stage_count} stages solved"
        horizon = self.intervals[-1].end
        units = ", ".join(f"{count:.3g} {unit_type.name}" for unit_type, count in self.units_at_horizon().items())
        return "\n".join(
            (
                f"plan from {self.time.to_string(0)} to {horizon.time.to_string(0)}, reward {self.reward:.1f}, {solve}",
                *(cancellation.to_string() for cancellation in self.cancellations),
                *(item.to_string() for item in self.items),
                f"at {horizon.time.to_string(0)}: {units}",
            )
        )

    def to_dict(self) -> dict[str, Any]:
        """The plan as a dict that `json` writes, which `from_dict` reads back: for a bot that keeps several plans in a
        file of its own. `to_file` writes it to a file.

        It holds all of the plan. Each unit type and upgrade is written by its member's name, and each time in steps.
        It does not hold what the plan was made from: the game's data, the reward or the expansions planned.

        Raises `ValueError` for a plan with an interval that does not start with the moment the one before it ends
        with, which no plan the planner finds has.
        """
        moments = [self.intervals[0].start, *(interval.end for interval in self.intervals)]
        for interval, start in zip(self.intervals, moments, strict=False):
            if interval.start != start:
                raise ValueError(
                    f"the interval from {interval.start.time.to_string()} does not start with the moment the one "
                    "before it ends with, so the plan cannot be written as a run of moments"
                )

        return {
            "format": _PLAN_FILE_FORMAT,
            "time": self.time.steps,
            "reward": self.reward,
            "solve_report": self.solve_report.to_dict(),
            "cancellations": [cancellation.to_dict() for cancellation in self.cancellations],
            "items": [item.to_dict() for item in self.items],
            "moments": [moment.to_dict() for moment in moments],
            "intervals": [
                {"miners": interval.miners, "collectors": interval.collectors} for interval in self.intervals
            ],
        }

    @classmethod
    def from_dict(cls, plan_dict: Mapping[str, Any]) -> BuildPlan:
        """The plan that `to_dict` gave `plan_dict` for, equal to it.

        Raises `ValueError` for a dict that `to_dict` did not give, for one of a format this NachOS does not read, and
        for one that names a unit type or an upgrade this NachOS has no member for.
        """
        try:
            plan_format = plan_dict["format"]
        except (KeyError, TypeError) as error:
            raise ValueError(f"not a plan as BuildPlan.to_dict gives one: {error!r}") from error

        if plan_format != _PLAN_FILE_FORMAT:
            raise ValueError(f"a plan of format {plan_format}, and this NachOS reads format {_PLAN_FILE_FORMAT}")

        try:
            moments = [PlanMoment.from_dict(moment) for moment in plan_dict["moments"]]
            intervals = tuple(
                PlanInterval(start=start, end=end, miners=workers["miners"], collectors=workers["collectors"])
                for start, end, workers in zip(moments[:-1], moments[1:], plan_dict["intervals"], strict=True)
            )
            return cls(
                time=GameTime(steps=plan_dict["time"]),
                items=tuple(PlanItem.from_dict(item) for item in plan_dict["items"]),
                intervals=intervals,
                reward=plan_dict["reward"],
                solve_report=SolveReport.from_dict(plan_dict["solve_report"]),
                cancellations=tuple(
                    PlanCancellation.from_dict(cancellation) for cancellation in plan_dict["cancellations"]
                ),
            )
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            raise ValueError(f"a plan that cannot be read: {error!r}") from error

    def to_file(self, path: Path | str) -> None:
        """Write the plan to `path` as JSON, which `from_file` reads back: what `to_dict` gives, a cancellation, an item
        and a moment each on a line.

        Raises `ValueError` as `to_dict` does, and `OSError` as writing a file does.
        """
        parts = {
            name: _json_array_with_a_line_each(part) if isinstance(part, list) and part else json.dumps(part)
            for name, part in self.to_dict().items()
        }
        text = "{\n" + ",\n".join(f'"{name}": {part}' for name, part in parts.items()) + "\n}\n"
        Path(path).write_text(text, encoding="utf-8")

    @classmethod
    def from_file(cls, path: Path | str) -> BuildPlan:
        """The plan `to_file` wrote to `path`, equal to the one written.

        Raises `ValueError` for a file that is not JSON, and as `from_dict` does, naming the file, and `OSError`
        as reading a file does.
        """
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except ValueError as error:
            raise ValueError(f"{path} does not hold a plan this NachOS reads: {error}") from error

    def units_at_horizon(self, *, min_count: float = 0.05) -> dict[UnitTypeId, float]:
        """How many finished units of each type the plan expects alive at its horizon, without the types it expects
        fewer than `min_count` of: by default 0.05, which leaves out those of none."""
        units = self.intervals[-1].end.units
        return {unit_type: count for unit_type, count in units.items() if count >= min_count}

    def interval_at(self, time: GameTime) -> PlanInterval | None:
        """The interval `time` is in, from its start to before its end, or `None` for a time before the plan starts or
        not before the horizon. It holds the workers the plan has at `time`, and what the plan expects at its start and
        at its end; between the two the plan says nothing of the stock, the units or the upgrades."""
        position = bisect_right(self.intervals, time, key=lambda interval: interval.start.time) - 1
        if position < 0 or time >= self.intervals[position].end.time:
            return None

        return self.intervals[position]

    def moment_at(self, time: GameTime) -> PlanMoment | None:
        """What the plan expects at `time`, or `None` for a time before the plan starts or after the horizon.

        Where one interval ends and the next starts, it is that interval's `end` or `start`. Within an interval the
        plan knows less, and this is what it gives:

        - The units and the upgrades are those at the interval's start: a unit counts as done only where an interval
          ends.
        - What is collected grows evenly over the interval.
        - The stock is paid for everything that starts in the interval from its start, and then grows with the income.

        So the stock can read below zero early in an interval. The plan lets a start be paid partly from the income of
        its interval, the `spendable_income_fraction` the plan was made with, which has not come in yet at the
        interval's start. A bot's stock does not go below zero: it starts the item a little later in the interval, once
        it can pay."""
        if time > self.intervals[-1].end.time:
            return None

        interval = self.interval_at(time)
        if interval is None:
            return self.intervals[-1].end if time == self.intervals[-1].end.time else None

        start, end = interval.start, interval.end
        if time == start.time:
            return start

        fraction_to_come = (end.time - time).seconds / interval.duration.seconds
        income_to_come = (end.collected_resources - start.collected_resources) * fraction_to_come
        return PlanMoment(
            time=time,
            resources=end.resources - income_to_come,
            collected_resources=end.collected_resources - income_to_come,
            units=start.units,
            upgrades=start.upgrades,
        )

    def measure_deviation(self, state: PlannerState) -> PlanDeviation | None:
        """How `state`, a later state of the game the plan was made in, differs from what the plan expected at its
        time, by `moment_at`: the state's numbers less the plan's. `None` for a state from before the plan starts or
        after the horizon."""
        expected = self.moment_at(state.time)
        if expected is None:
            return None

        unit_types = sorted(expected.units.keys() | state.units.keys())
        upgrades = sorted(expected.upgrades.keys() | state.upgrades)
        return PlanDeviation(
            time=state.time,
            resources=state.resources - expected.resources,
            collected_resources=state.collected_resources - expected.collected_resources,
            units={
                unit_type: state.units.get(unit_type, 0) - expected.units.get(unit_type, 0.0)
                for unit_type in unit_types
            },
            upgrades={
                upgrade: float(upgrade in state.upgrades) - expected.upgrades.get(upgrade, 0.0) for upgrade in upgrades
            },
        )
