"""Each unit compared with the unit tracker's previous update."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, final

from s2clientprotocol import raw_pb2

from sc2nachos.ids import BuffId
from sc2nachos.units._snapshot import _Snapshot
from sc2nachos.units._values import CloakState

if TYPE_CHECKING:
    from collections.abc import Collection

    from sc2nachos.units._tracking._tracker import _Tracker
    from sc2nachos.units._tracking._tracker_changes import _ComparedChanges
    from sc2nachos.units._unit import Unit

_VISIBLE = raw_pb2.DisplayType.Visible
_IN_FOG = raw_pb2.DisplayType.Snapshot
_OWN = raw_pb2.Alliance.Self
_ENEMY = raw_pb2.Alliance.Enemy


@final
class _UnitComparer:
    """Records, on request, what each of this player's and the enemy's units lost since the tracker's previous
    update, how its cloak changed, and the buffs it gained and lost, into the tracker's last changes."""

    __slots__ = ("_compared", "_tracker", "_worn")

    def __init__(self, tracker: _Tracker) -> None:
        self._tracker = tracker
        # The report of each of this player's and the enemy's units in sight, by id, as of the update `compare` last
        # ran on.
        self._compared: _Snapshot[dict[int, raw_pb2.Unit]] = _Snapshot({})
        # The buffs of each of those visible units that has any, by id, as of the update `compare` last compared
        # buffs on. Kept separately, and only for units with buffs, since reading a unit's buffs costs some five times
        # what reading another field does.
        self._worn: _Snapshot[dict[int, tuple[int, ...]]] = _Snapshot({})

    def compare(
        self, *, damage: bool, energy: bool, cloak: bool, buffs: bool, only_buffs: Collection[BuffId] | None = None
    ) -> None:
        """Record into the tracker's last changes, as the flags ask, the health and shields and the energy each unit
        lost since the previous update, how its cloak changed, and the buffs it gained and lost (those in
        `only_buffs`, or every buff), provided this ran on that update too. Keep each unit's report for the next
        update.

        Cloak is compared for a unit in sight in both updates, an enemy unit nothing detects being listed cloaked and
        invisible. Buffs are compared for a unit visible in both, since an invisible enemy unit shows none (in game).
        Loss is compared for a unit visible in both and of the same type.

        Raises `UncuratedIdError` for a buff the curated ids leave out, but those in `BuffId._SKIPPED_IDS`, which it
        passes over. Such a buff belongs among them.
        """
        changes = self._tracker.last_changes
        update = changes.update
        before = self._compared.at(update - 1, default=None)
        worn_before = self._worn.at(update - 1, default=None) if buffs else None
        compared: dict[int, raw_pb2.Unit] = {}
        worn: dict[int, tuple[int, ...]] = {}
        changes_by_alliance: dict[int, _ComparedChanges[Any]] = {_OWN: changes.own, _ENEMY: changes.enemy}
        for unit in self._tracker.unit_tracker.present:
            # This player's units and the enemy's alone are compared.
            if (side := changes_by_alliance.get(unit._raw_alliance)) is None:
                continue
            report = unit._latest_report
            if report.display_type == _IN_FOG:
                continue
            compared[unit._id] = report
            visible = report.display_type == _VISIBLE
            if buffs and visible and (listed := report.buff_ids):
                worn[unit._id] = tuple(listed)
            if before is None or (then := before.get(unit._id)) is None:
                continue
            if cloak and report.cloak != then.cloak:
                side.cloak_changed.append((unit, CloakState(then.cloak)))
            if not visible or then.display_type != _VISIBLE:
                continue
            if worn_before is not None and (now := worn.get(unit._id, ())) != (was := worn_before.get(unit._id, ())):
                self._record_buffs(side, unit, was, now, only_buffs)
            if (damage or energy) and report.unit_type == then.unit_type:
                self._record_damage_and_energy_lost(side, unit, report, then, damage=damage, energy=energy)
        self._compared = _Snapshot(compared, update)
        if buffs:
            self._worn = _Snapshot(worn, update)

    def stop(self) -> None:
        """Drop the reports and buffs kept."""
        self._compared = _Snapshot({})
        self._worn = _Snapshot({})

    def _record_damage_and_energy_lost(
        self,
        side: _ComparedChanges[Any],
        unit: Unit[Any],
        report: raw_pb2.Unit,
        then: raw_pb2.Unit,
        *,
        damage: bool,
        energy: bool,
    ) -> None:
        """Record into `side`, as the flags ask, the health and shields and the energy `unit` lost between `then`, its
        report at the previous update, and `report`, its latest."""
        if damage and (lost := unit.damage_taken):
            side.damaged.append((unit, lost))
        if energy and (drained := then.energy - report.energy) > 0.0:
            side.energy_lost.append((unit, drained))

    def _record_buffs(
        self,
        side: _ComparedChanges[Any],
        unit: Unit[Any],
        was: tuple[int, ...],
        now: tuple[int, ...],
        only: Collection[BuffId] | None,
    ) -> None:
        """Record into `side` the buffs `unit` gained and lost between `was` and `now`, in order of id, limited to
        `only` if given."""
        if not was or not now:
            # The unit had no buffs before or has none now, as a worker picking up or delivering minerals does every
            # trip. That is most changes (corpus).
            gained, lost = sorted(now), sorted(was)
        else:
            gained, lost = sorted(set(now).difference(was)), sorted(set(was).difference(now))
        if only is not None:
            # As the member each reads as, which a worker's carried gas is under three ids; one no member is is none.
            gained = [buff for buff in gained if BuffId.get(buff) in only]
            lost = [buff for buff in lost if BuffId.get(buff) in only]
        side.gained_buff.extend((unit, buff) for buff in BuffId._read_each(gained))
        side.lost_buff.extend((unit, buff) for buff in BuffId._read_each(lost))
