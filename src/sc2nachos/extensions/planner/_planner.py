"""The build planner: what to make and when, for a reward the bot hands it."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import TYPE_CHECKING, final

from sc2nachos.extensions.planner._economy_model import EconomyModel
from sc2nachos.extensions.planner._milp import Solver
from sc2nachos.extensions.planner._planner_state_reader import PlannerStateReader
from sc2nachos.extensions.planner._state_planner import (
    NO_EARLIEST_STARTS,
    NO_EXPECTED_LOSSES,
    NO_LATEST_STARTS,
    NO_START_LIMITS,
    StatePlanner,
)
from sc2nachos.extensions.planner._terran_model import TerranModel
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId
from sc2nachos.match import Race

if TYPE_CHECKING:
    from sc2nachos import Api, Expansion
    from sc2nachos.extensions.planner._build_plan import BuildPlan
    from sc2nachos.extensions.planner._idle_time import ProducerIdleTime
    from sc2nachos.extensions.planner._planner_state import PlannerState
    from sc2nachos.extensions.planner._reward import Reward
    from sc2nachos.extensions.planner._time_grid import TimeGrid
    from sc2nachos.ids import UpgradeId


@final
class Planner:
    """The build planner, for Terran: it works out what to make and when.

    A bot hands `plan_now` a `Reward`, which says what units and upgrades are worth to it. The planner finds the plan
    worth the most and returns it as a `BuildPlan`: the things to make, in order, each with the time it is expected to
    start. A bot carries the plan out in that order, starting each thing as soon as it can pay for it, and asks for a
    new plan as the game goes on. The planner gives no commands and holds no unit: where a structure goes and which
    worker builds it stay the bot's. It plans with a `StatePlanner`, which a tool or a test with no game uses as it
    is.

    Build it once the game has started, in the bot's own object an api is given as `extensions`:

    ```python
    from sc2nachos import Api
    from sc2nachos.extensions.planner import Planner


    class Extensions:
        def __init__(self, api: Api) -> None:
            self.planner = Planner(api)


    api = Api(extensions=Extensions)
    ```

    Its arguments say which solver finds a plan and how it runs. Each is also an attribute of the planner, which a bot
    may set later, for the plans it asks for from then on: `planner.gurobi_threads = 4`.

    `solver` is the `Solver` that finds a plan, HiGHS by default. With `solver_display` the solver prints its log of
    each solve, which it does not by default. `gurobi_threads` is how many threads Gurobi solves on, one by default;
    HiGHS takes no such number. `gurobi_presolve_with_highs` has Gurobi solve what HiGHS's presolve leaves of a plan's
    program, which is what fits most plans into the size-limited license gurobipy comes with, and is the default;
    without it Gurobi is handed the whole program, for a license that takes it.

    What the planner assumes of the game:

    - What each thing costs, how long it takes, the supply it takes and gives, what makes it and what it needs first
      come from the game's data.
    - A plan considers only what the reward values, what that needs, and the economy: SCVs, supply depots, command
      centers, orbital commands and refineries.
    - A unit counts as one type whatever form it is in, in the reward, the expected losses and the state alike: a flying
      barracks as a barracks, a sieged tank as a siege tank, a rich refinery as a refinery. A hellbat counts as a
      hellion, which needs no armory, so a plan makes hellions, and an armory only if the reward values one.
    - Workers are pooled: the planner does not know which base a worker, a mineral field or a refinery is at, and takes
      every worker to be able to work anywhere. How many mine and how many collect vespene is the plan's choice in each
      interval, which the interval holds as its `miners` and `collectors`.
    - What workers bring in, and how long a worker walks to build, is the `EconomyModel` handed to `plan_now`. A worker
      that builds is away from its work from the walk to the structure, through the build, to the walk back, the last of
      which it spends as any worker starting work does, at minerals or vespene alike.
    - A command center that morphs trains no SCV meanwhile. A reactor lets its host make two units at a time. A tech lab
      makes the units that need one, and researches by itself.
    - A structure going up is done once the build time it has left has passed, and one that no SCV is building only
      after an SCV has walked there first. A structure the plan cancels, of the `cancellable_types` handed to
      `plan_now`, gives back three quarters of its cost, rounded up, at the plan's start, and its SCV walks back from
      then.
    - A new command center brings the mineral fields and the geysers of the next of the `expansions` handed to
      `plan_now`, its fields from the `EconomyModel`'s `new_base_walk_time` after it is done. With none, a plan starts
      no command center.

    Raises `ValueError` for a player of a race other than Terran, or a `gurobi_threads` below 1; `NotPlayingError` if
    built before the game starts; and, for `Solver.GUROBI`, `ImportError` without gurobipy and highspy installed and
    `RuntimeError` where Gurobi cannot start, as without a license.
    """

    __slots__ = ("_api", "_plan", "_state_planner", "_state_reader")

    def __init__(
        self,
        api: Api[object],
        *,
        solver: Solver = Solver.HIGHS,
        solver_display: bool = False,
        gurobi_threads: int = 1,
        gurobi_presolve_with_highs: bool = True,
    ) -> None:
        if api.player.race is not Race.TERRAN:
            raise ValueError(f"the planner plans for Terran alone, and this player is {api.player.race.name}")
        self._api = api
        self._state_planner = StatePlanner(
            api.data,
            solver=solver,
            solver_display=solver_display,
            gurobi_threads=gurobi_threads,
            gurobi_presolve_with_highs=gurobi_presolve_with_highs,
        )
        # The same model as the state planner's, built again: an extension reads no private attribute off another
        # object, and the model is no public name for the state planner to hand out.
        self._state_reader = PlannerStateReader(api, TerranModel(api.data))
        self._plan: BuildPlan | None = None

    @property
    def solver(self) -> Solver:
        """The solver that finds the plans asked for from now on. Set to `Solver.GUROBI` it raises `ImportError`
        without gurobipy and highspy installed and `RuntimeError` where Gurobi cannot start, as without a license."""
        return self._state_planner.solver

    @solver.setter
    def solver(self, solver: Solver) -> None:
        self._state_planner.solver = solver

    @property
    def solver_display(self) -> bool:
        """Whether the solver prints its log of each solve from now on."""
        return self._state_planner.solver_display

    @solver_display.setter
    def solver_display(self, solver_display: bool) -> None:
        self._state_planner.solver_display = solver_display

    @property
    def gurobi_threads(self) -> int:
        """How many threads Gurobi solves on from now on. Set below 1 it raises `ValueError`."""
        return self._state_planner.gurobi_threads

    @gurobi_threads.setter
    def gurobi_threads(self, gurobi_threads: int) -> None:
        self._state_planner.gurobi_threads = gurobi_threads

    @property
    def gurobi_presolve_with_highs(self) -> bool:
        """Whether Gurobi solves what HiGHS's presolve leaves of a plan's program from now on, or the whole program."""
        return self._state_planner.gurobi_presolve_with_highs

    @gurobi_presolve_with_highs.setter
    def gurobi_presolve_with_highs(self, gurobi_presolve_with_highs: bool) -> None:
        self._state_planner.gurobi_presolve_with_highs = gurobi_presolve_with_highs

    @property
    def plan(self) -> BuildPlan | None:
        """The plan `plan_now` found last, or `None` before it found one."""
        return self._plan

    def read_state(self) -> PlannerState:
        """The state of the game now, as the planner reads it: what `plan_now` plans from unless handed another."""
        return self._state_reader.read_state()

    def measure_idle_time(self, plan: BuildPlan, *, until: GameTime | None = None) -> tuple[ProducerIdleTime, ...]:
        """How long the structures of `plan` stand idle before `until`, by default the plan's horizon, as
        `StatePlanner.measure_idle_time` measures it."""
        return self._state_planner.measure_idle_time(plan, until=until)

    def has_production_not_shown(self) -> bool:
        """Whether a command that costs minerals or vespene went out to one of this player's units lately and the
        observation may not show it yet. `read_state` reads the observation, so it leaves out what such a command
        makes, and a plan from it would make that again: a bot plans once this is false."""
        abilities = self._api.data.abilities
        return any(
            (ability := abilities.get(command.ability)) is not None
            and bool(ability.cost.minerals or ability.cost.vespene)
            for unit in self._api.units.own
            for command in unit.pending_commands
        )

    def plan_now(
        self,
        reward: Reward,
        *,
        horizon: GameTime = GameTime(minutes=5),
        state: PlannerState | None = None,
        economy: EconomyModel = EconomyModel(),
        expected_losses: Mapping[UnitTypeId, int] = NO_EXPECTED_LOSSES,
        start_limits: Mapping[UnitTypeId | UpgradeId, int] = NO_START_LIMITS,
        earliest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] = NO_EARLIEST_STARTS,
        latest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] = NO_LATEST_STARTS,
        cancellable_types: UnitTypeId | Collection[UnitTypeId] = (),
        cancel_penalties: float | Mapping[UnitTypeId, float] = 0.0,
        cancel_restart_delay: GameTime = GameTime.ZERO,
        expansions: Sequence[Expansion] = (),
        grid: TimeGrid | None = None,
        fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None = None,
        add_on_hosts_apart_for: GameTime = GameTime.INFINITE,
        max_ignored_overrun_fraction: float = 0.25,
        unlock_fraction: float = 1.0,
        spendable_income_fraction: float = 0.5,
        stage_count: int = 1,
        stage_duration: GameTime = GameTime(minutes=1),
        keep_worker_split: bool = True,
        time_limit: float | None = 3.0,
        node_limit: int | None = None,
        relative_gap: float = 1e-4,
    ) -> BuildPlan | None:
        """The plan worth the most by `reward`, or `None` if the solver finds no plan within its limits. `plan` holds
        the last plan found, so a call that finds none leaves it as it was.

        `horizon` is how far ahead the plan looks, 5 minutes by default. Nothing that pays back only after the horizon
        is planned unless the reward values it directly, an expansion for one. A longer horizon takes longer to solve.

        `state` is the state of the game the plan starts from: by default what `read_state()` reads now. Its time is the
        plan's start.

        `economy` says what workers bring in and how long they walk to build.

        `expected_losses` is the units the bot is sure to lose shortly, how many of each type: a barracks about to
        fall, say. The plan starts without them: they make nothing, are worth nothing, take no supply and give none.
        Nothing else changes: what such a unit is making stays in the plan, and so do the mineral fields and gas
        buildings, since the state does not say which unit they belong to. A bot that loses a whole base changes the
        `state` it hands over instead.

        `start_limits` is the most a plan may start of a unit type or an upgrade, none for 0, not counting what is
        already in production. It is for what the bot will not make: a reactor it does not build, or an orbital command
        it does not morph. Two types that count as one unit take the lower of their limits, and a limit on something the
        plan would not make anyway does nothing.

        `earliest_starts` is the game time before which a plan starts none of a unit type or an upgrade: no Stimpack
        before 1:40, say. It is the bot's judgment, not a rule of the game's, and it is there to make a plan cheaper to
        find: the solver has that much less to decide, which shows on a fine grid and where every item starts whole.
        A plan that starts something at the very time given may be worth less than one free to start it sooner, so a
        bot checks for that and hands over an earlier time. A time the game is already past does nothing, nor does one
        for something the plan would not make, and two types that count as one unit take the later of their times.
        A plan starts things in the grid's intervals, so a time inside an interval rules the whole interval out: on
        intervals of 24 seconds, as much as 24 seconds more. What is already in production stays.

        `latest_starts` is the game time after which a plan starts none of a unit type or an upgrade: no SCV after
        6:00, say. It is for what the bot stops making, where `start_limits` is for how many it makes, and it too
        leaves the solver less to decide. A plan may still start one in the interval the time lies in, which the bot
        then starts anywhere in that interval: on intervals of 24 seconds, as much as 24 seconds after the time. With
        a time the game is already past the plan starts none, as it does where the time is before the type's earliest
        start. Two types that count as one unit take the earlier of their times, a time for something the plan would
        not make does nothing, and what is already in production stays.

        `cancellable_types` is the unit types, or the one type, whose structures going up the plan may cancel, none by
        default. `UnitType.Structure.type_ids` allows every structure. The plan cancels a structure where its refund is
        worth more to the reward than the structure, and lists it in its `cancellations` for the bot to cancel. The
        plan counts on every other structure going up, so a bot sends a worker to one that no worker is building. A
        structure not begun, whose worker is still on its way to place it, is never cancelled, and a type that no worker
        builds does nothing. A cancelled refinery's geyser is free for the plan, but a cancelled command center's
        expansion only for the next plan. On a reward of army units alone a command center going up pays back only
        after the horizon, so the plan cancels it. To keep it, hand over
        `UnitType.Structure.type_ids - UnitType.AnyCommandCenter.type_ids`.

        `cancel_penalties` is what a cancel has to gain before the plan makes it: one number for every type, or a
        number for each unit type, none for a type left out, and 0 by default. It is in the reward's unit, so a penalty
        of 30 is what a unit of weight 1 is worth in 30 seconds. The solver takes it off what it makes the most of for
        each structure the plan cancels, and the plan's `reward` is given without it. With none, a plan cancels for
        any gain, however small: a structure it starts again seconds later, for the minerals in between. Two types that
        count as one unit take the higher of their penalties, and a penalty on a type that is not among the
        `cancellable_types` does nothing.

        `cancel_restart_delay` is for how long from its start a plan that cancels a structure starts none of the
        structure's type, no time by default. It is a rule of the bot's, not of the game's: with it a plan cannot
        cancel a barracks for the minerals now and start a barracks again seconds later, and a plan the `time_limit`
        stops short of the best cannot either, which no penalty rules out. It holds every start of the type, so a plan
        that starts a supply depot every few seconds cancels none. It does not keep a plan from cancelling: one that
        is stopped short of the best may still cancel a supply depot, and then starts no depot for the delay. And it
        holds one plan alone: the next knows of no cancel.

        `expansions` are the expansions the bot means to take next, from `api.expansions`, in the order it means to take
        them, without those already being built on. A plan starts at most that many command centers: the first brings
        the mineral fields left and the free geysers of the first expansion, and so on. An expansion with a townhall on
        it already, anyone's, is left out. With none, the default, a plan starts no command center. A command center
        already going up, or one a worker is on its way to build, needs no entry: the state holds what it brings, which
        is nothing for one built at no expansion.

        The next six say how the plan is laid out in time. Each has a default that suits a normal game.

        `grid` is the grid of time intervals a plan is laid out on, by default `TimeGrid.doubling()`: short intervals at
        first and longer ones later. Whatever a plan starts, it starts at the beginning of an interval, and a build
        counts as done from the first boundary between intervals at or after its end.

        `fluid_after` says for how long each thing is planned in whole numbers. The planner plans the near future
        exactly: one barracks, then another. Further ahead it plans in fractions, 0.4 of a barracks, say, which is far
        faster to solve and loses little, since the bot carries out only the first steps before it plans again.
        `fluid_after` is a function that takes a unit type or an upgrade and returns the time from the plan's start
        after which it may be planned in fractions, or `None` for the default; `GameTime.INFINITE` keeps it whole
        throughout. The default grows with what the thing costs and shrinks as the income grows. At the income a game
        starts with, it is 60 seconds for each 100 minerals and vespene: 4:00 for a command center, 2:30 for a factory
        or a starport, 2:00 for an upgrade of 100 and 100, 1:30 for a barracks or an orbital command, and 1:00 for a
        supply depot. At three times that income it is a third of each, and it is never under 30 seconds. A longer time
        makes a plan exact further ahead, and the solve slower.

        `add_on_hosts_apart_for` is for how long from a plan's start the planner tells a barracks, factory or starport
        with an add-on from one with none: for the whole plan by default. A barracks with no add-on makes one thing at a
        time, a marine or its add-on (in game), and a marine in training does not move. So for that long a plan chooses
        for each unit that needs no tech lab whether a structure with an add-on trains it or one with none, which the
        item says as its `producer_has_add_on`, and starts an add-on only on a structure that is free. Past it, and with
        `GameTime.ZERO` throughout, the planner counts all of a type's structures together, and a plan may start a
        reactor at a barracks that is training while another is free. A plan that tells them apart has a variable and up
        to two rows more for each such unit in each interval, and none more where it holds no add-on or no such unit. It
        does not tell a tech lab from a reactor: a marine at a tech lab may still keep a marauder waiting while a
        reactor has room.

        `max_ignored_overrun_fraction` is how far a build may run into the next interval and still leave that interval
        free for the next build of the same producer, as a fraction of the interval: by default a quarter. It matters
        where a build time is not a whole number of intervals. On the default grid, SCVs then follow each other every
        272 game steps, as in the game, marauders every 476 for their 480, and marines every 408 for their 400. With 0
        no overrun is ignored, and with 1 every one is.

        `unlock_fraction` is how much of a requirement must be done before what needs it may start, by default 1: no
        starport before a whole factory. It matters only far ahead, where structures are planned in fractions. A lower
        value lets that share of a factory unlock a starport. With 0 any fraction does: the solve is faster, but a plan
        may then make units on a structure it never lists.

        `spendable_income_fraction` is how much of an interval's income may pay for what starts in that interval, beside
        what is in the bank at its start: by default a half. A thing the bot can afford in the first half of an interval
        then counts as started at the interval's start, and one it can afford only later waits for the next, so a start
        is at most half an interval early or late. With 0 every start waits until the bank alone pays for it, up to an
        interval late, and with 1 every start is as early as it could be. It matters most where intervals are long.

        `stage_count` is how many stages the plan is solved in, 1 by default. A grid's later intervals are long, so a
        plan is coarse there, and short intervals throughout make a program too large to solve. With more stages, `grid`
        starts over with each: a stage solves the whole plan, keeps what it starts in its first `stage_duration`, a
        minute by default, and the next holds that and solves the plan again on a grid whose short intervals begin
        there. With four stages of a minute, each of the first four minutes has the grid's shortest intervals. The
        `horizon` stays where it is. `fluid_after` and `add_on_hosts_apart_for` count from each stage's start, and reach
        at least to the next stage's, so that a stage keeps no fraction of a structure.

        A stage ends at the first edge of the grid at or after its `stage_duration`, and there are fewer stages where
        one would start at the horizon. No later stage changes what one kept, so the plan is the best that starts with
        what the stages before kept, and not the best of all. `keep_worker_split` is whether a stage also keeps how the
        workers were divided between minerals and vespene before it, as it does by default. A structure then rarely
        starts in a stage's first seconds, since its SCV would have to leave the minerals before the stage starts.
        Without it a stage may divide them anew, in a larger program, and what was kept stays affordable all the same.

        `time_limit`, `node_limit` and `relative_gap` say when the solve may stop. `plan_now` solves before it returns,
        so a turn that plans is that much longer. `time_limit` is the most seconds of wall-clock time the solve may
        take, 3 by default, and `node_limit` the most nodes of branching; `None` for either is no limit. A node limit
        gives the same plan on every machine, and a time limit does not. Before either, the solve stops once the plan is
        proven within `relative_gap` of the best there is, as a share of what the plan is worth: 0.0001 by default. A
        larger gap ends the solve sooner, with a plan that may be worth that much less. A plan in stages has its
        `time_limit` for all of them, each taking at most an equal share of what is left, and the other two for each.
        The default 3 seconds are short for several stages: what a stage cut short decided is kept by those after it. A
        stage that finds no plan ends the solve with the plan of the stage before.

        Raises `ValueError` for a unit type or an upgrade in the reward that Terran does not make; a horizon not longer
        than 0; a `time_limit`, `node_limit` or `stage_duration` not above 0; a `stage_count` below 1; a negative
        `relative_gap`, expected loss, start limit, cancel penalty, cancel restart delay or `add_on_hosts_apart_for`; a
        cancel penalty that is not finite; more expected losses of a type than the state has alive; a
        `max_ignored_overrun_fraction`, an `unlock_fraction` or a `spendable_income_fraction` outside 0 to 1; a negative
        time from `fluid_after` or from `economy`'s `builder_walk_time`; a factor from the reward's `time_factor`, or
        from a term's `time_factor` or `count_factor`, that is negative or not finite; or a `state` holding a unit in
        production that Terran does not make.
        """
        plan = self._state_planner.plan(
            reward,
            self.read_state() if state is None else state,
            horizon=horizon,
            economy=economy,
            expected_losses=expected_losses,
            start_limits=start_limits,
            earliest_starts=earliest_starts,
            latest_starts=latest_starts,
            cancellable_types=cancellable_types,
            cancel_penalties=cancel_penalties,
            cancel_restart_delay=cancel_restart_delay,
            planned_expansions=self._state_reader.planned_expansions_of(expansions),
            grid=grid,
            fluid_after=fluid_after,
            add_on_hosts_apart_for=add_on_hosts_apart_for,
            max_ignored_overrun_fraction=max_ignored_overrun_fraction,
            unlock_fraction=unlock_fraction,
            spendable_income_fraction=spendable_income_fraction,
            stage_count=stage_count,
            stage_duration=stage_duration,
            keep_worker_split=keep_worker_split,
            time_limit=time_limit,
            node_limit=node_limit,
            relative_gap=relative_gap,
        )
        if plan is not None:
            self._plan = plan
        return plan
