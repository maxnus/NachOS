"""Identifier enums: the curated public API and the raw catalog it is defined from."""

import copy
import importlib.util
import pickle
import re
from collections.abc import Callable
from enum import auto
from pathlib import Path

import pytest
from s2clientprotocol import debug_pb2, raw_pb2

from sc2nachos._shared.readable_int_enum import ReadableIntEnum
from sc2nachos.ids import AbilityId, BuffId, EffectId, UncuratedIdError, UnitTypeId, UpgradeId
from sc2nachos.ids._id_enum import IdEnum
from sc2nachos.ids.raw import RawAbilityId, RawBuffId, RawEffectId, RawUnitTypeId, RawUpgradeId

CURATED = (UnitTypeId, AbilityId, UpgradeId, BuffId, EffectId)
RAW = (RawUnitTypeId, RawAbilityId, RawUpgradeId, RawBuffId, RawEffectId)
PAIRS = tuple(zip(CURATED, RAW, strict=True))
# A member's line in an enum's source, and what it is assigned.
_MEMBER = re.compile(r"^    [A-Z][A-Z0-9_]* = (.+)$")


def _game_ids(enum: type[IdEnum]) -> list[IdEnum]:
    """The members of `enum` the game has, leaving out custom ids."""
    return [member for member in enum if not member.is_custom]


@pytest.mark.parametrize("enum", CURATED + RAW)
def test_ids_are_readable_int_enums(enum: type[ReadableIntEnum]) -> None:
    """Every id enum is an int enum that prints as its name."""
    assert issubclass(enum, ReadableIntEnum)
    member = next(iter(enum))
    assert isinstance(member, int)
    assert str(member) == f"{enum.__name__}.{member.name}"
    assert f"{member}" == str(member)


@pytest.mark.parametrize("enum", RAW)
def test_a_raw_id_formats_as_its_number_with_a_format_spec(enum: type[ReadableIntEnum]) -> None:
    member = next(iter(enum))
    assert f"{member:d}" == str(int(member))


@pytest.mark.parametrize("enum", CURATED)
def test_a_curated_id_shows_the_games_id_in_its_repr_and_with_a_format_spec(enum: type[IdEnum]) -> None:
    member = next(iter(enum))
    assert repr(member) == f"<{enum.__name__}.{member.name}: {member.game_id}>"
    assert f"{member:d}" == str(member.game_id)


@pytest.mark.parametrize("enum", CURATED)
def test_curated_members_are_not_bare_integers(enum: type[ReadableIntEnum]) -> None:
    """Curated modules define members from the raw catalog, never as literal ids, and custom ids by `auto()`, which
    numbers them above the game's.

    No game id is written as a number, so a patch that renumbers something needs a regeneration, not a hand-edit.
    """
    import inspect

    source = inspect.getsource(enum)
    assignments = [member[1].strip() for line in source.splitlines() if (member := _MEMBER.match(line))]
    assert assignments, f"{enum.__name__} has no members"
    for assignment in assignments:
        literal = f"{enum.__name__} member assigned a literal: {assignment}"
        assert assignment.startswith("Raw") or assignment == "auto()", literal


@pytest.mark.parametrize(("curated", "raw"), PAIRS)
def test_a_curated_members_game_id_is_its_raw_counterparts(curated: type[IdEnum], raw: type[ReadableIntEnum]) -> None:
    """A curated member holds the game's id, and is read back from it. It is not equal to the id itself, nor to its
    raw counterpart."""
    for member in _game_ids(curated):
        counterpart = raw(member.game_id)
        assert curated.read(counterpart) is member
        assert curated(member.game_id) is member
        assert member != counterpart
        assert member != member.game_id


