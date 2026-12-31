"""A build plan: its items, its moments, how it reads and how far a game was off it."""

import dataclasses
import itertools
import json
import math
from pathlib import Path

import pytest

from planner_support import (
    TERRAN_MODEL,
    WALKING_6_SECONDS_TO_EVERY_STRUCTURE,
    make_best_plan,
    make_game_start_state,
    make_plan_program,
    start_seconds,
    whole_over_any_horizon,
)
from sc2nachos import GameTime, Resources
from sc2nachos.extensions.planner import (
    BuildPlan,
    PlanInterval,
    PlanItem,
    PlanMoment,
    ProductionKind,
    ProgramSize,
    Reward,
    Solver,
    SolveReport,
    StageReport,
)
from sc2nachos.ids import UnitTypeId, UpgradeId

# A game 30 seconds in that has collected 600 minerals and 50 vespene, with ten marines and Stimpack.
_STATE_AT_30_SECONDS = make_game_start_state(
    time=GameTime(seconds=30),
    collected_resources=Resources(600.0, 50.0),
    units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.MARINE: 10},
    upgrades=frozenset({UpgradeId.STIMPACK}),
)


def _stage_report(
    *, gap: float = 0.0, is_optimal: bool = True, seconds: float = 0.0, solver: Solver = Solver.HIGHS
) -> StageReport:
    """A report of one stage, of a program of no size."""
    return StageReport(
        gap=gap,
        is_optimal=is_optimal,
        seconds=seconds,
        solver=solver,
        program_size=ProgramSize(variable_count=0, integral_variable_count=0, constraint_count=0),
        presolved_program_size=None,
    )


def _solve_report(*stages: StageReport, stage_count: int | None = None) -> SolveReport:
    """A report of `stages`, one by default, all there are but for `stage_count`."""
    stages = stages or (_stage_report(),)
    return SolveReport(stages=stages, stage_count=len(stages) if stage_count is None else stage_count)


@pytest.fixture(scope="module")
def plan_of_scvs_from_30_seconds() -> BuildPlan:
    """The best plan for SCVs over the 14 seconds from `_STATE_AT_30_SECONDS`."""
    reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)
    return make_best_plan(_STATE_AT_30_SECONDS, reward, horizon_seconds=14)


@pytest.fixture(scope="module")
def plan_of_stimpack() -> BuildPlan:
    """The best plan for Stimpack alone, over 2 minutes, from a barracks with a tech lab and what Stimpack costs."""
    ready_for_stimpack = make_game_start_state(
        minerals=100.0,
        vespene=100.0,
        units={UnitTypeId.SCV: 12, UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
    )
    stimpack_alone = Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None)
    return make_best_plan(ready_for_stimpack, stimpack_alone, horizon_seconds=120)


class TestSolveReport:
    def test_it_speaks_of_all_its_stages(self) -> None:
        report = _solve_report(
            _stage_report(gap=0.02, seconds=1.0, solver=Solver.GUROBI),
            _stage_report(gap=0.01, seconds=2.5, solver=Solver.GUROBI),
        )

        assert (report.gap, report.seconds, report.solver) == (0.02, 3.5, Solver.GUROBI)
        assert report.is_complete
        assert report.is_optimal

    def test_it_is_optimal_only_with_every_stage_solved_and_proven_so(self) -> None:
        proven, stopped = _stage_report(), _stage_report(is_optimal=False)

        assert not _solve_report(proven, stopped).is_optimal
        assert not _solve_report(proven, stage_count=2).is_optimal
        assert not _solve_report(proven, stage_count=2).is_complete

    def test_it_is_highs_s_where_any_stage_is(self) -> None:
        by_gurobi, by_highs = _stage_report(solver=Solver.GUROBI), _stage_report(solver=Solver.HIGHS)

        assert _solve_report(by_gurobi, by_highs, by_gurobi).solver is Solver.HIGHS

    def test_it_is_read_back_as_it_was_written(self) -> None:
        report = _solve_report(_stage_report(gap=0.1), _stage_report(solver=Solver.GUROBI), stage_count=3)

        assert SolveReport.from_dict(json.loads(json.dumps(report.to_dict()))) == report

    @pytest.mark.parametrize(("solved_count", "stage_count"), [(0, 1), (2, 1)])
    def test_no_stages_or_more_than_there_are_are_refused(self, solved_count: int, stage_count: int) -> None:
        with pytest.raises(ValueError, match="solved stages"):
            SolveReport(stages=(_stage_report(),) * solved_count, stage_count=stage_count)


