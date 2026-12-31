# The build planner

`sc2nachos.extensions.planner.Planner`, for Terran, works out what to make and when. A bot hands it a `Reward`, which
says what units and upgrades are worth to it, and reads back a `BuildPlan`: the things to make, in order, each with the
time it is expected to start. Whether to expand or to make marines now follows from the economy the planner models, not
from a rule. The planner gives no commands and holds no unit: where a structure goes, which worker builds it and what to
drop once the game moves on stay the bot's.

This page says how to use it. What each argument and each field is, with its default, is in the docstrings, which the
[API reference](https://maxnus.github.io/NachOS/sc2nachos/extensions/planner.html) shows.

## A first plan

The planner is an [extension](extensions.md), built in the bot's own object:

```python
from sc2nachos import Api, GameTime
from sc2nachos.events import TurnEvent
from sc2nachos.extensions.planner import Planner, Reward
from sc2nachos.ids import UnitTypeId


class Extensions:
    def __init__(self, api: Api) -> None:
        self.planner = Planner(api)


api = Api(extensions=Extensions)


@api.on(TurnEvent, min_interval=GameTime(seconds=20))
def replan(event: TurnEvent) -> None:
    reward = Reward.from_unit_weights({UnitTypeId.MARINE: 1.0, UnitTypeId.MEDIVAC: 2.0})
    plan = api.extensions.planner.plan_now(reward)
```

`plan_now` solves before it returns, within 3 seconds by default, so a turn that plans is that much longer. It returns
`None` if the solver finds no plan within its limits, and `planner.plan` holds the last plan found.

## The reward

A reward says what each unit is worth for every second of the plan it is alive, so a unit made sooner is worth more.
Later seconds count less, by the reward's `half_life`.

- **A number** makes every unit of a type worth that much: a marine 1 a second and a medivac 2, above.
- **A `WeightCurve`** in its place makes more units worth less each, so that a plan buys a mix rather than only the
  best type for its cost. `WeightCurve.constant(1.0, end_count=8)` makes each of the first 8 units worth 1 a second,
  and any more worth nothing.
- **A `RewardTerm`** is for anything more, and a reward takes any number as its `terms`: several unit types counted
  together, a worth between two game times or one that changes with the time, and a worth that needs an upgrade done
  or a unit of some type alive first, as hellions worth more once an armory stands.
  `RewardTerm.from_units` builds one. Handed a list of groups of unit types, it builds a term for units worth
  something only together, as medivacs are with the infantry they heal. A group may also count the mineral
  fields and the geysers at the bot's bases:

  ```python
  RewardTerm.from_units([{UnitTypeId.SCV: 1}, {UnitTypeId.MINERAL_FIELD: 2, UnitTypeId.VESPENE_GEYSER: 3}], 0.9)
  ```

  This values two SCVs for each mineral field and three for each geyser. As fields run out, a new base becomes worth
  more. A plan assumes that geysers never run out.
- **`upgrade_weights`** are what each upgrade done is worth.
- **`time_factor`** is a function of the game time that every second's worth is multiplied by, on top of the
  half-life, or in its place with `half_life=None`. `lambda time: 0.0 if time <= GameTime(minutes=4) else 1.0` makes
  a plan worth only what it has after 4:00, for a build order planned from the game's start.

A unit counts as one type whatever form it is in: a sieged tank as a siege tank, and a hellbat as a hellion.

A plan makes only what the reward values and what that needs, with SCVs, supply depots, command centers, orbital
commands, refineries and add-ons.

## Carrying a plan out

- **In order, not to the second.** `plan.items` are in the order the planner expects them to start, and a bot starts
  each as soon as it can pay for it. The times are the model's, which starts everything at the beginning of an interval
  of its grid.
- **By kind.** `item.kind` says how an item is made, a `ProductionKind`: trained, built by a worker, built as an
  add-on, morphed into, or researched. It says which command starts it.
- **At the structure the plan means.** A barracks with no add-on makes one thing at a time, a marine or its add-on
  ([game behavior](reference/game-behavior/abilities-and-orders.md#production)), so a plan settles for each marine
  whether a barracks with an add-on trains it or one with none, and starts an add-on only on a barracks it has kept
  free. `item.producer_has_add_on` says which, and is `None` where the plan does not say: for anything else, and for a
  marine planned in fractions. A bot that trains a marine at whichever barracks is idle may take the one the plan's
  next reactor was to go on, and the reactor then waits for the marine. The same holds for factories and starports.
- **The near term only.** Far ahead the planner plans in fractions, which is far faster to solve. An item from there
  reads `is_fluid`: it is what the plan expects to follow, not what it settled on. A bot carries out a plan's first
  steps and plans again.
- **Not right after a command.** A plan starts from what the game shows, and a command takes an observation or two to
  show there. A plan made in between knows nothing of what was just commanded and makes it again. A bot plans once
  `planner.has_production_not_shown()` is false.
- **Cancellations first.** With `cancellable_types`, a plan may cancel a structure that is going up, where the three
  quarters of its cost the game gives back
  ([game behavior](reference/game-behavior/abilities-and-orders.md#cancels-and-refunds)) are worth more to the reward
  than the structure. `UnitType.Structure.type_ids` allows every structure. `plan.cancellations` lists each one with
  the `unit_id` of the structure. The plan spends the refunds from its start, so a bot cancels before it starts the
  plan's items: `api.units.own.with_ids(cancellation.unit_id).command(AbilityId.CANCEL)`. A refund is in the bank by
  the next observation, so a bot starts the items an observation after it cancels. The plan counts on every other
  structure going up, so a bot sends an SCV to one that no SCV is building. On a reward of army units alone, a command
  center going up does not pay back within the horizon and is cancelled. To keep it, hand over
  `UnitType.Structure.type_ids - UnitType.AnyCommandCenter.type_ids`. A plan cancels for any gain, however small: with
  the bank empty it cancels a structure for the minerals now and starts the same type again seconds later.
  `cancel_penalties` is what a cancel has to gain first, in the reward's unit, one number for every type or a number
  for each. `cancel_restart_delay` rules the same out for a time: a plan that cancels a structure starts none of its
  type until then. It holds a plan the time limit stops short of the best too, which a penalty does not, but only that
  plan: the next knows of no cancel. And it does not keep a plan from cancelling: one stopped short of the best may
  still cancel a supply depot, and then starts no depot for the delay.
- **Workers.** `plan.interval_at(api.time)` is the interval the game is in, `None` once the plan has run out, and its
  `collectors` how many workers the plan has collecting vespene now. A bot keeps that many at its refineries and has
  every other worker mine.
- **What the plan expects.** Each interval's `start` and `end` hold the stock, what was collected, and the units and
  upgrades expected then, so `plan.intervals[-1].end.units` is what the plan comes to.
- **In a log.** `plan.to_string()` is the whole plan as text, a line a cancellation and a line an item, and
  `item.to_string()` one such line, `"3:12 SUPPLY_DEPOT"`.

[`examples/terran_planner_bot.py`](../examples/terran_planner_bot.py) is a whole bot that carries plans out so. Its
reward values SCVs, marines, marauders and five upgrades. Marines and marauders are worth more in a mix, a term of two
groups, more once Stimpack is done, a term with `requirements`, and more as the game goes on, a `time_factor`. It plans
every 20 seconds and starts the items due in the plan's order, each by the command for its kind as soon as a unit can
make it, setting aside the cost of one it cannot pay for yet so that nothing after it spends that money first. It keeps
as many SCVs at its refineries as the plan has collecting now.

## What a plan rests on

What a plan starts from, how far it looks ahead and what the planner assumes of the game are arguments of `plan_now`,
the bot's to read and change:

| Argument | What it is |
|---|---|
| `horizon` | How far ahead the plan looks, 5 minutes by default. A plan makes nothing that pays back only after it: a reward on army units alone then takes no expansion, and one that also values SCVs or command centers takes one it is handed. Over 10 minutes a plan weighs an expansion itself, and a solve takes half again to twice as long. Under 4 minutes a plan's first steps get worse. |
| `expansions` | The expansions the bot means to take next, in order. A plan starts no more command centers than these, so none by default. |
| `state` | The state of the game the plan starts from: `planner.read_state()` by default, plain values a bot may change first. |
| `economy` | An `EconomyModel`: what workers and MULEs bring in, how long a worker walks to build, and how long after a new base is done its fields can be mined. |
| `expected_losses` | The units the bot is sure to lose shortly, how many of each type: a barracks about to fall. The plan starts without them. |
| `start_limits` | The most a plan may start of a type, for what the bot will not make. |
| `earliest_starts` | The game time before which a plan starts none of a type, the bot's judgment: no Stimpack before 1:40. It makes a plan on a fine grid, or one with every item whole, cheaper to find. Nothing by default. |
| `latest_starts` | The game time after which a plan starts none of a type, for what the bot stops making: no SCV after 6:00. Nothing by default. |
| `cancellable_types` | The unit types of which a plan may cancel a structure that is going up, none by default. |
| `cancel_penalties` | What a cancel has to gain before a plan makes it, in the reward's unit: one number for every type, or one for each unit type. 0 by default. |
| `cancel_restart_delay` | For how long from its start a plan that cancels a structure starts none of the structure's type. No time by default. |
| `time_limit`, `node_limit`, `relative_gap` | When the solve may stop. A node limit gives the same plan on every machine, for tests and recorded games. |

A plan for a natural about to fall, with its command center, its refineries and the barracks beside it. The state
does not say which base a mineral field or a refinery belongs to, so the bot leaves it the main's alone, and names the
units it loses:

```python
planner = api.extensions.planner
main = api.player.start_location
fields = main.mineral_fields.alive
refineries = api.units.own.of_type(UnitType.Refinery).complete
kept = refineries.within(10, of=main.center).filter(lambda refinery: refinery.vespene_contents > 0)
state = dataclasses.replace(
    planner.read_state(),
    mineral_fields=len(fields),
    mineral_field_contents=tuple(sorted((field.mineral_contents for field in fields), reverse=True)),
    free_geysers=len(main.free_geysers),
    gas_buildings_with_vespene=len(kept),
    vespene_collectors=sum(refinery.assigned_harvesters for refinery in kept),
)
plan = planner.plan_now(
    reward,
    state=state,
    expected_losses={
        UnitTypeId.COMMAND_CENTER: 1,
        UnitTypeId.REFINERY: len(refineries.within(10, of=main.natural.center)),
        UnitTypeId.BARRACKS: 1,
    },
)
```

`plan_now` also takes how a plan is laid out in time, so that a bot may lay one plan out differently from the next:
`grid`, the grid of intervals; `fluid_after`, for how long each item is planned in whole numbers; and
`max_ignored_overrun_fraction`, `unlock_fraction` and `spendable_income_fraction`, how the model rounds a start and a
build to the grid. The defaults suit a normal game.

`add_on_hosts_apart_for`, one more of them, is for how long from its start a plan tells a structure with an add-on from
one with none, the whole plan by default. It costs a variable and up to two rows for each interval and each unit such a
structure trains without a tech lab, which matters to a plan that has to fit a size-limited license, as in
[Solving with Gurobi](#solving-with-gurobi) below. With `GameTime.ZERO` the planner counts all of a type's structures
together: no item says `producer_has_add_on`, and a plan may start a reactor at a barracks that is training because
another is free.

`stage_count` and `stage_duration` have a plan solved in stages, as in
[A long plan on short intervals](#a-long-plan-on-short-intervals) below.

`Planner(api, ...)` itself takes only the solver and how it runs, each of which is also an attribute a bot may set
later.

## Planning without a game

`StatePlanner` is the planner without an api: it plans from a `PlannerState` made by hand, by the game's data alone,
for a test, a benchmark, or a tool that works out a build order. It takes `Planner`'s arguments, and its `plan` those of
`plan_now`, with a `PlannedExpansion` for each expansion to take, the mineral fields and the free geysers it brings:

```python
from sc2nachos import GameTime, Resources
from sc2nachos.extensions.planner import PlannedExpansion, PlannerState, Reward, StatePlanner
from sc2nachos.ids import UnitTypeId
from sc2nachos.testing import load_game_data

game_start = PlannerState(
    time=GameTime.ZERO,
    resources=Resources(50, 0),
    supply_used=12,
    supply_cap=15,
    units={UnitTypeId.SCV: 12, UnitTypeId.COMMAND_CENTER: 1},
    idle_workers=12,
    mineral_fields=8,
    free_geysers=2,
)
planner = StatePlanner(load_game_data())
plan = planner.plan(
    Reward.from_unit_weights({UnitTypeId.MARINE: 1.0}),
    game_start,
    planned_expansions=[PlannedExpansion(mineral_fields=8, geysers=2)],
)
```

`idle_workers` is how many of the state's workers neither mine, collect nor build yet. A plan has each of them bring
in nothing for the economy's `initial_harvest_delay`, 3 seconds, as it does a new SCV or one moved to a refinery. A
game starts with all twelve idle. `read_state` counts them at a game's first step and none after it, since nothing
the game reports tells a worker at work from an idle one: a bot whose workers stand around, or scout, says how many.

## Saving a plan

A plan found ahead of a game, with all the time the solver likes, can open every game: `plan.to_file(path)` writes it
as JSON, and `BuildPlan.from_file(path)` reads it back, equal to the plan written.

```python
from pathlib import Path

from sc2nachos.extensions.planner import BuildPlan

opening = planner.plan(reward, game_start, time_limit=None)
opening.to_file(Path("opening.json"))

opening = BuildPlan.from_file(Path("opening.json"))
```

The file names each unit type and upgrade by its member's name, so it reads the same under a later NachOS, and holds a
cancellation, an item and a moment to a line, so that under version control it changes by the line. It holds the plan
and nothing the plan was made from: not the game's data, the reward, the economy or the expansions planned. A plan is
right for those alone, so a bot keeps one for each map whose expansions bring something else, and makes them again when
the game's data changes.

`from_file` raises `ValueError` for a file `to_file` did not write, for one written in a format this NachOS no longer
reads, and for one that names a unit type or an upgrade this NachOS does not have.

A bot that keeps several plans in one file of its own, a plan to a map say, writes each as `plan.to_dict()`, a dict
that `json` takes, and reads it with `BuildPlan.from_dict`.

## A long plan on short intervals

A plan is as exact as its intervals are short, and short intervals over many minutes make a program no solver finishes.
So a grid widens with time, and a plan made ahead of a game is exact in its first minutes and rough after: two supply
depots listed at once, say, where one should follow the other. `stage_count` has such a plan solved in stages, each
with the grid's short intervals where the stage begins:

```python
opening = planner.plan(
    reward,
    game_start,
    horizon=GameTime(minutes=8),
    stage_count=4,
    stage_duration=GameTime(minutes=1),
    time_limit=None,
)
```

The first stage solves the plan as ever. The second stage keeps what the first starts in its first minute, and solves
the whole plan again, from the same state to the same horizon, on a grid that starts over at that minute, and so on. The
plan that comes out has the grid's first intervals for each of the first four minutes, and every stage looks as far as
the horizon.

- **A stage ends on the grid**, at the first edge at or after its `stage_duration`. A stage that would start at the
  horizon is left out.
- **What a stage kept, no later stage changes**, though a later one sees more exactly what it leads to. So the plan is
  the best one with those first steps, not the best of all. A `grid` that is too coarse late in the first stage, or a
  `horizon` too short to pay for an expansion, still spoils the first minute.
- **`fluid_after` and `add_on_hosts_apart_for` count from each stage's start**, and hold at least until the next stage
  starts: a stage keeps only whole items. `earliest_starts`, `latest_starts` and the `horizon` are where they were.
- **The workers stay divided as the stage before had them.** With `keep_worker_split=False` a later stage may divide
  them anew up to its start too, which makes its program larger, and that matters to Gurobi's size-limited license.
  What was kept stays affordable either way.
  With the split kept, a later stage can hardly start a structure in its first seconds: the SCV that builds it walks
  there before, 3 seconds by default and 8 to a townhall, and until the stage starts the split has that SCV mining. Of
  25 plans of two stages over 4 minutes from a game's start, 14 were worth as much either way, to 0.02%, and the others
  up to 0.94% less with the split kept, one with its second barracks at 48.6 s rather than 45.5 s.
- **`time_limit` is for all the stages**, and what one leaves of its share goes to those after. The default 3 seconds
  are short for several: what a stage cut short decided is kept by every stage after it. From a game's start on the
  default grid, four stages with HiGHS came to a plan worth 1.7% less than with the 7 seconds they need. For a plan made
  ahead of a game, use `None`.
- **If a stage finds no plan**, the plan is that of the stage before, a whole one, and its `solve_report.is_optimal` is
  `False`. `solve_report.stages` holds a `StageReport` for each stage solved, of `solve_report.stage_count`.

## Solving with Gurobi

Gurobi, a commercial solver, finds plans worth the same faster than HiGHS, which comes with SciPy:

```python
# pip install sc2nachos[gurobi]
from sc2nachos.extensions.planner import Planner, Solver

self.planner = Planner(api, solver=Solver.GUROBI)
```

Gurobi runs on one thread, on what HiGHS's presolve leaves of a plan's program. `Planner`'s `gurobi_threads` gives it
more, and `gurobi_presolve_with_highs=False` hands it the program as it is, for a license that takes it. With
`solver_display=True` either solver prints its log of each solve.

Each of the four is also an attribute of the planner, for a bot that knows what it wants only later in the game:
`planner.gurobi_threads = 4` holds for every plan asked for from then on. Setting `planner.solver = Solver.GUROBI`
fails there and then where Gurobi cannot start, as building the planner with it does.

- **The license gurobipy comes with** is free, size-limited, for non-production, non-commercial use only, as
  [Gurobi says](https://support.gurobi.com/hc/en-us/articles/29682074018833), and expires with its release, gurobipy
  14's on 2028-11-29. Its limit, 2000 variables and 2000 rows after the presolve, fits a plan on the default grid over 5
  minutes, and may not fit a finer grid, a longer horizon or a reward on many types. A license bought from Gurobi, or an
  academic one, has no limit.
- **A plan Gurobi refuses** is found by HiGHS within what is left of the time limit, with a warning in the log, and
  `plan.solve_report.solver` says which solver found it. HiGHS prints its banner once, the first time it presolves.

`plan.solve_report` also holds how long the solve took, in `seconds`, and in `stages` a `StageReport` for each stage,
one for a plan solved in one. A `StageReport` says how large the stage's program is as the planner wrote it, in
`program_size`: its `variable_count`, its `integral_variable_count`, the variables that must be whole numbers, and its
`constraint_count`. For a stage Gurobi solved on what HiGHS's presolve left, `presolved_program_size` is the size of
that, which is what Gurobi's license counts; for one HiGHS solved it is `None`. A bot that logs
`program_size.to_string()` with each plan can tell a slow solve of a large program from a slow machine.

## How far a plan was off

`plan.measure_deviation(planner.read_state())`, some seconds after the plan was made, is the game's numbers less what
the plan expected by then, so the plan was optimistic where one is negative. Read together, they say what to change:

- **Less in `collected_resources`:** the workers brought in less than the `EconomyModel` has them bring, so lower its
  rates.
- **As much collected, more `resources` in the bank:** the bot started less than the plan had it start.
- **As much of both, fewer `units`:** units were lost.

The stock and the units are best compared soon after a plan is made, where its intervals are short. What was collected
compares at any time.

## Structures that stand idle

`planner.measure_idle_time(plan)` says how long the structures of a plan stand without making anything, which is the
first thing to read in a plan made ahead of a game. A barracks that stands for half a minute before its first marine
was built before the plan had a use for it, and the reward is why: it values the barracks, or too little what the
barracks makes.

```python
for idle_time in planner.measure_idle_time(opening, until=GameTime(minutes=4)):
    names = ", ".join(unit_type.name for unit_type in sorted(idle_time.producer_types))
    print(f"{names}: idle for {idle_time.idle.seconds:.0f} s of {idle_time.standing.seconds:.0f} s")
```

Each `ProducerIdleTime` is for the structure types that make the same things: a barracks by itself, and the command
center, the orbital command and the planetary fortress together, since an SCV comes from any of them. A structure
stands from when the plan expects it done, and is idle while it trains nothing, builds no add-on and researches nothing.
A reactor is a second place to train at, which stands and is idle like a structure of its own.

- **A structure built for what it unlocks is idle all the time it stands**: a factory that a starport needs.
- **Measure a plan from a game's start.** A plan holds what it starts, not what was being made as it started, so a
  structure that was training then counts as idle until the plan starts something there.
- **Measure up to where the plan starts its items whole**, with `until`. Far ahead it starts them in fractions and
  lists each where the fractions add up, so the time measured there is rough.
