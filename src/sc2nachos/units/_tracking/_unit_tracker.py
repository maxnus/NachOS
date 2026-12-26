"""Which unit each tag in a game's observations is, and which units are in the last observation, out of it, or
dead."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from s2clientprotocol import raw_pb2

from sc2nachos.gamedata._techtree import TECH_TREE
from sc2nachos.gamedata._unit_type import UnitType
from sc2nachos.ids import AbilityId
from sc2nachos.units._errors import UnitIdsExhaustedError, UnknownTagError
from sc2nachos.units._own_unit import OwnUnit
from sc2nachos.units._unit import _IDS_PER_ALLIANCE, Unit, _SideOrTypeChange
from sc2nachos.units._units import Units

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from sc2nachos.units._tracking._tracker import _Tracker

_VISIBLE_DISPLAY = raw_pb2.DisplayType.Visible
_IN_FOG_DISPLAY = raw_pb2.DisplayType.Snapshot
_OWN_ALLIANCE = raw_pb2.Alliance.Self
_ENEMY_ALLIANCE = raw_pb2.Alliance.Enemy
# The structures that can leave the spot they are remembered at: those offered a lift or an uproot, in their grounded
# forms alone, since one lifted off or uprooted, like a viking in either form, is never remembered in the fog (stated).
# By game id, as a unit's report has its type.
_MOVABLE_UNIT_TYPE_IDS = frozenset(
    unit_type.game_id
    for ability in (AbilityId.LIFT, AbilityId.UPROOT)
    for unit_type in TECH_TREE.ability(ability).performers
)

type _UnitsByTag = dict[int, Unit[Any]]


class _UnitTracker:
    """The units of one game, one object under one id each whatever tags the game reports it under, and which of
    them are in the last observation, out of it, or dead."""

    __slots__ = (
        "_by_tag",
        "_id_provider",
        "_ids",
        "_ignored_tags",
        "_in_fog_tags",
        "_known_units",
        "_present_townhalls",
        "_present_units",
        "_present_units_by_tag",
        "_tracker",
        "_unfinished",
        "_units_by_id",
        "_units_seen_per_alliance",
        "_unlisted_units",
    )

    def __init__(self, tracker: _Tracker, *, id_provider: Callable[[raw_pb2.Unit], int] | None = None) -> None:
        """Track the units of `tracker`'s game, each new one under its alliance's next id, or under the id
        `id_provider` gives the report it is first seen in."""
        self._tracker = tracker
        # The id each new unit gets, from the report it is first seen in.
        self._id_provider = self._next_id_in_alliance if id_provider is None else id_provider
        # Every tag of a living unit: a tag in sight for good, a tag in the fog until it leaves.
        self._by_tag: _UnitsByTag = {}
        # The tags among those of structures in the fog. Such a tag never comes back once it leaves.
        self._in_fog_tags: set[int] = set()
        # Fog tags of structures seen elsewhere since, ignored for as long as the game keeps listing them: each update
        # keeps those it still lists and those it newly ignores.
        self._ignored_tags: set[int] = set()
        # Every tag ever linked, dead units' included, mapped to its id, and every unit ever created, by id.
        self._ids: dict[int, int] = {}
        self._units_by_id: dict[int, Unit[Any]] = {}
        # The last observation's units, by the tag each was reported under, and as a collection.
        self._present_units_by_tag: _UnitsByTag = {}
        self._present_units: Units[Unit[Any]] = Units()
        # The living units out of the observation, by id.
        self._unlisted_units: dict[int, Unit[Any]] = {}
        self._known_units: Units[Unit[Any]] | None = None
        self._present_townhalls: Units[Unit[UnitType.Townhall]] | None = None
        # This player's units first seen unfinished and not finished since, by id.
        self._unfinished: dict[int, OwnUnit[Any]] = {}
        # How many units of each alliance have been seen, indexed by alliance value. Ids are made from these.
        self._units_seen_per_alliance = [0] * 5

    @property
    def present(self) -> Units[Unit[Any]]:
        """Every unit in the last observation, in the order the game listed them."""
        return self._present_units

    @property
    def present_townhalls(self) -> Units[Unit[UnitType.Townhall]]:
        """The townhalls in the last observation, kept until the next."""
        if self._present_townhalls is None:
            self._present_townhalls = self._present_units.of_type(UnitType.Townhall)
        return self._present_townhalls

    @property
    def known(self) -> Units[Unit[Any]]:
        """Every unit not known to be dead: those in the last observation, then the unlisted ones."""
        if self._known_units is None:
            self._known_units = Units((*self._present_units, *self._unlisted_units.values()))
        return self._known_units

    def by_tag(self, tag: int) -> Unit[Any]:
        """The unit the game reported under `tag`, dead or alive."""
        try:
            return self._units_by_id[self._ids[tag]]
        except KeyError:
            raise UnknownTagError(f"the game never reported a unit under tag {tag}") from None

    def get_by_tag(self, tag: int) -> Unit[Any] | None:
        """The unit the game reported under `tag`, dead or alive, or `None` if it never reported one."""
        unit_id = self._ids.get(tag)
        return None if unit_id is None else self._units_by_id[unit_id]

    def update(self, observation: raw_pb2.ObservationRaw, step: int) -> None:
        """Take in the units the observation at `step` reports, and the deaths it reports."""
        dead = observation.event.dead_units
        present = self._update_units(observation.units, step, dead)
        self._update_deaths(dead, present)
        if self._unfinished:
            self._update_unfinished_units()
        self._set_present_units(present)

    def _update_units(self, reports: Sequence[raw_pb2.Unit], step: int, dead: Iterable[int]) -> _UnitsByTag:
        """Take in the units the observation lists, and mark those that left it unlisted, or dead where they must be.

        Returns the listed units by tag, in the order the game listed them.
        """
        previous = self._present_units_by_tag
        present, new = self._update_known_tags(reports, previous, step)
        dead_tags = set(dead)
        if new:
            self._identify_new_tags(new, previous, present, step, dead_tags)
            # New units were added after the rest, so restore the game's order.
            present = {report.tag: present[report.tag] for report in reports if report.tag in present}
        self._handle_departed_units(previous, present, step, dead_tags)
        return present

    def _update_deaths(self, dead: Iterable[int], present: _UnitsByTag) -> None:
        """Mark dead each unit the observation reports dead, and each used-up unit that became a structure, and drop
        the dead from the enemy units that left sight."""
        for tag in dead:
            if (unit := self._by_tag.get(tag)) is not None:
                self._mark_unit_dead(unit, present, reported=True)
        self._tracker.builder_tracker.update(present)
        changes = self._tracker.last_changes
        if changes.enemy_units_left_sight:
            # A unit that died left the observation first, so it was recorded as leaving sight.
            changes.enemy_units_left_sight = [unit for unit in changes.enemy_units_left_sight if not unit._dead]

    def _set_present_units(self, present: _UnitsByTag) -> None:
        """Make `present` the last observation's units, and forget what was computed from the previous one."""
        self._present_units_by_tag = present
        self._present_units = Units(present.values())
        self._known_units = None
        self._present_townhalls = None
        self._tracker.builder_tracker.forget_observation()

    def _update_known_tags(
        self, reports: Iterable[raw_pb2.Unit], previous: _UnitsByTag, step: int
    ) -> tuple[_UnitsByTag, list[raw_pb2.Unit]]:
        """Update the unit behind every tag already linked. Returns those units by tag, and the reports left over.

        Removes each updated unit from `previous`, which is left holding the tags that did not come back.
        """
        present: _UnitsByTag = {}
        new: list[raw_pb2.Unit] = []
        by_tag = self._by_tag
        ignored = self._ignored_tags
        still_ignored: list[int] = []
        pop_previous = previous.pop
        # Runs for every unit in every observation, so the common case, a tag also in the last observation, comes
        # first.
        for report in reports:
            tag = report.tag
            if not tag:
                # A radar blip or a structure placed but not yet started. Neither is a unit yet.
                continue
            unit = pop_previous(tag, None)
            if unit is None:
                if tag in ignored:
                    still_ignored.append(tag)
                    continue
                unit = by_tag.get(tag)
                if unit is None:
                    # The game may list a copy of one of this player's structures in the fog, under a tag of its own,
                    # where the structure itself stands listed in sight (in game). It tells nothing new.
                    if report.display_type != _IN_FOG_DISPLAY or report.alliance != _OWN_ALLIANCE:
                        new.append(report)
                    continue
                self._observe_under_linked_tag(unit, report, previous, present, still_ignored)
            if (side_or_type_change := unit._update(report, step)) is not None:
                self._record_side_or_type_change(unit, side_or_type_change)
            present[tag] = unit
        if ignored:
            self._ignored_tags = set(still_ignored)
        return present, new

    def _observe_under_linked_tag(
        self,
        unit: Unit[Any],
        report: raw_pb2.Unit,
        previous: _UnitsByTag,
        present: _UnitsByTag,
        still_ignored: list[int],
    ) -> None:
        """Observe `unit` under `report`'s tag, linked to it already, though the last observation did not list it under
        that tag: a unit back in the observation, or a structure back in sight whose fog copy the last observation
        listed. That copy is ignored from now on: its tag is dropped from `previous` and `present`, and added to
        `still_ignored`."""
        if not unit._listed:
            del self._unlisted_units[unit._id]
            self._record_entered_sight(unit, report)
        elif unit._tag in self._in_fog_tags:
            still_ignored.append(unit._tag)
            self._ignore_structure_fog_copy(unit._tag, previous, present)
            self._record_entered_sight(unit, report)
        unit._tag = report.tag

    def _record_side_or_type_change(self, unit: Unit[Any], side_or_type_change: _SideOrTypeChange) -> None:
        """Record what a report changed of `unit`'s side and type."""
        tracker_changes = self._tracker.last_changes
        if (previous_alliance := side_or_type_change.previous_alliance) is not None:
            tracker_changes.units_alliance_changed.append((unit, previous_alliance))
        if (previous_type := side_or_type_change.previous_type) is not None:
            tracker_changes.units_type_changed.append((unit, previous_type))

    def _record_entered_sight(self, unit: Unit[Any], report: raw_pb2.Unit) -> None:
        """Record an enemy unit back in sight after being out of the observation or in the fog."""
        if report.alliance == _ENEMY_ALLIANCE and report.display_type != _IN_FOG_DISPLAY:
            self._tracker.last_changes.enemy_units_entered_sight.append(unit)

    def _ignore_structure_fog_copy(self, tag: int, previous: _UnitsByTag, present: _UnitsByTag) -> None:
        """Ignore for good the fog copy under `tag` of a structure that is back in sight.

        A structure that lifts off or uproots out of sight and is seen elsewhere keeps its fog copy listed where it
        was, until that spot is in sight too (in game).
        """
        self._in_fog_tags.discard(tag)
        del self._by_tag[tag]
        self._ignored_tags.add(tag)
        previous.pop(tag, None)
        present.pop(tag, None)

    def _identify_new_tags(
        self, reports: list[raw_pb2.Unit], previous: _UnitsByTag, present: _UnitsByTag, step: int, dead: set[int]
    ) -> None:
        """Identify the unit behind each report under a new tag: a structure passing between vision and fog, or a
        new unit.

        A structure going out of sight is replaced, in the same observation, by a fog copy at the same position under
        a new tag. So is a fog copy, when the structure was seen and lost again between two observations (in game);
        a structure killed out of sight and made again at its spot, seen so, comes the same way, and is taken for the
        old one until it is seen. A fog copy shown visible swaps the other way only for a unit never seen visible,
        such as a mineral field first listed in the fog: one seen visible comes back under its first tag (in game), so
        a new tag shown visible at its spot is a new unit, such as a structure rebuilt where it died out of sight. The
        type is not compared, since a structure can change form between the two observations, as a supply depot
        lowering does (in game). The alliance is compared, since a refinery stands at the same position as its geyser.
        A unit reported dead under either of its tags is none of them.
        """
        # The units that left this observation without dying or being updated under another tag, and among them this
        # player's units that had an order, one of which may have become a structure.
        departed: dict[tuple[int, float, float], Unit[Any]] = {}
        ordered: list[OwnUnit[Any]] = []
        for unit in previous.values():
            if unit._step != step and not _holds_a_tag_of(dead, unit):
                last_report = unit._latest_report
                departed[(last_report.alliance, last_report.pos.x, last_report.pos.y)] = unit
                if isinstance(unit, OwnUnit) and last_report.orders:
                    ordered.append(unit)
        for report in reports:
            display = report.display_type
            unit = departed.pop((report.alliance, report.pos.x, report.pos.y), None)
            if unit is not None and _new_tag_is_same_unit(unit, display):
                # A copy remembered afresh was out of sight at both observations, so it entered and left nothing.
                if report.alliance == _ENEMY_ALLIANCE and unit._latest_report.display_type != display:
                    changes = self._tracker.last_changes
                    entered = display == _VISIBLE_DISPLAY
                    sight = changes.enemy_units_entered_sight if entered else changes.enemy_units_left_sight
                    sight.append(unit)
                unit._tag = report.tag
                if (side_or_type_change := unit._update(report, step)) is not None:
                    self._record_side_or_type_change(unit, side_or_type_change)
            else:
                unit = self._create_unit(report, step)
                if ordered and isinstance(unit, OwnUnit):
                    self._tracker.builder_tracker.link_builder(unit, ordered)
            tag = report.tag
            self._by_tag[tag] = unit
            self._ids[tag] = unit._id
            if display == _IN_FOG_DISPLAY:
                self._in_fog_tags.add(tag)
            present[tag] = unit

    def _update_unfinished_units(self) -> None:
        """Record each of this player's unfinished units that has finished, and forget those and the dead ones."""
        for unit_id, unit in list(self._unfinished.items()):
            if unit._dead:
                del self._unfinished[unit_id]
            elif unit._latest_report.build_progress == 1.0:
                del self._unfinished[unit_id]
                self._tracker.last_changes.own_units_finished.append(unit)

    def _handle_departed_units(self, departed: _UnitsByTag, present: _UnitsByTag, step: int, dead: set[int]) -> None:
        """Unlink the tags that did not come back, and mark the units behind them unlisted, or dead where they must be.
        A fog copy whose tag, or whose unit's last visible tag, is among `dead`, the tags the observation reports dead,
        died as reported."""
        for tag, unit in departed.items():
            if tag in self._in_fog_tags:
                self._in_fog_tags.discard(tag)
                del self._by_tag[tag]
                if unit._step != step and _holds_a_tag_of(dead, unit):
                    # Died as the game reports, under either of its tags, before one is unlinked unseen.
                    self._mark_unit_dead(unit, present, reported=True)
                    continue
                if unit._step != step and unit._raw_type not in _MOVABLE_UNIT_TYPE_IDS:
                    # Its spot came into sight without it. The game reports no death it cannot see (in game).
                    self._mark_unit_dead(unit, present, reported=False)
                    continue
            if unit._step != step and unit._listed:
                report = unit._latest_report
                if report.alliance == _ENEMY_ALLIANCE and report.display_type != _IN_FOG_DISPLAY:
                    self._tracker.last_changes.enemy_units_left_sight.append(unit)
                unit._mark_unlisted()
                self._unlisted_units[unit._id] = unit

    def _create_unit(self, report: raw_pb2.Unit, step: int) -> Unit[Any]:
        """Create the unit first seen in `report`, under the id the id provider gives it."""
        alliance = report.alliance
        unit_id = self._id_provider(report)
        changes = self._tracker.last_changes
        if alliance == _OWN_ALLIANCE:
            own: OwnUnit[Any] = OwnUnit(report, self._tracker, unit_id, step)
            changes.own_units_created.append(own)
            if report.build_progress < 1.0:
                self._unfinished[unit_id] = own
            unit: Unit[Any] = own
        else:
            unit = Unit(report, self._tracker, unit_id, step)
            if alliance == _ENEMY_ALLIANCE:
                changes.enemy_units_first_seen.append(unit)
                if report.display_type != _IN_FOG_DISPLAY:
                    changes.enemy_units_entered_sight.append(unit)
        self._units_by_id[unit_id] = unit
        return unit

    def _next_id_in_alliance(self, report: raw_pb2.Unit) -> int:
        """The next id of the alliance of the unit first seen in `report`."""
        alliance = report.alliance
        count = self._units_seen_per_alliance[alliance] + 1
        if count >= _IDS_PER_ALLIANCE:
            raise UnitIdsExhaustedError(
                f"a game has seen {_IDS_PER_ALLIANCE - 1} units of alliance {alliance}, all its ids"
            )
        self._units_seen_per_alliance[alliance] = count
        return alliance * _IDS_PER_ALLIANCE + count

    def _mark_unit_dead(self, unit: Unit[Any], present: _UnitsByTag, *, reported: bool) -> None:
        """Mark `unit` dead and drop it. `reported` says whether the game reported the death or the unit was found
        dead, as when gone from a spot it could not have left."""
        # Its tags: the one it was last reported under, and the one it was last visible under.
        sighting = unit._latest_visible_report
        tags = {unit._tag} if sighting is None else {unit._tag, sighting.tag}
        unit._mark_dead()
        changes = self._tracker.last_changes
        (changes.units_died if reported else changes.units_found_dead).append(unit)
        self._unlisted_units.pop(unit._id, None)
        for tag in tags:
            if self._by_tag.get(tag) is unit:
                del self._by_tag[tag]
            self._in_fog_tags.discard(tag)
            present.pop(tag, None)


def _holds_a_tag_of(tags: set[int], unit: Unit[Any]) -> bool:
    """Whether `tags` holds the tag `unit` was last reported under, or the one it was last visible under."""
    if unit._tag in tags:
        return True
    sighting = unit._latest_visible_report
    return sighting is not None and sighting.tag in tags


def _new_tag_is_same_unit(unit: Unit[Any], display: int) -> bool:
    """Whether a report under a new tag, shown as `display` at the spot `unit` left, is `unit`: a structure gone from
    visible into the fog; a fog copy remembered afresh, as when the structure was seen and lost again between two
    observations; or a fog copy of a unit never seen visible shown visible."""
    previous_display = unit._latest_report.display_type
    if previous_display == _VISIBLE_DISPLAY:
        return display == _IN_FOG_DISPLAY
    if previous_display != _IN_FOG_DISPLAY:
        return False
    return display == _IN_FOG_DISPLAY or (display == _VISIBLE_DISPLAY and unit._latest_visible_report is None)