def test_no_two_members_of_different_enums_are_equal() -> None:
    """The game numbers each kind of id from zero: a supply depot and Infernal Pre-Igniter are both 19. As members they
    differ, and are two keys of one mapping."""
    assert UnitTypeId.SUPPLY_DEPOT.game_id == UpgradeId.BLUE_FLAME.game_id == 19
    assert UnitTypeId.SUPPLY_DEPOT != UpgradeId.BLUE_FLAME
    assert len({UnitTypeId.SUPPLY_DEPOT: 0, UpgradeId.BLUE_FLAME: 1}) == 2
    every_member = [member for enum in CURATED for member in enum]
    assert len(set(every_member)) == len(every_member)


def test_each_enums_values_start_at_a_multiple_of_two_to_the_32_of_its_own() -> None:
    offsets = [enum._VALUE_OFFSET for enum in CURATED]
    assert len(set(offsets)) == len(offsets)
    assert all(offset > 0 and offset % 2**32 == 0 for offset in offsets)
    for enum in CURATED:
        assert all(int(member) == enum._VALUE_OFFSET + member.game_id for member in enum)
        assert all(0 <= member.game_id < 2**32 for member in enum)


@pytest.mark.parametrize(
    "write",
    [
        lambda: raw_pb2.ActionRawUnitCommand(ability_id=AbilityId.MOVE),
        lambda: raw_pb2.Unit(unit_type=UnitTypeId.MARINE),
        lambda: raw_pb2.Unit(buff_ids=[BuffId.MARINE_STIMMED]),
        lambda: raw_pb2.PlayerRaw(upgrade_ids=[UpgradeId.STIMPACK]),
        lambda: raw_pb2.Effect(effect_id=EffectId.HIGH_TEMPLAR_STORM),
        lambda: debug_pb2.DebugCreateUnit(unit_type=UnitTypeId.MARINE),
    ],
    ids=["an ability", "a unit type", "a buff", "an upgrade", "an effect", "a unit type to create"],
)
def test_a_member_written_where_the_game_expects_an_id_raises(write: Callable[[], object]) -> None:
    """Its value is out of range of every id the game's messages hold, so it never names something else."""
    with pytest.raises(ValueError, match="out of range"):
        write()


def test_a_members_game_id_is_what_the_games_messages_take() -> None:
    assert raw_pb2.ActionRawUnitCommand(ability_id=AbilityId.MOVE.game_id).ability_id == RawAbilityId.Move


def test_a_members_game_id_cannot_be_overwritten() -> None:
    with pytest.raises(AttributeError):
        UnitTypeId.MARINE.game_id = 1  # pyright: ignore[reportAttributeAccessIssue]
    assert UnitTypeId.MARINE.game_id == RawUnitTypeId.Marine


@pytest.mark.parametrize("member", [AbilityId.NULL, UnitTypeId.NOT_A_UNIT, UnitTypeId.MARINE])
def test_a_member_is_never_false(member: IdEnum) -> None:
    """The member for the game's id 0 neither: it is told from the others by `is`."""
    assert member


@pytest.mark.parametrize("enum", CURATED)
def test_a_member_is_itself_copied_and_pickled(enum: type[IdEnum]) -> None:
    member = next(iter(enum))
    assert copy.deepcopy(member) is member
    assert pickle.loads(pickle.dumps(member)) is member


@pytest.mark.parametrize(("curated", "raw"), PAIRS)
def test_curated_is_a_subset_of_the_catalog(curated: type[IdEnum], raw: type[ReadableIntEnum]) -> None:
    """Every curated id the game has exists in the generated catalog — curation filters, and invents only custom
    ids."""
    catalog = {int(member) for member in raw}
    assert {member.game_id for member in _game_ids(curated)} <= catalog


def test_auto_numbers_custom_ids_after_each_other_whatever_game_ids_lie_between() -> None:
    class Sample(IdEnum):
        GAME = RawAbilityId.Smart
        FIRST = auto()
        OTHER_GAME = RawAbilityId.Stop
        SECOND = auto()

    assert (Sample.FIRST.game_id, Sample.SECOND.game_id) == (IdEnum._CUSTOM_ID_OFFSET, IdEnum._CUSTOM_ID_OFFSET + 1)
    assert Sample.FIRST.is_custom and not Sample.GAME.is_custom