class TestPlanFile:
    @pytest.mark.parametrize("plan_fixture", ["plan_of_scvs_from_30_seconds", "plan_of_stimpack"])
    def test_a_plan_read_from_its_file_equals_the_plan_written(
        self, plan_fixture: str, request: pytest.FixtureRequest, tmp_path: Path
    ) -> None:
        plan: BuildPlan = request.getfixturevalue(plan_fixture)

        plan.to_file(tmp_path / "plan.json")
        read = BuildPlan.from_file(tmp_path / "plan.json")

        assert read == plan
        assert read.to_string() == plan.to_string()
        assert all(interval.end is following.start for interval, following in itertools.pairwise(read.intervals))

    def test_an_upgrade_is_read_as_an_upgrade_and_a_unit_as_a_unit_type(
        self, plan_of_stimpack: BuildPlan, tmp_path: Path
    ) -> None:
        plan_of_stimpack.to_file(tmp_path / "plan.json")
        read = BuildPlan.from_file(tmp_path / "plan.json")

        assert UpgradeId.STIMPACK in {item.product for item in read.items}
        assert read.intervals[-1].end.upgrades[UpgradeId.STIMPACK] == 1.0
        assert read.intervals[0].start.units[UnitTypeId.BARRACKS] == 1.0

    def test_the_file_holds_an_item_and_a_moment_to_a_line(
        self, plan_of_scvs_from_30_seconds: BuildPlan, tmp_path: Path
    ) -> None:
        plan = plan_of_scvs_from_30_seconds
        plan.to_file(tmp_path / "plan.json")
        lines = (tmp_path / "plan.json").read_text(encoding="utf-8").splitlines()

        assert sum(line.startswith('{"product": "SCV"') for line in lines) == len(plan.items)
        assert sum(line.startswith('{"time": ') for line in lines) == len(plan.intervals) + 1
        assert sum(line.startswith('{"miners": ') for line in lines) == len(plan.intervals)
        assert json.loads("\n".join(lines))["format"] == 2

    def test_a_plan_whose_intervals_do_not_follow_on_is_not_written(
        self, plan_of_scvs_from_30_seconds: BuildPlan, tmp_path: Path
    ) -> None:
        first, second, *_ = plan_of_scvs_from_30_seconds.intervals
        apart = dataclasses.replace(
            plan_of_scvs_from_30_seconds, intervals=(first, dataclasses.replace(second, start=first.start))
        )

        with pytest.raises(ValueError, match="does not start with the moment the one before it ends with"):
            apart.to_file(tmp_path / "plan.json")
        assert not (tmp_path / "plan.json").exists()

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("not json", "plan.json does not hold a plan this NachOS reads: Expecting value"),
            ("[1, 2]", "plan.json does not hold a plan this NachOS reads: not a plan as BuildPlan.to_dict gives one"),
            ('{"items": []}', "not a plan as BuildPlan.to_dict gives one: KeyError"),
            ('{"format": 1}', "a plan of format 1, and this NachOS reads format 2"),
            ('{"format": 2, "items": []}', "a plan that cannot be read: KeyError"),
        ],
    )
    def test_a_file_that_is_no_plan_of_this_format_is_refused(self, text: str, message: str, tmp_path: Path) -> None:
        (tmp_path / "plan.json").write_text(text, encoding="utf-8")

        with pytest.raises(ValueError, match=message):
            BuildPlan.from_file(tmp_path / "plan.json")

    def test_a_file_naming_a_unit_type_this_nachos_has_not_is_refused(
        self, plan_of_scvs_from_30_seconds: BuildPlan, tmp_path: Path
    ) -> None:
        plan_of_scvs_from_30_seconds.to_file(tmp_path / "plan.json")
        text = (tmp_path / "plan.json").read_text(encoding="utf-8")
        (tmp_path / "plan.json").write_text(text.replace('"product": "SCV"', '"product": "SVC"'), encoding="utf-8")

        with pytest.raises(ValueError, match=r"a plan that cannot be read: KeyError\('SVC'\)"):
            BuildPlan.from_file(tmp_path / "plan.json")

    def test_a_plan_s_dict_goes_through_json_and_back_within_a_file_of_the_bot_s_own(
        self, plan_of_scvs_from_30_seconds: BuildPlan, plan_of_stimpack: BuildPlan
    ) -> None:
        plans = {"scvs": plan_of_scvs_from_30_seconds, "stimpack": plan_of_stimpack}

        text = json.dumps({name: plan.to_dict() for name, plan in plans.items()})
        read = {name: BuildPlan.from_dict(plan_dict) for name, plan_dict in json.loads(text).items()}

        assert read == plans

    def test_a_file_that_is_not_there_raises_as_reading_one_does(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            BuildPlan.from_file(tmp_path / "no plan.json")


class TestPlan:
    def test_the_solve_report_holds_the_size_of_the_program(self, plan_of_scvs_from_30_seconds: BuildPlan) -> None:
        """The program of the same plan, built again, is the size the plan's report says."""
        reward = Reward.from_unit_weights({UnitTypeId.SCV: 1.0}, half_life=None)
        program = make_plan_program(
            reward, _STATE_AT_30_SECONDS, horizon=GameTime(seconds=14), economy=WALKING_6_SECONDS_TO_EVERY_STRUCTURE
        ).linear_program
        size = plan_of_scvs_from_30_seconds.solve_report.stages[0].program_size

        assert size == program.size
        assert size.variable_count == program.variable_count > 0
        assert size.integral_variable_count == program.integral_count
        assert 0 < size.integral_variable_count < size.variable_count
        assert size.constraint_count == program.row_count > 0

    def test_a_plan_highs_found_has_no_presolved_size(self, plan_of_scvs_from_30_seconds: BuildPlan) -> None:
        assert plan_of_scvs_from_30_seconds.solve_report.stages[0].presolved_program_size is None

    def test_a_program_s_size_reads_as_its_three_counts(self) -> None:
        size = ProgramSize(variable_count=1487, integral_variable_count=457, constraint_count=2795)

        assert size.to_string() == "1487 variables, 457 of them whole, 2795 constraints"

    def test_a_plan_of_no_intervals_is_refused(self) -> None:
        with pytest.raises(ValueError, match="no intervals"):
            BuildPlan(
                time=GameTime.ZERO,
                items=(),
                cancellations=(),
                intervals=(),
                reward=0.0,
                solve_report=_solve_report(),
            )

    def test_the_interval_at_a_time_is_the_one_from_its_start_to_before_its_end(
        self, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        plan = plan_of_scvs_from_30_seconds
        assert plan.interval_at(GameTime(seconds=30)) is plan.intervals[0]
        assert plan.interval_at(GameTime(seconds=31.9)) is plan.intervals[0]
        assert plan.interval_at(GameTime(seconds=32)) is plan.intervals[1]
        assert plan.interval_at(GameTime(seconds=43.9)) is plan.intervals[-1]

    @pytest.mark.parametrize("seconds", [29.9, 44.0, 50.0], ids=["before it was made", "the horizon", "after it"])
    def test_no_interval_is_at_a_time_outside_the_plan(
        self, seconds: float, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        assert plan_of_scvs_from_30_seconds.interval_at(GameTime(seconds=seconds)) is None

    @pytest.mark.parametrize(
        ("is_fluid", "text"),
        [(False, "3:12 SUPPLY_DEPOT"), (True, "3:12 SUPPLY_DEPOT (fluid)")],
        ids=["whole", "fluid"],
    )
    def test_an_item_reads_as_its_start_and_what_it_makes(self, is_fluid: bool, text: str) -> None:
        item = PlanItem(
            product=UnitTypeId.SUPPLY_DEPOT,
            kind=ProductionKind.BUILD,
            start=GameTime(seconds=192.9),
            duration=GameTime(steps=480),
            is_fluid=is_fluid,
        )

        assert item.to_string() == text

    @pytest.mark.parametrize(
        ("solve_report", "solve"),
        [
            (_solve_report(_stage_report(seconds=1.618)), "proven the best in 1.62 s"),
            (
                _solve_report(_stage_report(gap=0.0123, is_optimal=False, seconds=3.0)),
                "within 1.2% of the best after 3.00 s",
            ),
            (
                _solve_report(_stage_report(seconds=1.0), _stage_report(gap=0.01, seconds=2.0), stage_count=4),
                "within 1.0% of the best after 3.00 s, 2 of 4 stages solved",
            ),
        ],
        ids=["proven", "stopped at a limit", "stages missing"],
    )
    def test_a_plan_reads_as_a_line_for_the_solve_one_for_each_item_and_one_for_the_horizon(
        self, solve_report: SolveReport, solve: str
    ) -> None:
        """A unit type the plan expects none of at its horizon is left out of the last line."""

        def make_plan_moment(seconds: float, units: dict[UnitTypeId, float]) -> PlanMoment:
            none = Resources.ZERO
            return PlanMoment(
                time=GameTime(seconds=seconds), resources=none, collected_resources=none, units=units, upgrades={}
            )

        start = make_plan_moment(30, {UnitTypeId.SCV: 12})
        end = make_plan_moment(330, {UnitTypeId.SCV: 31.42, UnitTypeId.MARINE: 22.5, UnitTypeId.REAPER: 0.0})
        plan = BuildPlan(
            time=start.time,
            items=(
                PlanItem(
                    product=UnitTypeId.SCV,
                    kind=ProductionKind.TRAIN,
                    start=start.time,
                    duration=GameTime(steps=272),
                    is_fluid=False,
                ),
                PlanItem(
                    product=UpgradeId.STIMPACK,
                    kind=ProductionKind.RESEARCH,
                    start=GameTime(seconds=278),
                    duration=GameTime(steps=2240),
                    is_fluid=True,
                ),
            ),
            cancellations=(),
            intervals=(PlanInterval(start=start, end=end, miners=12.0, collectors=0.0),),
            reward=2981.94,
            solve_report=solve_report,
        )

        assert plan.to_string().splitlines() == [
            f"plan from 0:30 to 5:30, reward 2981.9, {solve}",
            "0:30 SCV",
            "4:38 STIMPACK (fluid)",
            "at 5:30: 31.4 SCV, 22.5 MARINE",
        ]

    def test_the_units_at_its_horizon_are_those_it_expects_at_least_the_count_asked_for_of(self) -> None:
        none = Resources.ZERO
        start = PlanMoment(
            time=GameTime.ZERO, resources=none, collected_resources=none, units={UnitTypeId.SCV: 12}, upgrades={}
        )
        end = PlanMoment(
            time=GameTime(minutes=5),
            resources=none,
            collected_resources=none,
            units={UnitTypeId.SCV: 31.4, UnitTypeId.MARINE: 0.3, UnitTypeId.REAPER: 0.0},
            upgrades={},
        )
        plan = BuildPlan(
            time=GameTime.ZERO,
            items=(),
            cancellations=(),
            intervals=(PlanInterval(start=start, end=end, miners=12.0, collectors=0.0),),
            reward=0.0,
            solve_report=_solve_report(),
        )

        assert plan.units_at_horizon() == {UnitTypeId.SCV: 31.4, UnitTypeId.MARINE: 0.3}
        assert plan.units_at_horizon(min_count=1.0) == {UnitTypeId.SCV: 31.4}
        assert plan.units_at_horizon(min_count=0.0) == end.units

    def test_its_first_moment_is_the_state_and_each_intervals_end_is_the_next_ones_start(
        self, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        """Ten marines the plan cannot make more of count in every moment, as the state's own."""
        state, plan = _STATE_AT_30_SECONDS, plan_of_scvs_from_30_seconds

        first = plan.intervals[0].start
        assert first.time == state.time
        assert first.resources == state.resources
        assert first.upgrades == {UpgradeId.STIMPACK: 1.0}
        assert {unit_type: first.units[unit_type] for unit_type in state.units} == state.units
        assert all(earlier.end is later.start for earlier, later in itertools.pairwise(plan.intervals))
        assert plan.intervals[-1].end.time == GameTime(seconds=44)
        assert plan.intervals[-1].end.units[UnitTypeId.MARINE] == 10.0

    def test_a_moment_holds_what_is_collected_by_it_from_what_the_state_had(
        self, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        """What a plan collects is what it has more in stock and what it spent: here on SCVs, 50 minerals each."""
        state, plan = _STATE_AT_30_SECONDS, plan_of_scvs_from_30_seconds

        first, last = plan.intervals[0].start, plan.intervals[-1].end
        spent = 50.0 * len(plan.items)
        assert {planned.product for planned in plan.items} == {UnitTypeId.SCV}
        assert first.collected_resources == state.collected_resources
        assert last.collected_resources.minerals - 600.0 == pytest.approx(last.resources.minerals - 50.0 + spent)
        assert last.collected_resources.minerals > 600.0
        assert last.collected_resources.vespene == 50.0

    def test_the_moment_at_an_edge_of_the_grid_is_that_intervals(self, plan_of_scvs_from_30_seconds: BuildPlan) -> None:
        plan = plan_of_scvs_from_30_seconds

        assert plan.moment_at(GameTime(seconds=30)) is plan.intervals[0].start
        assert plan.moment_at(GameTime(seconds=32)) is plan.intervals[1].start
        assert plan.moment_at(GameTime(seconds=44)) is plan.intervals[-1].end

    def test_the_moment_within_an_interval_is_what_the_model_has_there(
        self, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        """A quarter into the interval the first SCV starts in: the SCV paid at the interval's start, a quarter of
        the interval's income collected since, and the units and upgrades of its start, the SCV not yet one."""
        plan = plan_of_scvs_from_30_seconds

        interval = plan.interval_at(plan.items[0].start)
        assert interval is not None
        start, end = interval.start, interval.end
        started_in_it = sum(planned.start == start.time for planned in plan.items)
        a_quarter_in = start.time + GameTime(seconds=(end.time - start.time).seconds / 4)
        moment = plan.moment_at(a_quarter_in)
        assert moment is not None
        income = end.collected_resources.minerals - start.collected_resources.minerals
        assert (started_in_it, income > 0) == (1, True)
        assert moment.time == a_quarter_in
        assert moment.collected_resources.minerals == pytest.approx(start.collected_resources.minerals + 0.25 * income)
        assert moment.resources.minerals == pytest.approx(start.resources.minerals - 50.0 + 0.25 * income)
        assert moment.units == start.units
        assert moment.upgrades == start.upgrades

    def test_the_stock_of_a_moment_is_less_than_nothing_by_what_is_spent_of_income_to_come(self) -> None:
        """A marine 10 minerals short starts in the first interval of 2 seconds, paid from the 25.7 that come in over
        it. Paid at the interval's start, the stock is 3.6 short a quarter in, the 40 less the marine's 50 and a
        quarter of the income, and 9.3 three quarters in, the 15.7 it ends with less a quarter of the income. What is
        collected less what is spent is the change in stock at both."""
        state = make_game_start_state(
            minerals=40.0,
            supply_cap=100.0,
            units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1, UnitTypeId.BARRACKS: 1},
        )
        plan = make_best_plan(
            state, Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}, half_life=None), horizon_seconds=40
        )

        first = plan.intervals[0]
        early, late = plan.moment_at(GameTime(seconds=0.5)), plan.moment_at(GameTime(seconds=1.5))
        assert early is not None
        assert late is not None
        assert start_seconds(plan, UnitTypeId.MARINE)[0] == 0.0
        assert early.resources.minerals == pytest.approx(-3.6, abs=0.05)
        assert late.resources.minerals == pytest.approx(9.3, abs=0.05)
        for moment in (early, late):
            collected_since = moment.collected_resources.minerals - first.start.collected_resources.minerals
            assert moment.resources.minerals == pytest.approx(40.0 + collected_since - 50.0)
            assert moment.resources.vespene == 0.0

    @pytest.mark.parametrize("seconds", [29.9, 44.1], ids=["before it was made", "after the horizon"])
    def test_no_moment_is_at_a_time_outside_the_plan(
        self, seconds: float, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        state, plan = _STATE_AT_30_SECONDS, plan_of_scvs_from_30_seconds

        assert plan.moment_at(GameTime(seconds=seconds)) is None
        assert plan.measure_deviation(dataclasses.replace(state, time=GameTime(seconds=seconds))) is None

    def test_a_state_deviates_by_what_it_has_more_than_the_plan_expected_at_its_time(
        self, plan_of_scvs_from_30_seconds: BuildPlan
    ) -> None:
        """A game that collected 30 minerals less than planned by 32 seconds, holds 20 more, has an SCV fewer, and a
        medivac the plan knows nothing of; every other type the plan counts differs by nothing, and so does its
        Stimpack."""
        state, plan = _STATE_AT_30_SECONDS, plan_of_scvs_from_30_seconds
        expected = plan.intervals[0].end
        later = dataclasses.replace(
            state,
            time=GameTime(seconds=32),
            collected_resources=expected.collected_resources - Resources(30.0, 0.0),
            resources=expected.resources + Resources(20.0, 0.0),
            units={
                **state.units,
                UnitTypeId.SCV: int(expected.units[UnitTypeId.SCV]) - 1,
                UnitTypeId.MEDIVAC: 1,
            },
        )

        deviation = plan.measure_deviation(later)
        assert deviation is not None
        assert deviation.time == GameTime(seconds=32)
        assert (deviation.collected_resources.minerals, deviation.collected_resources.vespene) == pytest.approx(
            (-30.0, 0.0)
        )
        assert (deviation.resources.minerals, deviation.resources.vespene) == pytest.approx((20.0, 0.0))
        differing = {unit_type: by for unit_type, by in deviation.units.items() if abs(by) > 1e-9}
        assert differing == pytest.approx({UnitTypeId.SCV: -1.0, UnitTypeId.MEDIVAC: 1.0})
        assert deviation.units[UnitTypeId.COMMAND_CENTER] == pytest.approx(0.0)
        assert deviation.upgrades == {UpgradeId.STIMPACK: 0.0}

    def test_the_state_a_plan_was_made_from_deviates_by_nothing(self, plan_of_scvs_from_30_seconds: BuildPlan) -> None:
        state, plan = _STATE_AT_30_SECONDS, plan_of_scvs_from_30_seconds

        deviation = plan.measure_deviation(state)
        assert deviation is not None
        assert (deviation.collected_resources, deviation.resources) == (Resources.ZERO, Resources.ZERO)
        assert set(deviation.units.values()) == {0.0}

    def test_a_deviation_holds_how_much_less_of_each_upgrade_is_done_than_the_plan_expected(self) -> None:
        """Stimpack planned from the plan's start and expected done by its horizon: a state then without it is one
        stimpack short, one with it deviates by nothing, and the state's infantry weapons by nothing either way."""
        stimpack_seconds = TERRAN_MODEL.upgrade_items[UpgradeId.STIMPACK].build_seconds
        horizon_seconds = 2 * math.ceil(stimpack_seconds / 2) + 4
        state = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.TERRAN_INFANTRY_WEAPONS_1}),
        )
        plan = make_best_plan(
            state,
            Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None),
            horizon_seconds=horizon_seconds,
            fluid_after=whole_over_any_horizon,
        )
        at_the_horizon = dataclasses.replace(state, time=GameTime(seconds=horizon_seconds))
        with_stimpack = dataclasses.replace(at_the_horizon, upgrades=state.upgrades | {UpgradeId.STIMPACK})

        without, with_it = plan.measure_deviation(at_the_horizon), plan.measure_deviation(with_stimpack)

        assert without is not None
        assert with_it is not None
        assert without.upgrades == {UpgradeId.STIMPACK: -1.0, UpgradeId.TERRAN_INFANTRY_WEAPONS_1: 0.0}
        assert with_it.upgrades == {UpgradeId.STIMPACK: 0.0, UpgradeId.TERRAN_INFANTRY_WEAPONS_1: 0.0}

    def test_a_moment_holds_the_upgrades_done_by_it(self) -> None:
        """Stimpack researched from the plan's start reads as done from the first edge at or after its research time,
        the infantry armor 9 seconds from done from the edge at 10, and the state's infantry weapons all along."""
        stimpack_seconds = TERRAN_MODEL.upgrade_items[UpgradeId.STIMPACK].build_seconds
        state = make_game_start_state(
            minerals=100.0,
            vespene=100.0,
            units={UnitTypeId.BARRACKS: 1, UnitTypeId.TECH_LAB_BARRACKS: 1},
            mineral_fields=0,
            upgrades=frozenset({UpgradeId.TERRAN_INFANTRY_WEAPONS_1}),
            upgrade_completions={UpgradeId.TERRAN_INFANTRY_ARMOR_1: GameTime(seconds=9)},
        )
        plan = make_best_plan(
            state,
            Reward(upgrade_weights={UpgradeId.STIMPACK: 1.0}, half_life=None),
            horizon_seconds=2 * math.ceil(stimpack_seconds / 2) + 4,
            fluid_after=whole_over_any_horizon,
        )

        assert start_seconds(plan, UpgradeId.STIMPACK) == [0.0]
        moments = [plan.intervals[0].start, *(interval.end for interval in plan.intervals)]
        assert all(moment.upgrades[UpgradeId.TERRAN_INFANTRY_WEAPONS_1] == 1.0 for moment in moments)
        seconds_done_from = {
            upgrade: next((moment.time - plan.time).seconds for moment in moments if moment.upgrades[upgrade] == 1.0)
            for upgrade in (UpgradeId.TERRAN_INFANTRY_ARMOR_1, UpgradeId.STIMPACK)
        }
        assert seconds_done_from == {
            UpgradeId.TERRAN_INFANTRY_ARMOR_1: 10.0,
            UpgradeId.STIMPACK: 2.0 * math.ceil(stimpack_seconds / 2),
        }
