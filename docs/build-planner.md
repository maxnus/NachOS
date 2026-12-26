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
  something only together, as medivacs are with the infantry they heal.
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
- **The near term only.** Far ahead the planner plans in fractions, which is far faster to solve. An item from there
  reads `is_fluid`: it is what the plan expects to follow, not what it settled on. A bot carries out a plan's first
  steps and plans again.
- **Workers.** `plan.interval_at(api.time)` is the interval the game is in, `None` once the plan has run out, and its
  `collectors` how many workers the plan has collecting vespene now. A bot keeps that many at its refineries and has
  every other worker mine.
- **What the plan expects.** Each interval's `start` and `end` hold the stock, what was collected, and the units and
  upgrades expected then, so `plan.intervals[-1].end.units` is what the plan comes to.
- **In a log.** `plan.to_string()` is the whole plan as text, a line an item, and `item.to_string()` one such line,
  `"3:12 SUPPLY_DEPOT"`.

[`examples/terran_planner_bot.py`](../examples/terran_planner_bot.py) is a whole bot that carries plans out so. Its
reward values SCVs, marines, marauders and five upgrades. Marines and marauders are worth more in a mix, a term of two
groups, more once Stimpack is done, a term with `requirements`, and more as the game goes on, a `time_factor`. It plans
every 20 seconds and starts the items due in the plan's order, each as soon as a unit can make it, setting aside the
cost of one it cannot pay for yet so that nothing after it spends that money first. It keeps as many SCVs at its
refineries as the plan has collecting now.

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
| `time_limit`, `node_limit`, `relative_gap` | When the solve may stop. A node limit gives the same plan on every machine, for tests and recorded games. |

The main's mineral fields alone, for a second base about to fall with the barracks beside it, one scan kept ready
and half the orbital commands' energy for MULEs, no reactor on a starport and the natural to take:

```python
planner = api.extensions.planner
state = planner.read_state()
fields_kept = main.mineral_fields.alive
state = dataclasses.replace(
    state,
    mineral_fields=len(fields_kept),
    mineral_field_contents=tuple(field.mineral_contents for field in fields_kept),
)
plan = planner.plan_now(
    reward,
    state=state,
    economy=EconomyModel(scans_kept=1, mule_energy_fraction=0.5),
    expected_losses={UnitTypeId.BARRACKS: 1},
    start_limits={UnitTypeId.REACTOR_STARPORT: 0},
    expansions=[natural],
)
```

`Planner(api, ...)` takes how a plan is laid out in time: the grid of intervals, for how long each item is planned in
whole numbers, and how the model rounds a start and a build to the grid. The defaults suit a normal game.

## Solving with Gurobi

Gurobi, a commercial solver, finds plans worth the same faster than HiGHS, which comes with SciPy:

```python
# pip install sc2nachos[gurobi]
from sc2nachos.extensions.planner import Planner, Solver

self.planner = Planner(api, solver=Solver.GUROBI)
```

Gurobi runs on one thread, on what HiGHS's presolve leaves of a plan's program, about half its rows.

- **The license gurobipy comes with** is free, size-limited, for non-production, non-commercial use only, as
  [Gurobi says](https://support.gurobi.com/hc/en-us/articles/29682074018833), and expires with its release, gurobipy
  14's on 2028-11-29. Its limit, 2000 variables and 2000 rows after the presolve, fits a plan on the default grid over 5
  minutes, and may not fit a finer grid, a longer horizon or a reward on many types. A license bought from Gurobi, or an
  academic one, has no limit.
- **A plan Gurobi refuses** is found by HiGHS within what is left of the time limit, with a warning in the log, and
  `plan.solve_report.solver` says which solver found it. HiGHS prints its banner once, the first time it presolves.

## How far a plan was off

`plan.measure_deviation(planner.read_state())`, some seconds after the plan was made, is the game's numbers less what
the plan expected by then, so the plan was optimistic where one is negative. Read together, they say what to change:

- **Less in `collected_resources`:** the workers brought in less than the `EconomyModel` has them bring, so lower its
  rates.
- **As much collected, more `resources` in the bank:** the bot started less than the plan had it start.
- **As much of both, fewer `units`:** units were lost.

The stock and the units are best compared soon after a plan is made, where its intervals are short. What was collected
compares at any time.
