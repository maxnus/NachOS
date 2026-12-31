"""How long the structures of a plan stand idle, measured on plans made by hand."""

import pytest

from planner_support import GAME_DATA, make_main_base_game
from sc2nachos import Api, GameTime
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import (
    BuildPlan,
    PlanInterval,
    PlanItem,
    PlanMoment,
    Planner,
    ProducerIdleTime,
    ProductionKind,
    ProgramSize,
    Solver,
    SolveReport,
    StageReport,
    StatePlanner,
)
from sc2nachos.gamedata import Resources
from sc2nachos.ids import UnitTypeId, UpgradeId

_TOWNHALLS = frozenset({UnitTypeId.COMMAND_CENTER, UnitTypeId.ORBITAL_COMMAND, UnitTypeId.PLANETARY_FORTRESS})
_BARRACKS = frozenset({UnitTypeId.BARRACKS})


def _plan_item(
    product: UnitTypeId | UpgradeId, kind: ProductionKind, *, start: float, seconds: float, is_fluid: bool = False
) -> PlanItem:
    """An item that starts `start` seconds into the game and takes `seconds`."""
    return PlanItem(
        product=product,
        kind=kind,
        start=GameTime(seconds=start),
        duration=GameTime(seconds=seconds),
        is_fluid=is_fluid,
    )


def _plan_of_a_minute(*items: PlanItem, standing: dict[UnitTypeId, float]) -> BuildPlan:
    """A plan from a game's start to 1:00 that starts `items`, with `standing` done as it starts."""

    def make_plan_moment(seconds: float) -> PlanMoment:
        none = Resources.ZERO
        return PlanMoment(
            time=GameTime(seconds=seconds), resources=none, collected_resources=none, units=standing, upgrades={}
        )

    return BuildPlan(
        time=GameTime.ZERO,
        items=items,
        cancellations=(),
        intervals=(PlanInterval(start=make_plan_moment(0), end=make_plan_moment(60), miners=0.0, collectors=0.0),),
        reward=0.0,
        solve_report=SolveReport(
            stages=(
                StageReport(
                    gap=0.0,
                    is_optimal=True,
                    seconds=0.0,
                    solver=Solver.HIGHS,
                    program_size=ProgramSize(variable_count=0, integral_variable_count=0, constraint_count=0),
                    presolved_program_size=None,
                ),
            ),
            stage_count=1,
        ),
    )


def _idle_and_standing_seconds(
    plan: BuildPlan, *, until: GameTime | None = None
) -> dict[frozenset[UnitTypeId], tuple[float, float]]:
    """The idle seconds and the standing seconds measured for each set of structure types in `plan`, each rounded to
    a thousandth, a `GameTime` being a count of steps."""
    idle_times = StatePlanner(GAME_DATA).measure_idle_time(plan, until=until)
    return {
        idle_time.producer_types: (round(idle_time.idle.seconds, 3), round(idle_time.standing.seconds, 3))
        for idle_time in idle_times
    }


