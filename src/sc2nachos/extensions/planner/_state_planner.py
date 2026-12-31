"""The build planner without an api: what to make and when, from a state handed to it."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from types import MappingProxyType
from typing import TYPE_CHECKING, final

from sc2nachos.extensions.planner._economy_model import EconomyModel
from sc2nachos.extensions.planner._idle_time import IdleTimeMeasurer
from sc2nachos.extensions.planner._milp import Solver, SolverSettings, check_gurobi_starts
from sc2nachos.extensions.planner._plan_inputs import PlanInputs, PlannedExpansion
from sc2nachos.extensions.planner._reward import BASE_RESOURCE_TYPES
from sc2nachos.extensions.planner._staged_plan_solver import StagedPlanSolver
from sc2nachos.extensions.planner._terran_model import TerranModel
from sc2nachos.extensions.planner._time_grid import TimeGrid
from sc2nachos.gametime import GameTime
from sc2nachos.ids import UnitTypeId

if TYPE_CHECKING:
    from sc2nachos.extensions.planner._build_plan import BuildPlan
    from sc2nachos.extensions.planner._idle_time import ProducerIdleTime
    from sc2nachos.extensions.planner._planner_state import PlannerState
    from sc2nachos.extensions.planner._reward import Reward
    from sc2nachos.extensions.planner._terran_model import ProductionItem
    from sc2nachos.gamedata import GameData
    from sc2nachos.ids import UpgradeId

NO_EXPECTED_LOSSES: Mapping[UnitTypeId, int] = MappingProxyType({})
NO_START_LIMITS: Mapping[UnitTypeId | UpgradeId, int] = MappingProxyType({})
NO_EARLIEST_STARTS: Mapping[UnitTypeId | UpgradeId, GameTime] = MappingProxyType({})
NO_LATEST_STARTS: Mapping[UnitTypeId | UpgradeId, GameTime] = MappingProxyType({})


@final
class StatePlanner:
    """The build planner without an api, for Terran: it plans from a `PlannerState` handed to it, by the game's data
    alone. `Planner` reads the state of the game an api plays and hands it to one of these. Use it where there is no
    game: to plan from a state made by hand, in a test, a benchmark, or a tool that works out a build order.

    ```python
    from sc2nachos.extensions.planner import StatePlanner
    from sc2nachos.testing import load_game_data

    planner = StatePlanner(load_game_data())
    plan = planner.plan(reward, state)
    ```

    `game_data` is the game's data, an api's `data`, from which what Terran makes is read. Every other argument is
    `Planner`'s, which says what each does and what the planner assumes of the game, and like there each is an
    attribute that may be set later.

    Raises `ValueError` for a `gurobi_threads` below 1; and, for `Solver.GUROBI`, `ImportError` without gurobipy and
    highspy installed and `RuntimeError` where Gurobi cannot start, as without a license.
    """

    __slots__ = ("_gurobi_presolve_with_highs", "_gurobi_threads", "_model", "_solver", "_solver_display")

    def __init__(
        self,
        game_data: GameData,
        *,
        solver: Solver = Solver.HIGHS,
        solver_display: bool = False,
        gurobi_threads: int = 1,
        gurobi_presolve_with_highs: bool = True,
    ) -> None:
        self.solver = solver
        self.solver_display = solver_display
        self.gurobi_threads = gurobi_threads
        self.gurobi_presolve_with_highs = gurobi_presolve_with_highs
        self._model = TerranModel(game_data)

    @property
    def solver(self) -> Solver:
        """The solver that finds the plans from now on, as `Planner.solver` says."""
        return self._solver

    @solver.setter
    def solver(self, solver: Solver) -> None:
        if solver is Solver.GUROBI:
            check_gurobi_starts()
        self._solver = solver

    @property
    def solver_display(self) -> bool:
        """Whether the solver prints its log of each solve from now on, as `Planner.solver_display` says."""
        return self._solver_display

    @solver_display.setter
    def solver_display(self, solver_display: bool) -> None:
        self._solver_display = solver_display

    @property
    def gurobi_threads(self) -> int:
        """How many threads Gurobi solves on from now on, as `Planner.gurobi_threads` says."""
        return self._gurobi_threads

    @gurobi_threads.setter
    def gurobi_threads(self, gurobi_threads: int) -> None:
        if gurobi_threads < 1:
            raise ValueError(f"Gurobi must run on a thread at least, not {gurobi_threads}")
        self._gurobi_threads = gurobi_threads

    @property
    def gurobi_presolve_with_highs(self) -> bool:
        """Whether Gurobi solves what HiGHS's presolve leaves of a plan's program from now on, as
        `Planner.gurobi_presolve_with_highs` says."""
        return self._gurobi_presolve_with_highs

    @gurobi_presolve_with_highs.setter
    def gurobi_presolve_with_highs(self, gurobi_presolve_with_highs: bool) -> None:
        self._gurobi_presolve_with_highs = gurobi_presolve_with_highs

    def plan(
        self,
        reward: Reward,
        state: PlannerState,
        *,
        horizon: GameTime = GameTime(minutes=5),
        economy: EconomyModel = EconomyModel(),
        expected_losses: Mapping[UnitTypeId, int] = NO_EXPECTED_LOSSES,
        start_limits: Mapping[UnitTypeId | UpgradeId, int] = NO_START_LIMITS,
        earliest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] = NO_EARLIEST_STARTS,
        latest_starts: Mapping[UnitTypeId | UpgradeId, GameTime] = NO_LATEST_STARTS,
        cancellable_types: UnitTypeId | Collection[UnitTypeId] = (),
        cancel_penalties: float | Mapping[UnitTypeId, float] = 0.0,
        cancel_restart_delay: GameTime = GameTime.ZERO,
        planned_expansions: Sequence[PlannedExpansion] = (),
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
        """The plan worth the most by `reward` from `state`, or `None` if the solver finds no plan within its limits.

        `planned_expansions` is what each expansion the bot means to take next brings, in the order it means to take
        them: the mineral fields and the free geysers of each. A plan starts at most that many command centers, and
        none by default. It stands for the `expansions` of `Planner.plan_now`, which reads these counts off the game.

        Every other argument is that of `Planner.plan_now`, which says what each does.

        Raises `ValueError` for what `Planner.plan_now` does.
        """
        if time_limit is not None and time_limit <= 0:
            raise ValueError(f"a time limit must be above 0 seconds, not {time_limit}")
        if node_limit is not None and node_limit <= 0:
            raise ValueError(f"a node limit must be above 0, not {node_limit}")
        if relative_gap < 0:
            raise ValueError(f"the relative gap must not be negative, not {relative_gap}")
        if stage_count < 1:
            raise ValueError(f"a plan must be solved in a stage at least, not {stage_count}")
        if stage_duration <= GameTime.ZERO:
            raise ValueError(f"a stage must be longer than 0, not {stage_duration}")
        grid = TimeGrid.doubling() if grid is None else grid
        inputs = self._make_plan_inputs(
            reward,
            state,
            horizon=horizon,
            economy=economy,
            expected_losses=expected_losses,
            start_limits=start_limits,
            earliest_starts=earliest_starts,
            latest_starts=latest_starts,
            cancellable_types=cancellable_types,
            cancel_penalties=cancel_penalties,
            cancel_restart_delay=cancel_restart_delay,
            planned_expansions=planned_expansions,
            grid=grid,
            fluid_after=fluid_after,
            add_on_hosts_apart_for=add_on_hosts_apart_for,
            max_ignored_overrun_fraction=max_ignored_overrun_fraction,
            unlock_fraction=unlock_fraction,
            spendable_income_fraction=spendable_income_fraction,
        )
        staged_plan_solver = StagedPlanSolver(
            inputs,
            grid=grid,
            stage_count=stage_count,
            stage_duration=stage_duration,
            keep_worker_split=keep_worker_split,
        )
        solver_settings = SolverSettings(
            solver=self._solver,
            time_limit=time_limit,
            node_limit=node_limit,
            relative_gap=relative_gap,
            display=self._solver_display,
            gurobi_threads=self._gurobi_threads,
            gurobi_presolve_with_highs=self._gurobi_presolve_with_highs,
        )
        return staged_plan_solver.solve(solver_settings)

    def measure_idle_time(self, plan: BuildPlan, *, until: GameTime | None = None) -> tuple[ProducerIdleTime, ...]:
        """How long the structures of `plan` stand idle before `until`, by default the plan's horizon and never later:
        a `ProducerIdleTime` for each set of structure types that make the same things, of those that stand in that
        time.

        It counts the structures that stood as the plan started and those the plan starts, and as busy only what the
        plan starts. So a structure that was making something as the plan started counts as idle until the plan starts
        something there, and one that was going up is not counted: a plan from a game's start has neither. An item the
        plan starts in fractions, `PlanItem.is_fluid`, counts whole from where it is listed, so the time measured
        there is rough.

        Raises `ValueError` for a plan that makes what Terran does not."""
        horizon = plan.intervals[-1].end.time
        until = horizon if until is None else max(plan.time, min(until, horizon))
        return IdleTimeMeasurer(plan, self._model).measure_idle_times(until=until)

    def _make_plan_inputs(
        self,
        reward: Reward,
        state: PlannerState,
        *,
        horizon: GameTime,
        economy: EconomyModel,
        expected_losses: Mapping[UnitTypeId, int],
        start_limits: Mapping[UnitTypeId | UpgradeId, int],
        earliest_starts: Mapping[UnitTypeId | UpgradeId, GameTime],
        latest_starts: Mapping[UnitTypeId | UpgradeId, GameTime],
        cancellable_types: UnitTypeId | Collection[UnitTypeId],
        cancel_penalties: float | Mapping[UnitTypeId, float],
        cancel_restart_delay: GameTime,
        planned_expansions: Sequence[PlannedExpansion],
        grid: TimeGrid,
        fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None,
        add_on_hosts_apart_for: GameTime,
        max_ignored_overrun_fraction: float,
        unlock_fraction: float,
        spendable_income_fraction: float,
    ) -> PlanInputs:
        """The inputs of the program that `plan` solves for the same arguments, as a single stage.

        Raises `ValueError` for what `plan` does, but for a solve's limits and stages.
        """
        if not 0 <= max_ignored_overrun_fraction <= 1:
            raise ValueError(
                f"the overrun ignored must be a fraction of an interval, 0 to 1, not {max_ignored_overrun_fraction}"
            )
        if not 0 <= unlock_fraction <= 1:
            raise ValueError(f"the unlock fraction must be 0 to 1, not {unlock_fraction}")
        if not 0 <= spendable_income_fraction <= 1:
            raise ValueError(f"the spendable income fraction must be 0 to 1, not {spendable_income_fraction}")
        if add_on_hosts_apart_for < GameTime.ZERO:
            raise ValueError(f"add_on_hosts_apart_for must not be negative, not {add_on_hosts_apart_for}")
        if any(limit < 0 for limit in start_limits.values()):
            raise ValueError(f"start limits must not be negative: {dict(start_limits)}")
        if cancel_restart_delay < GameTime.ZERO:
            raise ValueError(f"the cancel restart delay must not be negative, not {cancel_restart_delay}")
        if isinstance(cancellable_types, UnitTypeId):
            cancellable_types = (cancellable_types,)
        cancellable_types = frozenset(self._model.unit_type_counted_as(unit_type) for unit_type in cancellable_types)
        # Mineral fields and geysers are counted, and nothing makes them.
        unit_types = reward.unit_types - BASE_RESOURCE_TYPES
        items = self._model.items_for(unit_types=unit_types, upgrades=reward.upgrades)
        state = self._state_without_expected_losses(state, expected_losses)
        return PlanInputs(
            items=items,
            model=self._model,
            edge_seconds=grid.edge_seconds(horizon),
            state=state,
            reward=reward,
            economy=economy,
            start_limits=start_limits,
            earliest_start_seconds=self._earliest_start_seconds_by_counted_type(earliest_starts, state),
            latest_start_seconds=self._latest_start_seconds_by_counted_type(latest_starts, state),
            cancellable_types=cancellable_types,
            cancel_penalties=self._cancel_penalties_by_counted_type(cancel_penalties, cancellable_types),
            cancel_restart_delay_seconds=cancel_restart_delay.seconds,
            planned_expansions=planned_expansions,
            add_on_hosts_apart_seconds=add_on_hosts_apart_for.seconds,
            fluid_after_seconds=self._fluid_after_seconds_of(
                items, fluid_after=fluid_after, state=state, economy=economy
            ),
            max_ignored_overrun_fraction=max_ignored_overrun_fraction,
            unlock_fraction=unlock_fraction,
            spendable_income_fraction=spendable_income_fraction,
        )

    def _earliest_start_seconds_by_counted_type(
        self, earliest_starts: Mapping[UnitTypeId | UpgradeId, GameTime], state: PlannerState
    ) -> dict[UnitTypeId | UpgradeId, float]:
        """`earliest_starts` in seconds from the time of `state`, each unit type's under the type it counts as, the
        latest of those of one type."""
        seconds_by_counted_type: dict[UnitTypeId | UpgradeId, float] = {}
        for made, earliest_start in earliest_starts.items():
            counted = self._model.unit_type_counted_as(made) if isinstance(made, UnitTypeId) else made
            seconds = (earliest_start - state.time).seconds
            seconds_by_counted_type[counted] = max(seconds, seconds_by_counted_type.get(counted, -math.inf))
        return seconds_by_counted_type

    def _latest_start_seconds_by_counted_type(
        self, latest_starts: Mapping[UnitTypeId | UpgradeId, GameTime], state: PlannerState
    ) -> dict[UnitTypeId | UpgradeId, float]:
        """`latest_starts` in seconds from the time of `state`, each unit type's under the type it counts as, the
        earliest of those of one type."""
        seconds_by_counted_type: dict[UnitTypeId | UpgradeId, float] = {}
        for made, latest_start in latest_starts.items():
            counted = self._model.unit_type_counted_as(made) if isinstance(made, UnitTypeId) else made
            seconds = (latest_start - state.time).seconds
            seconds_by_counted_type[counted] = min(seconds, seconds_by_counted_type.get(counted, math.inf))
        return seconds_by_counted_type

    def _cancel_penalties_by_counted_type(
        self, cancel_penalties: float | Mapping[UnitTypeId, float], cancellable_types: frozenset[UnitTypeId]
    ) -> dict[UnitTypeId, float]:
        """`cancel_penalties` by the unit type each type counts as: one number as the penalty of each of the
        `cancellable_types`, and of two types that count as one, the higher penalty.

        Raises `ValueError` for a penalty that is negative or not finite.
        """
        if not isinstance(cancel_penalties, Mapping):
            cancel_penalties = dict.fromkeys(cancellable_types, float(cancel_penalties))
        if not all(math.isfinite(penalty) and penalty >= 0 for penalty in cancel_penalties.values()):
            raise ValueError(f"cancel penalties must be finite and not negative: {dict(cancel_penalties)}")

        penalties_by_counted_type: dict[UnitTypeId, float] = {}
        for unit_type, penalty in cancel_penalties.items():
            counted_type = self._model.unit_type_counted_as(unit_type)
            penalties_by_counted_type[counted_type] = max(penalties_by_counted_type.get(counted_type, 0.0), penalty)
        return penalties_by_counted_type

    def _state_without_expected_losses(
        self, state: PlannerState, expected_losses: Mapping[UnitTypeId, int]
    ) -> PlannerState:
        """`state` without the units of `expected_losses`: how many of each type the bot expects to lose, each as the
        type it counts as. Their supply is given back, the cap is lowered to what the units left provide, and no more
        workers collect vespene than SCVs are left.

        All else is the state's: what is in production, and the mineral fields and gas buildings, of which the state
        does not say whose they are. An orbital command lost takes the least of the `orbital_command_energies` with it,
        and a MULE lost the shortest of the `mule_times_left`.

        Raises `ValueError` for a negative number, and for more of a type than the state has alive.
        """
        lost: dict[UnitTypeId, int] = {}
        for unit_type, count in expected_losses.items():
            if count < 0:
                raise ValueError(f"expected losses must not be negative: {dict(expected_losses)}")
            if count:
                counted = self._model.unit_type_counted_as(unit_type)
                lost[counted] = lost.get(counted, 0) + count
        if not lost:
            return state

        units = dict(state.units)
        unit_data = self._model.game_data.units
        supply_used = state.supply_used
        for unit_type, count in lost.items():
            if count > units.get(unit_type, 0):
                raise ValueError(
                    f"the state has {units.get(unit_type, 0)} {unit_type.name} alive, fewer than the {count} expected "
                    f"lost"
                )
            units[unit_type] -= count
            supply_used -= unit_data[unit_type].supply_used * count
        supply_cap = state.supply_cap
        if any(unit_data[unit_type].supply_provided for unit_type in lost):
            supply_provided = sum(unit_data[unit_type].supply_provided * count for unit_type, count in units.items())
            supply_cap = min(supply_cap, supply_provided)
        energies = state.orbital_command_energies
        if energies is not None and (orbital_commands_lost := lost.get(UnitTypeId.ORBITAL_COMMAND, 0)):
            energies = tuple(sorted(energies, reverse=True)[: len(energies) - orbital_commands_lost])
        mules_left = max(len(state.mule_times_left) - lost.get(UnitTypeId.MULE, 0), 0)
        return dataclasses.replace(
            state,
            units=units,
            supply_used=max(supply_used, 0.0),
            supply_cap=supply_cap,
            vespene_collectors=min(state.vespene_collectors, units.get(UnitTypeId.SCV, 0)),
            idle_workers=min(state.idle_workers, units.get(UnitTypeId.SCV, 0)),
            orbital_command_energies=energies,
            mule_times_left=tuple(sorted(state.mule_times_left, reverse=True)[:mules_left]),
        )

    def _fluid_after_seconds_of(
        self,
        items: Sequence[ProductionItem],
        *,
        fluid_after: Callable[[UnitTypeId | UpgradeId], GameTime | None] | None,
        state: PlannerState,
        economy: EconomyModel,
        default_seconds_per_hundred_resources: float = 60.0,
        min_default_seconds: float = 30.0,
    ) -> tuple[float, ...]:
        """The seconds from the plan's start after which each of `items` is fluid, starting in whole numbers until then:
        what `fluid_after` returns for what it makes or researches, or where that is `None` or there is no function,
        the default for a plan from `state` by `economy`, as `Planner.plan_now` says.

        By default an item starts whole for `default_seconds_per_hundred_resources` for each 100 minerals and vespene it
        costs at the income a game starts with, less in proportion at a higher income, but for `min_default_seconds` at
        least. The income a game starts with is that of twelve workers on eight mineral fields, and the state's what
        its SCVs mine if every one mines, with its orbital commands' MULEs, each by `economy`. A state that brings in
        nothing counts as a game's start.

        Raises `ValueError` for a negative time from `fluid_after`.
        """
        start_income = economy.minerals_mined_per_second(workers=12, mineral_fields=8, orbital_commands=0)
        income = economy.minerals_mined_per_second(
            workers=state.units.get(UnitTypeId.SCV, 0),
            mineral_fields=state.mineral_fields,
            orbital_commands=state.units.get(UnitTypeId.ORBITAL_COMMAND, 0),
        )
        start_income_fraction = min(1.0, start_income / income) if income > 0 else 1.0
        seconds_per_hundred_resources = default_seconds_per_hundred_resources * start_income_fraction
        seconds: list[float] = []
        for item in items:
            returned = None if fluid_after is None else fluid_after(item.product)
            if returned is None:
                by_cost = seconds_per_hundred_resources * (item.cost.minerals + item.cost.vespene) / 100
                seconds.append(max(min_default_seconds, by_cost))
            elif returned < GameTime.ZERO:
                raise ValueError(
                    f"fluid_after must not return a negative time, but returned {returned} for {item.name}"
                )
            else:
                seconds.append(returned.seconds)
        return tuple(seconds)
