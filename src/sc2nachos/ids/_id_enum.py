"""The base of every curated id enum, which names the raw catalog member of an id it leaves out."""

from collections.abc import Iterable, Iterator, Sequence
from enum import nonmember
from types import MappingProxyType
from typing import Any, Self

from sc2nachos._shared.readable_int_enum import ReadableIntEnum, UnknownValueError
from sc2nachos.ids import raw


class UncuratedIdError(UnknownValueError):
    """The game reported an id the curated enum leaves out."""

    def __init__(self, enum: type[ReadableIntEnum], value: int) -> None:
        catalog: type[ReadableIntEnum] = getattr(raw, f"Raw{enum.__name__}")
        try:
            name = str(catalog(value))
        except ValueError:
            name = f"not in {catalog.__name__} either"
        super().__init__(enum, value)
        self.args = (f"{enum.__name__} has no member for id {value} ({name})",)


class IdEnum(ReadableIntEnum):
    """A curated enum of game ids, each member defined by its raw catalog member.

    A member's `game_id` is the id the game has for it. Its value as an integer is that plus its enum's own offset
    (`_VALUE_OFFSET`), so that no two members of different enums are equal: the game numbers each kind of id from zero,
    a supply depot and Infernal Pre-Igniter both 19, and members of one number would be one key of a mapping. The
    offsets are multiples of 2**32, so a member written where the game expects an id is out of range there and raises,
    rather than name something else. A member is never false, `AbilityId.NULL` and `UnitTypeId.NOT_A_UNIT` neither.

    `read` and `get` take a game id, also one that is not a member's own but reads as one (`_REMAPPED_IDS`), and give
    a member of the enum back as it is. Calling the enum takes a member's own game id alone, as reading the game's
    tables needs, and raises `ValueError` on an id it leaves out, as any enum does; `read` raises `UncuratedIdError`,
    which names the raw catalog member.
    `_read_each` reads several game ids, passing over those that say nothing (`_SKIPPED_IDS`).

    A member assigned `auto()` is a custom id, one the game does not have: its `game_id` is the next from
    `CUSTOM_ID_OFFSET` up after the custom ids defined before it. It depends on its place among them, so a custom id
    is never written down by number.
    """

    CUSTOM_ID_OFFSET = nonmember(1_000_000)
    """The `game_id` of the first custom id, above every id the game has. It is a game id, not a value: a custom id's
    value is its enum's `_VALUE_OFFSET` above its `game_id`, as every member's is."""

    _VALUE_OFFSET = nonmember(0)
    """What a member's value is above its `game_id`: a multiple of 2**32, and each enum's own."""

    _REMAPPED_IDS = nonmember(MappingProxyType[int, int]({}))
    """Game ids that are no member's own, each with the game id of the member it reads as. An enum sets its own where
    the game has such ids."""

    _SKIPPED_IDS = nonmember(frozenset[int]())
    """Game ids that are no member's own and that `_read_each` passes over, as saying nothing. An enum sets its own
    where the game reports such ids."""

    _MEMBER_READ_FROM_GAME_ID = nonmember(MappingProxyType[int, Any]({}))
    """The member each game id reads as. `read` and `get` look a game id up here, which is one step. Adding the offset
    and asking the enum for the member of that value would be slower, and take one more step for a remapped id.

    The keys are each member's own game id, the remapped ids, and each member's value, so that a member reads as
    itself. Each enum's own, filled once its members are made."""

    def __new__(cls, game_id: int) -> Self:
        value = cls._VALUE_OFFSET + game_id
        member = int.__new__(cls, value)
        member._value_ = value
        return member

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        member_by_game_id = {member.game_id: member for member in cls}
        cls._MEMBER_READ_FROM_GAME_ID = MappingProxyType(
            member_by_game_id
            | {int(remapped): member_by_game_id[int(own)] for remapped, own in cls._REMAPPED_IDS.items()}
            | {member.value: member for member in cls}
        )

    @staticmethod
    def _generate_next_value_(name: str, start: int, count: int, last_values: Sequence[int]) -> int:
        # The values assigned so far, which are game ids: the offset is added as each member is made.
        first = IdEnum.CUSTOM_ID_OFFSET
        return max((value for value in last_values if value >= first), default=first - 1) + 1

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        """The member whose own game id `value` is, so that calling the enum with a game id gives its member, as
        calling it with a value does. Reading the game's tables needs it: a remapped id has a row of its own there,
        which is not its member's row, so `read` would not do."""
        member = cls._MEMBER_READ_FROM_GAME_ID.get(value)  # pyright: ignore[reportArgumentType, reportCallIssue]
        return member if member is not None and member.game_id == value else None

    def __repr__(self) -> str:
        return f"<{type(self).__name__}.{self.name}: {self.game_id}>"

    def __format__(self, format_spec: str) -> str:
        if format_spec:
            return int.__format__(self.game_id, format_spec)
        return str(self)

    @property
    def game_id(self) -> int:
        """The id the game has for it, or for a custom id, a number above every id of the game's."""
        # Worked out from the value: there is no second number to keep in step with it, or to overwrite.
        return self._value_ - self._VALUE_OFFSET

    @property
    def is_custom(self) -> bool:
        """Whether this is a custom id: the game has none of it. NachOS sends a custom ability as one of the game's, and
        never sends a buff."""
        return self.game_id >= self.CUSTOM_ID_OFFSET

    @classmethod
    def read(cls, value: int) -> Self:
        """The member the game id `value` reads as: the member whose id it is, or the one a remapped id reads as. A
        member of this enum reads as itself. Raises `UncuratedIdError` if there is none."""
        if (member := cls._MEMBER_READ_FROM_GAME_ID.get(value)) is None:
            raise cls._unknown(value)
        return member

    @classmethod
    def _read_each(cls, values: Iterable[int]) -> Iterator[Self]:
        """The member each game id of `values` reads as, as `read` gives it, in their order, passing over the skipped
        ids."""
        skipped = cls._SKIPPED_IDS
        return (cls.read(value) for value in values if value not in skipped)

    @classmethod
    def get(cls, value: int) -> Self | None:
        """The member the game id `value` reads as, as `read` gives it; `None` if `value` is zero or there is none."""
        if not value:
            return None
        return cls._MEMBER_READ_FROM_GAME_ID.get(value)

    @classmethod
    def _unknown(cls, value: int) -> UnknownValueError:
        return UncuratedIdError(cls, value)