class TestIdleTime:
    def test_a_barracks_is_idle_while_it_trains_nothing(self) -> None:
        marine = _plan_item(UnitTypeId.MARINE, ProductionKind.TRAIN, start=10, seconds=18)
        plan = _plan_of_a_minute(marine, standing={UnitTypeId.BARRACKS: 1})

        assert _idle_and_standing_seconds(plan) == {_BARRACKS: (42, 60)}

    def test_a_barracks_the_plan_builds_stands_from_when_it_is_done(self) -> None:
        barracks = _plan_item(UnitTypeId.BARRACKS, ProductionKind.BUILD, start=0, seconds=46)
        marine = _plan_item(UnitTypeId.MARINE, ProductionKind.TRAIN, start=50, seconds=18)
        plan = _plan_of_a_minute(barracks, marine, standing={})

        assert _idle_and_standing_seconds(plan) == {_BARRACKS: (4, 14)}

    def test_a_reactor_is_a_second_place_that_stands_and_is_idle(self) -> None:
        marine = _plan_item(UnitTypeId.MARINE, ProductionKind.TRAIN, start=0, seconds=60)
        plan = _plan_of_a_minute(marine, standing={UnitTypeId.BARRACKS: 1, UnitTypeId.REACTOR_BARRACKS: 1})

        measured = StatePlanner(GAME_DATA).measure_idle_time(plan)

        assert _idle_and_standing_seconds(plan) == {_BARRACKS: (60, 120)}
        assert measured[0].idle_fraction == pytest.approx(0.5)

    def test_a_barracks_is_busy_while_it_builds_its_reactor_which_then_adds_a_place(self) -> None:
        reactor = _plan_item(UnitTypeId.REACTOR_BARRACKS, ProductionKind.ADD_ON, start=0, seconds=36)
        plan = _plan_of_a_minute(reactor, standing={UnitTypeId.BARRACKS: 1})

        assert _idle_and_standing_seconds(plan) == {_BARRACKS: (48, 84)}

    def test_research_keeps_the_tech_lab_busy_and_not_its_barracks(self) -> None:
        stimpack = _plan_item(UpgradeId.STIMPACK, ProductionKind.RESEARCH, start=20, seconds=100)
        plan = _plan_of_a_minute(stimpack, standing={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1})

        assert _idle_and_standing_seconds(plan) == {
            _BARRACKS: (60, 60),
            frozenset({UnitTypeId.TECH_LAB_BARRACKS}): (20, 60),
        }

    def test_the_townhalls_are_measured_together_and_one_that_morphs_neither_stands_nor_is_idle(self) -> None:
        """An SCV from the command center, its morph into an orbital command from 0:12 to 0:37, and an SCV from that:
        it stands for the first 12 seconds and the last 23, and is idle for the last 11."""
        plan = _plan_of_a_minute(
            _plan_item(UnitTypeId.SCV, ProductionKind.TRAIN, start=0, seconds=12),
            _plan_item(UnitTypeId.ORBITAL_COMMAND, ProductionKind.MORPH, start=12, seconds=25),
            _plan_item(UnitTypeId.SCV, ProductionKind.TRAIN, start=37, seconds=12),
            standing={UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.SCV: 12},
        )

        assert _idle_and_standing_seconds(plan) == {_TOWNHALLS: (11, 35)}

    def test_it_measures_up_to_a_time_handed_to_it_and_no_further_than_the_horizon(self) -> None:
        marine = _plan_item(UnitTypeId.MARINE, ProductionKind.TRAIN, start=10, seconds=18)
        plan = _plan_of_a_minute(marine, standing={UnitTypeId.BARRACKS: 1})

        assert _idle_and_standing_seconds(plan, until=GameTime(seconds=20)) == {_BARRACKS: (10, 20)}
        assert _idle_and_standing_seconds(plan, until=GameTime(minutes=5)) == {_BARRACKS: (42, 60)}
        assert _idle_and_standing_seconds(plan, until=GameTime.ZERO) == {}

    def test_more_made_at_once_than_there_are_places_counts_as_none_idle(self) -> None:
        """Far ahead a plan lists the items it starts in fractions where they add up, several at one start."""
        marines = [
            _plan_item(UnitTypeId.MARINE, ProductionKind.TRAIN, start=0, seconds=18, is_fluid=True) for _ in range(3)
        ]
        plan = _plan_of_a_minute(*marines, standing={UnitTypeId.BARRACKS: 1})

        assert _idle_and_standing_seconds(plan) == {_BARRACKS: (42, 60)}

    def test_types_of_which_none_stands_are_left_out(self) -> None:
        plan = _plan_of_a_minute(standing={UnitTypeId.SUPPLY_DEPOT: 1, UnitTypeId.SCV: 12})

        assert StatePlanner(GAME_DATA).measure_idle_time(plan) == ()

    def test_structures_that_never_stand_are_idle_for_no_fraction_of_it(self) -> None:
        never_standing = ProducerIdleTime(producer_types=_BARRACKS, idle=GameTime.ZERO, standing=GameTime.ZERO)

        assert never_standing.idle_fraction == 0.0

    def test_a_plan_that_makes_what_terran_does_not_is_refused(self) -> None:
        zergling = _plan_item(UnitTypeId.ZERGLING, ProductionKind.TRAIN, start=0, seconds=17)
        plan = _plan_of_a_minute(zergling, standing={UnitTypeId.BARRACKS: 1})

        with pytest.raises(ValueError, match="ZERGLING"):
            StatePlanner(GAME_DATA).measure_idle_time(plan)

    def test_an_apis_planner_measures_as_a_state_planner_does(self) -> None:
        marine = _plan_item(UnitTypeId.MARINE, ProductionKind.TRAIN, start=10, seconds=18)
        plan = _plan_of_a_minute(marine, standing={UnitTypeId.BARRACKS: 1, UnitTypeId.COMMAND_CENTER: 1})
        api = Api(extensions=Planner)
        measured: list[tuple[ProducerIdleTime, ...]] = []

        @api.on(TurnEvent)
        def measure_the_plan(_: TurnEvent) -> None:
            measured.append(api.extensions.measure_idle_time(plan, until=GameTime(seconds=30)))

        api.play(make_main_base_game().joined())

        assert measured[0] == StatePlanner(GAME_DATA).measure_idle_time(plan, until=GameTime(seconds=30))
        assert [idle_time.producer_types for idle_time in measured[0]] == [_TOWNHALLS, _BARRACKS]