def test_custom_abilities_lie_above_every_game_id() -> None:
    custom = [member for member in AbilityId if member.is_custom]
    assert custom, "there are custom abilities"
    assert min(member.game_id for member in custom) > max(int(member) for member in RawAbilityId)


@pytest.mark.parametrize("enum", CURATED + RAW)
def test_ids_are_unique(enum: type[ReadableIntEnum]) -> None:
    """No two names share an id.

    An `IntEnum` makes a second name for an id an alias of the first, so two spellings of one ability would read as
    the same member instead of failing.
    """
    assert len(enum.__members__) == len({int(member) for member in enum}), f"{enum.__name__} has aliased members"


@pytest.mark.parametrize("enum", CURATED)
def test_game_ids_are_unique(enum: type[IdEnum]) -> None:
    assert len(enum.__members__) == len({member.game_id for member in enum})


@pytest.mark.parametrize("enum", CURATED)
def test_unknown_ids_raise(enum: type[IdEnum]) -> None:
    """An id outside the curated set raises instead of resolving to a fallback.

    A missing id is a gap to fill, so it fails loudly. A permissive mode, if ever wanted, goes in `_missing_`.
    """
    unknown = max(member.game_id for member in enum) + 10_000
    with pytest.raises(ValueError):
        enum(unknown)
    with pytest.raises(UncuratedIdError):
        enum.read(unknown)
    assert enum.get(unknown) is None


@pytest.mark.parametrize("enum", CURATED)
def test_a_member_reads_as_itself_and_as_no_member_of_another_enum(enum: type[IdEnum]) -> None:
    for member in enum:
        assert enum.read(member) is member
        assert enum.get(member) is member
        assert enum(member) is member
    for other in CURATED:
        if other is not enum:
            assert all(other.get(member) is None for member in enum)
            with pytest.raises(UncuratedIdError):
                other.read(next(iter(enum)))


@pytest.mark.parametrize(
    ("reported", "ordered"),
    [
        (RawAbilityId.LiberatorMorphtoAG_LiberatorAGMode, AbilityId.LIBERATOR_SIEGE_AT),
        (RawAbilityId.LiberatorMorphtoAA_LiberatorAAMode, AbilityId.UNSIEGE),
        (RawAbilityId.SiegeMode_SiegeMode, AbilityId.SIEGE),
        (RawAbilityId.Morph_ObserverMode, AbilityId.UNSIEGE),
        (RawAbilityId.Archon_Warp_Target, AbilityId.MORPH_ARCHON),
        (RawAbilityId.Effect_Stim, AbilityId.STIM),
        (RawAbilityId.Effect_Stim_Marauder, AbilityId.STIM),
        (RawAbilityId.Effect_Stim_Marauder_Redirect, AbilityId.STIM),
        (RawAbilityId.Effect_Stim_Marine_Redirect, AbilityId.STIM),
    ],
)
def test_an_id_a_unit_reports_for_another_reads_as_the_one_commanded(
    reported: RawAbilityId, ordered: AbilityId
) -> None:
    """Read and got, it is the member; called, it is not one, since the game's tables hold a row of its own."""
    assert AbilityId.read(reported) is ordered
    assert AbilityId.get(reported) is ordered
    with pytest.raises(ValueError):
        AbilityId(reported)


@pytest.mark.parametrize(("curated", "raw"), PAIRS)
def test_the_skipped_ids_are_in_the_catalog_and_no_members_own(
    curated: type[IdEnum], raw: type[ReadableIntEnum]
) -> None:
    """A collection read from the game passes over them, so none may be read as a member too."""
    skipped = {int(game_id) for game_id in curated._SKIPPED_IDS}
    assert skipped <= {int(member) for member in raw}
    assert not skipped & ({member.game_id for member in curated} | set(curated._REMAPPED_IDS))


