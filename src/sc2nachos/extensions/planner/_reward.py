"""What a plan is worth: the reward a bot hands the planner."""

from __future__ import annotations

import itertools
import math
import numbers
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Self, final

from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.units import UnitType

_DEFAULT_HALF_LIFE: Final = GameTime(minutes=3)
_DEFAULT_RESOURCE_WEIGHT: Final = 1e-4

BASE_RESOURCE_TYPES: Final = frozenset({UnitTypeId.MINERAL_FIELD, UnitTypeId.VESPENE_GEYSER})
"""The unit types that stand for every mineral field and every geyser at the bot's bases in a term's group."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class WeightSegment:
    """One segment of a concave curve over a count: each unit up to the count it ends at is worth `weight` a
    second."""

    weight: float
    """What each unit of the segment is worth a second."""
    end_count: float = math.inf
    """The count the segment ends at, where the next begins: above 0. By default it ends at none, which only a curve's
    last segment may. A last segment that ends at a count leaves each unit past it worth nothing."""


@final
@dataclass(frozen=True, slots=True)
class WeightCurve:
    """What each further unit of a count is worth a second, less the more of them there are. It is made of segments,
    each a weight for every unit up to the count the segment ends at:
    `WeightCurve((WeightSegment(weight=1.0, end_count=30), WeightSegment(weight=0.3)))` makes each of the first 30 units
    worth 1.0 a second and each one after worth 0.3. With an `end_count` on the last segment too, each unit past that
    count is worth nothing. `constant` builds the usual ones.

    Raises `ValueError` for no segments, a weight above the one before it, a count not above the one before it, a
    segment that ends at no count above 0, one but the last that ends at none, or a last segment of a negative weight
    that ends at a count, since the nothing past it is more.
    """

    segments: tuple[WeightSegment, ...]
    """Its segments in order, the first from a count of none."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for invalid segments."""
        segments = self.segments
        if not segments:
            raise ValueError("a weight curve has no segments")
        if not all(segment.end_count > 0 for segment in segments):
            raise ValueError(f"every segment of a weight curve must end at a count above 0: {segments}")
        if any(math.isinf(segment.end_count) for segment in segments[:-1]):
            raise ValueError(f"every segment of a weight curve but the last must end at a count: {segments}")
        for earlier, later in itertools.pairwise(segments):
            if later.weight > earlier.weight:
                raise ValueError(f"a weight curve's weights must not rise: {later.weight} after {earlier.weight}")
            if later.end_count <= earlier.end_count:
                raise ValueError(f"a weight curve's counts must rise: {later.end_count} after {earlier.end_count}")
        last = segments[-1]
        if last.weight < 0 and math.isfinite(last.end_count):
            raise ValueError(
                f"a weight curve's weights must not rise: nothing past {last.end_count} after {last.weight}"
            )

    @classmethod
    def constant(cls, weight: float, *, end_count: float = math.inf) -> Self:
        """Every unit worth `weight` a second, however many there are. With an `end_count`, only each unit up to that
        count is, and none past it is worth anything: a count the bot wants, which a plan may fall short of."""
        return cls((WeightSegment(weight=weight, end_count=end_count),))

    @classmethod
    def from_weights(cls, weights: float | WeightCurve) -> WeightCurve:
        """`weights` as a curve, as a reward takes what units are worth: itself, or for a number, every unit worth that
        much.

        Raises `TypeError` for anything else, a list of segments among it."""
        if isinstance(weights, WeightCurve):
            return weights

        if not isinstance(weights, (int, float, numbers.Real)):
            raise TypeError(f"what units are worth is a number or a WeightCurve, not {weights!r}")
        return cls.constant(float(weights))

    def worth_per_second_of_count(self, count: float, *, count_factor: float = 1.0) -> float:
        """What the curve makes `count` units worth a second, together. With a `count_factor`, each segment ends at
        its count times that: what a term's `count_factor` does to its curve."""
        worth = 0.0
        count_before = 0.0
        for segment in self.segments:
            ends_at = segment.end_count * count_factor if math.isfinite(segment.end_count) else math.inf
            count_within = min(count, ends_at)
            worth += segment.weight * max(count_within - count_before, 0.0)
            count_before = max(count_before, count_within)
        return worth

    def segments_over_every_count(self) -> tuple[WeightSegment, ...]:
        """Its segments, and after a last one that ends at a count, one that makes each unit past it worth nothing."""
        if math.isinf(self.segments[-1].end_count):
            return self.segments

        return (*self.segments, WeightSegment(weight=0.0))


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class RewardTerm:
    """One part of what a plan is worth. The units of a group are counted together, each for what the group says, and
    their count is worth what the `WeightCurve` `weights` gives it a second, from the game time `start` to `end`.
    `from_units` builds one from less. A reward's terms add up, so a unit type may count in several.

    With several `groups` the curve is given the smallest of their counts, so that the term is worth only what its
    scarcest group allows: units worth something in combination, as medivacs and the infantry they heal.

    A group may also count the mineral fields and the geysers at the bot's bases, whatever their kind.

    - `UnitTypeId.MINERAL_FIELD` counts each of the state's mineral fields until it runs out, by the state's
      `mineral_field_contents`. A new base's count from the economy's `new_base_walk_time` after its townhall is done.
      Where the `expansions` a plan may take have different numbers of fields, only as many of a new base's as the
      smallest has wait for the walk, and the rest count as soon as its townhall is done.
    - `UnitTypeId.VESPENE_GEYSER` counts the geysers, with a gas building or without, but for a gas building's with no
      vespene left. A new base's count from when its townhall is done. A plan assumes that geysers never run out.

    `[{SCV: 1}, {MINERAL_FIELD: 2, VESPENE_GEYSER: 3}]` with 0.9 is 0.9 for each SCV up to 22 at a base of eight fields
    and two geysers. As fields run out, a new base becomes worth more.

    A term may have `requirements`, upgrades and unit types, and is then worth nothing until all of them are met. It is
    what units are worth more with something than without, beside the term for what they are worth anyway. An upgrade
    required must be done: marines worth more with combat shield. A plan starts such an upgrade whole over all its
    horizon, whatever the `fluid_after` of `plan_now` says. Of a unit type required, a unit must be alive: hellions
    worth more once an armory stands.

    Raises `ValueError` for no group, an `end` not later than `start`, a mineral field or a geyser among the
    requirements, one counted by another type than the two above, or a negative weight in a term of several groups or
    with requirements.
    """

    groups: Sequence[Mapping[UnitTypeId, float]]
    """The units counted, a group to a count: how much one unit of each type counts in it. Most terms have one."""
    weights: WeightCurve
    """What the count is worth a second: each further unit of it for less, the more there are."""
    start: GameTime = GameTime.ZERO
    """The game time it is worth something from: the game's start by default."""
    end: GameTime = GameTime.INFINITE
    """The game time it is worth something up to, and nothing at: none by default."""
    time_factor: Callable[[GameTime], float] | None = None
    """What the curve is multiplied by at a game time between `start` and `end`, never negative; `None` for 1
    throughout: it makes the term worth more or less as the game goes on. A plan asks it at the end of each of its
    intervals, so it misses what happens within one. Any function of a game time will do, and so will a
    `TimeDependent`, such as a `TimeCurve`."""
    count_factor: Callable[[GameTime], float] | None = None
    """What every `end_count` of the curve is multiplied by at a game time between `start` and `end`, never negative,
    each unit's weight staying what it is; `None` for 1 throughout: it makes the term want more or fewer units as the
    game goes on. It changes nothing in a curve of one segment that ends at no count. A plan asks it as it does
    `time_factor`."""
    requirements: frozenset[UnitTypeId | UpgradeId] = frozenset()
    """What the term needs to be worth anything: each upgrade among them done, and of each unit type among them a
    finished unit of the bot's alive, the type taken as the type it counts as. Each unit type costs a plan a whole
    variable an interval, so a solve takes longer with many of them."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for an invalid field."""
        if not self.groups:
            raise ValueError("a term must count a group of units at least")
        if self.end <= self.start:
            raise ValueError(f"a term must end later than it starts, not at {self.end} from {self.start}")
        self._validate_base_resources()
        segments = self.weights.segments
        if any(segment.weight < 0 for segment in segments):
            if len(self.groups) > 1:
                raise ValueError(f"a term of several groups may not hold a negative weight: {segments}")
            if self.requirements:
                raise ValueError(f"a term with requirements may not hold a negative weight: {segments}")

    def _validate_base_resources(self) -> None:
        """Raise `ValueError` for a mineral field or a geyser required, or counted by a type that is not one of
        `BASE_RESOURCE_TYPES`."""
        for base_resource_type, types_of_its_kind in (
            (UnitTypeId.MINERAL_FIELD, UnitType.AnyMineralField.type_ids),
            (UnitTypeId.VESPENE_GEYSER, UnitType.AnyVespeneGeyser.type_ids),
        ):
            if required_types := self.required_unit_types & types_of_its_kind:
                raise ValueError(
                    f"a term may count mineral fields and geysers, but not require {min(required_types).name}"
                )
            if other_types := (self.unit_types & types_of_its_kind) - {base_resource_type}:
                raise ValueError(
                    f"a term counts {base_resource_type.name} for every kind of it, not {min(other_types).name}"
                )

    @classmethod
    def from_units(
        cls,
        units: UnitTypeId | Mapping[UnitTypeId, float] | Sequence[Mapping[UnitTypeId, float]],
        weights: float | WeightCurve,
        *,
        start: GameTime = GameTime.ZERO,
        end: GameTime = GameTime.INFINITE,
        time_factor: Callable[[GameTime], float] | None = None,
        count_factor: Callable[[GameTime], float] | None = None,
        requirements: Iterable[UnitTypeId | UpgradeId] = (),
    ) -> Self:
        """A term for `units`, their count worth `weights` a second.

        `units` is one unit type; or several types counted together, as a mapping of how much one unit of each type
        counts; or a list of such mappings, for units worth something in combination, where the smallest of the
        mappings' counts is the term's. `[{MEDIVAC: 8}, {MARINE: 1, MARAUDER: 2}]` with 0.3 is 0.3 for each marine a
        medivac heals, of which it heals 8, a marauder for two: 24 marines with 2 medivacs are worth 0.3 times 16, and
        a third medivac makes it 24. What each unit is worth without the others is another term's.

        `weights` is a number, which makes every unit worth that much, or a `WeightCurve`, which makes more of them
        worth less each: `WeightCurve.constant(1.0, end_count=8)` is a count of 8 the bot wants.

        `start`, `end`, `time_factor`, `count_factor` and `requirements` are the term's own.

        Raises `TypeError` for `weights` that is neither a number nor a `WeightCurve`, and `ValueError` for what the
        class refuses.
        """
        if isinstance(units, UnitTypeId):
            groups: Sequence[Mapping[UnitTypeId, float]] = [{units: 1.0}]
        elif isinstance(units, Mapping):
            groups = [units]
        else:
            groups = units
        return cls(
            groups=groups,
            weights=WeightCurve.from_weights(weights),
            start=start,
            end=end,
            time_factor=time_factor,
            count_factor=count_factor,
            requirements=frozenset(requirements),
        )

    @property
    def unit_types(self) -> frozenset[UnitTypeId]:
        """Every unit type its groups count, `UnitTypeId.MINERAL_FIELD` and `UnitTypeId.VESPENE_GEYSER` among them."""
        return frozenset(unit_type for group in self.groups for unit_type in group)

    @property
    def required_upgrades(self) -> frozenset[UpgradeId]:
        """The upgrades among its `requirements`."""
        return frozenset(required for required in self.requirements if isinstance(required, UpgradeId))

    @property
    def required_unit_types(self) -> frozenset[UnitTypeId]:
        """The unit types among its `requirements`."""
        return frozenset(required for required in self.requirements if isinstance(required, UnitTypeId))

    def time_factor_at(self, time: GameTime) -> float:
        """What its curve is multiplied by at `time`: nothing before its `start` and from its `end`, and between them
        what its `time_factor` gives, 1 without one.

        Raises `ValueError` for a factor that is negative or not finite."""
        if not self.start <= time < self.end:
            return 0.0

        return _factor_at(self.time_factor, time, "a term's time factor")

    def count_factor_at(self, time: GameTime) -> float:
        """What the counts its curve's segments end at are multiplied by at `time`: what its `count_factor` gives, 1
        without one.

        Raises `ValueError` for a factor that is negative or not finite."""
        return _factor_at(self.count_factor, time, "a term's count factor")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Reward:
    """What a plan is worth, summed over its horizon a second at a time: the units the plan expects alive, each second
    worth what its `terms` give their counts, and the upgrades it expects done, each second discounted by `half_life`
    and multiplied by `time_factor`.

    `terminal_time` counts the state at the horizon for that much longer, as if it lasted, discounted alike. The stock
    left at the horizon is worth `resource_weight` a mineral and a vespene besides. `from_unit_weights` builds one from
    what each unit type is worth.

    Raises `ValueError` for a `half_life` not longer than 0, or a negative `terminal_time` or `resource_weight`.
    """

    terms: Sequence[RewardTerm] = ()
    """What the units are worth, each term added to the others."""
    upgrade_weights: Mapping[UpgradeId, float] = field(default_factory=dict)
    """What each upgrade done is worth a second."""
    half_life: GameTime | None = _DEFAULT_HALF_LIFE
    """The time over which a second's worth halves, from the plan's start: by default 3 minutes, so that a unit 3
    minutes into the plan counts half of what one counts now. `None` for no discount, every second of the horizon
    counting alike. A shorter one makes a plan build its army sooner and less economy first."""
    time_factor: Callable[[GameTime], float] | None = None
    """What every second's worth is multiplied by at a game time, never negative, on top of the discount of
    `half_life`; `None` for 1 throughout. With no `half_life` it is all of the discount, and it may rise as well as
    fall: `lambda time: 0.0 if time <= GameTime(minutes=4) else 1.0` makes a plan worth only what it has after 4:00,
    for a build order planned from the game's start. It multiplies what the units and the upgrades are worth, as if
    every term had it as its own `time_factor`, and not `resource_weight`. A plan asks it at the end of each of its
    intervals, so it misses what happens within one, and an interval that ends at 4:00 counts by what it gives for
    4:00. The state at the horizon counts by what it gives there. Any function of a game time will do, and so will a
    `TimeDependent`, such as a `TimeCurve`."""
    terminal_time: GameTime = GameTime.ZERO
    """How much longer the state at the horizon counts, as if the game went on from there unchanged for that long: not
    at all by default. Without it, what is done only shortly before the horizon counts for the few seconds left and
    is hardly worth making; with it, a plan goes on making units and economy up to its end."""
    resource_weight: float = _DEFAULT_RESOURCE_WEIGHT
    """What each mineral and each vespene left in stock at the horizon is worth, once and not discounted: by default
    0.0001, far less than what it could have bought under weights around 1, so that it decides only between plans
    worth the same otherwise, and a reward of much smaller weights wants it smaller in proportion. With it, a plan's
    workers bring in what they can where it buys nothing more. With 0, workers may stand idle where minerals buy
    nothing more, so that a plan's stocks read less than its workers would bring in."""

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        """Raise `ValueError` for an invalid field."""
        if self.half_life is not None and self.half_life <= GameTime.ZERO:
            raise ValueError(f"a half-life must be longer than 0, not {self.half_life}")
        if self.terminal_time < GameTime.ZERO:
            raise ValueError(f"terminal_time must not be negative, not {self.terminal_time}")
        if self.resource_weight < 0:
            raise ValueError(f"resource_weight must not be negative, not {self.resource_weight}")

    @classmethod
    def from_unit_weights(
        cls,
        unit_weights: Mapping[UnitTypeId, float | WeightCurve],
        *,
        terms: Sequence[RewardTerm] = (),
        upgrade_weights: Mapping[UpgradeId, float] | None = None,
        half_life: GameTime | None = _DEFAULT_HALF_LIFE,
        time_factor: Callable[[GameTime], float] | None = None,
        terminal_time: GameTime = GameTime.ZERO,
        resource_weight: float = _DEFAULT_RESOURCE_WEIGHT,
    ) -> Self:
        """A reward of a term for each unit type of `unit_weights`, at any time: one number for what each unit of it is
        worth a second, or a `WeightCurve` where more of them are worth less each. `terms` come after them, and the rest
        is the reward's own."""
        terms_of_unit_weights = [RewardTerm.from_units(unit_type, weight) for unit_type, weight in unit_weights.items()]
        return cls(
            terms=(*terms_of_unit_weights, *terms),
            upgrade_weights={} if upgrade_weights is None else upgrade_weights,
            half_life=half_life,
            time_factor=time_factor,
            terminal_time=terminal_time,
            resource_weight=resource_weight,
        )

    @property
    def unit_types(self) -> frozenset[UnitTypeId]:
        """Every unit type it involves: those its terms count, and those they require."""
        return frozenset[UnitTypeId]().union(*(term.unit_types | term.required_unit_types for term in self.terms))

    @property
    def upgrades(self) -> frozenset[UpgradeId]:
        """Every upgrade it involves: those weighted, and those its terms require."""
        return frozenset(self.upgrade_weights).union(*(term.required_upgrades for term in self.terms))

    def time_factor_at(self, time: GameTime) -> float:
        """What a second's worth is multiplied by at `time`: what its `time_factor` gives, 1 without one.

        Raises `ValueError` for a factor that is negative or not finite."""
        return _factor_at(self.time_factor, time, "a reward's time factor")


def _factor_at(factor_of: Callable[[GameTime], float] | None, time: GameTime, name: str) -> float:
    """What `factor_of` gives for `time`, 1 if it is `None`; raises `ValueError` unless it is a number not below 0,
    naming the factor `name`, as "a term's time factor"."""
    if factor_of is None:
        return 1.0

    factor = factor_of(time)
    if not 0 <= factor < math.inf:
        raise ValueError(f"{name} must be a number not below 0, not {factor} at {time}")
    return factor