def test_reading_several_ids_passes_over_the_skipped_ones_and_reads_the_rest_as_read_does() -> None:
    gas = RawBuffId.CarryHarvestableVespeneGeyserGas
    members_read = BuffId._read_each([RawBuffId.ParasiticBombUnitKU, gas, RawBuffId.Stimpack])
    assert list(members_read) == [BuffId.CARRYING_GAS, BuffId.MARINE_STIMMED]
    with pytest.raises(UncuratedIdError, match="DutchMarauderSlow"):
        list(BuffId._read_each([RawBuffId.DutchMarauderSlow]))


@pytest.mark.parametrize(
    "game_id",
    [
        RawBuffId.CarryHarvestableVespeneGeyserGas,
        RawBuffId.CarryHarvestableVespeneGeyserGasProtoss,
        RawBuffId.CarryHarvestableVespeneGeyserGasZerg,
    ],
)
def test_every_races_gas_reads_as_one_buff(game_id: RawBuffId) -> None:
    """Each race's worker carries gas under a game id of its own, and the game has none for all three, so NachOS
    reads each as a custom id, as it reads a tank's siege mode and an observer's surveillance mode as `SIEGE`."""
    assert BuffId.CARRYING_GAS.is_custom
    assert BuffId.read(game_id) is BuffId.CARRYING_GAS
    assert BuffId.get(game_id) is BuffId.CARRYING_GAS


@pytest.mark.parametrize("enum", CURATED)
def test_a_remapped_id_is_no_members_own_and_reads_as_a_member(enum: type[IdEnum]) -> None:
    """Calling the enum must not answer a remapped id, since the game's tables hold a row of its own under it."""
    own_game_ids = {member.game_id for member in enum}
    for remapped, own in enum._REMAPPED_IDS.items():
        assert remapped not in own_game_ids
        assert own in own_game_ids
        assert enum.read(remapped).game_id == own
        with pytest.raises(ValueError):
            enum(remapped)


def test_known_ids_have_expected_values() -> None:
    """A few ids pinned to the game's numbering, as a canary for a bad regeneration."""
    assert UnitTypeId.SCV.game_id == 45
    assert UnitTypeId.MARINE.game_id == 48
    assert UnitTypeId.COMMAND_CENTER.game_id == 18
    assert AbilityId.SMART.game_id == 1


def test_renaming_preserves_identity() -> None:
    """A curated name may differ from Blizzard's and still be the same id."""
    assert RawUnitTypeId.LurkerMP == UnitTypeId.LURKER.game_id
    assert RawUnitTypeId.Lurker != UnitTypeId.LURKER.game_id


def test_a_buff_is_the_id_the_game_puts_on_units() -> None:
    """Where the catalog has two spellings for one buff, the curated name is the one the game reports (in game).

    Concussive shells put `Slow` on their target, never `DutchMarauderSlow`, and an immortal's Barrier is
    `TakenDamage`, never `ImmortalOverload`.
    """
    assert RawBuffId.Slow == BuffId.MARAUDER_CONCUSSIVE_SHELLS_SLOW.game_id
    assert RawBuffId.TakenDamage == BuffId.IMMORTAL_BARRIER.game_id
    assert RawBuffId.DutchMarauderSlow.value not in {member.game_id for member in BuffId}
    assert RawBuffId.ImmortalOverload.value not in {member.game_id for member in BuffId}


def test_the_raw_catalog_is_as_generated_from_stableid() -> None:
    path = Path(__file__).parents[1] / "tools" / "generate_ids.py"
    spec = importlib.util.spec_from_file_location("generate_ids", path)
    assert spec is not None and spec.loader is not None
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    for module, text in generator.render().items():
        assert module.read_text(encoding="utf-8") == text, "run tools/generate_ids.py"
