# Build planner: plan

A planner that, given a reward, a horizon and the state of the game, returns what to make and when: an ordered list of
items, each with the time the model expects it to start. The bot executes the list in order, each item as soon as it
is affordable, and asks for a new list on a cadence. The reward is the input: a bot that wants a large marine army,
a certain number of workers or a counter to what it has scouted says so in the reward, and whether to expand first
or build marines now follows from the economics in the model, not from a rule.

The planner is a NachOS extension, `sc2nachos.extensions.planner`, in the NachOS repository (the owner,
2026-11-07), built by a bot's `Extensions` class as speed mining is and read as `api.extensions.planner`. It reads
the game through NachOS's public api and nothing else, as every extension must. Placement, which worker builds what,
micro and the enemy's behaviour stay the bot's: the enemy enters the planner as constants the bot supplies from its
intel, and the bot's construction manager carries out the plan's structures. AvocaDOS is its first consumer and the
bot its design is tested on, and nothing in it may exist for AvocaDOS alone.

This page holds the decisions, with the measurements behind them, the design, the phases and what is still open.
It lives in NachOS as `.claude/plans/planner-plan.md`, beside `next-steps.md`, which points to it as the work in
progress; AvocaDOS's `docs/plans/` keeps a pointer here, since phases 2 and 4 are AvocaDOS's. The measurements are
from a toy Terran model of 14 item types solved by scipy's HiGHS on a 32-core machine. The toy and this page were
drafted in AvocaDOS and moved with phase 1's pull request, the toy as `tools/planner_toy/` in its first commit,
f1da1b6, and the toy was taken out again before the merge (the owner, 2026-11-23, asked "Should we really commit the
toy to the repo btw?", and then: "Remove it"). It was prototype code on made-up numbers, the one folder left out of
ruff and pyright, with the count-form cut of Open 8 in its fluid intervals, so its counts and objectives are
somewhat off; `tools/benchmark_planner.py` ran its cases on the planner until the owner had them removed (Open 24),
and can be run with them from d71fab27. What only the toy measured, the first ten
rows of the table below and a few sentences of the decisions, can be run again from that commit alone.

## Decisions

1. **A time-indexed MILP, solved by HiGHS through scipy.** Starts of each item per interval are integer or fluid
   variables; minerals, vespene and supply are linear flows; producers, workers and prerequisites are linear
   constraints. Scipy is already a dependency and HiGHS is among the best open-source solvers; a solver of our own
   would not beat it, and the Python side of a solve costs under 0.2 s. The lever is the formulation, below. No
   compiled code of our own: the ladder zip takes compiled packages from locked manylinux wheels, and an extension
   of ours would need a wheel built in CI.
2. **A grid that widens with time, cut to a worker's build time: intervals of 34 game steps doubling from 544** (the
   owner, 2026-11-19, over 2-second intervals doubling every 45 seconds, 63 in all), 68 until 1,088, 136 until 2,176,
   272 until 4,352 and 544 after, 1.5 seconds to 24.3, 57 intervals by ten minutes. Ten-second intervals undertrained
   workers, an SCV every 20 to 30 seconds instead of every 12, and undervalued the plan by 5%; 2 seconds was within
   0.01% of 1 second at half the solve time, but still trained an SCV every 14 seconds for the game's 12.14, a start
   sitting on an interval's first second (Open 9). Every build time is a whole number of game steps, and of 16: a
   worker's 272, of every race, are eight intervals of 34, and stay a whole number of intervals while the intervals
   double to 272, so SCVs chain as in the game; 2 seconds are 44.8 steps and divide nothing. A doubling grid keeps the
   relative timing error constant along the plan. Durations are never rounded: a build enters the producer constraints
   in exact seconds split across the intervals it overlaps; only a start sits on an interval's first second and a
   completion on the next edge. A bot hands `Planner` any other `TimeGrid`. `TimeGrid.doubling` takes
   `initial_interval_duration`, `initial_interval_count`, an even number, and `max_interval_doublings` (the owner,
   2026-11-19, the names too), counts where it took the time of the first doubling and the longest interval: a time need
   not be a whole number of intervals, and the grid then doubled at the last edge before it, at 0:44 for the 0:45 it was
   asked, which a grid cut to a worker cannot afford.
3. **Whole numbers where an item is lumpy, fluid flows where it is not**, for longer the more it costs (the owner,
   phase 1) and the less comes in (the owner, 2026-11-19): an item's starts are integer from the plan's start for 60
   seconds for each 100 minerals and vespene at the income a game starts with, at least 30, and fluid after: a
   command center to 4:00, a factory or a starport to 2:30, a barracks or an orbital command to 1:30, a depot to
   1:00, an SCV or a marine to 0:30. At a higher income the time is shorter in proportion, never under the 30
   seconds, and at a lower one no longer: the income is what the state's SCVs mine if every one mines, with its
   orbital commands' MULEs, against a game's twelve SCVs on eight fields, each by the economy the plan is handed. An
   upgrade has its time by its cost as a unit has (the owner, 2026-11-19), where phase 1 kept it integer over any
   horizon. A bot sets its own for any unit type or upgrade, `Planner(fluid_after=...)` taking a function of either
   that returns `None` for the default, named so by the owner (2026-11-19) over `whole_until` and
   `whole_starts_until`. A plan's item says whether it is fluid, `PlanItem.is_fluid` (the owner, 2026-11-19), since
   a fluid one stands for fractions summed and rounded. The rule: an item stays whole where its cost exceeds an
   interval's income and it is made once an interval at most. The owner's question behind the income was whether a type
   the state holds many of could be fluid sooner, 60 workers against 12: a time divided by the count of the type
   gained little alone and nothing beside the income's, which already brings most items to the 30 seconds, and was
   not built (Open 3 holds the measurements).
   Fluid far-term starts make the far term the value function of the near term, computed by the LP at each node
   instead of learned; the near-term plan did not change when the window moved from 1:30 to 10:00. Depots kept whole
   for minutes stall the solver: 22 near-identical integer starts are symmetric branches. Phase 1 first kept
   townhalls, production and tech structures whole over the whole horizon and the rest for 90 seconds, which left the
   reference configuration 7.6 to 12% from its bound after 3 seconds and 7 to 11% after 10; by cost it was proven
   optimal in 8 to 10 seconds, and is in 2.5 to 4.3 since each item's starts are held as running totals (Open 7).
4. **The reward is a discounted sum over time of concave terms in one currency.** Never the terminal state alone:
   under replanning a terminal reward defers the army forever, and it is far harder to solve. The discount
   half-life, not the horizon, is the economy knob: workers appear once it exceeds a worker's payback time, an
   expansion once it reaches a few minutes. Linear weights buy only the best type per mineral; concave
   piecewise-linear terms, the integral of a utility curve, buy a mix. Allowed: linear terms, concave piecewise
   terms, minima of linear things (complementarity, coverage), shortfall penalties, linear timing constraints. Not
   allowed without binaries: convex bonuses, thresholds, products of counts, capped penalties.
5. **The enemy enters as per-interval constants.** Coverage, each enemy type worth covering up to its count by what
   the own army is worth against it from the unit profiles' effectiveness matrix, is a minimum and so concave; it
   flipped the toy from 50 marauders against armored to 168 marines against air, and ramped marines ahead of air
   forecast for 4:00. Scenarios combine by expectation or by worst case, both concave. A bad matchup is a linear
   penalty, never a capped one.
6. **Expected losses are units a plan starts without** (the owner, 2026-12-25, Open 21, which reverses what stood
   here): `plan_now(expected_losses=...)` takes how many units of each type the bot is sure to lose shortly, and the
   plan starts from the state less those. Until then losses were survival factors on completions, per type and
   interval, at no cost in variables, with only survivors counting for income, supply and the reward.
7. **The builder is an occupancy interval per race, and walks shift it.** Terran's SCV is away from the walk there
   through the build to the walk back; Protoss's probe for the two walks only; Zerg's drone walks there and is gone.
   Walk times are per structure, and the bot's (decision 11): `EconomyModel.builder_walk_time`, by default 8 seconds to
   a command center, about the walk from a main's mineral line to its natural on every map of the pool, and 3 to any
   other structure (the owner, 2026-11-27, from the example bot's walks in game, where they had been 10 and 6, the 10
   from the corpus); the planner reads no path for them. A structure cannot start before its walk unless a worker
   is already on its way. Walks cost Terran 2% and two SCVs.
8. **A plan is executed as an order, not a timetable.** The next item starts when affordable; the predicted times
   are for monitoring and the debug overlay. In AvocaDOS the order maps onto the priorities of the production,
   construction and research objectives, so placement, workers and cancellation stay where they are.
9. **Replanning is parameterised**: an interval in game time, zero for continuous, a wall-time budget per solve, and
   event triggers (a structure lost, the forecast changed, an item unplaceable, an attack beginning). The solve runs in
   a background process; the bot applies the plan on arrival, dropping what it already started. A new plan is never
   worse only if the old plan is a candidate, by a warm start from the shifted previous plan or by re-scoring it. A
   synchronous mode with a node limit is deterministic for tests and recordings. A hysteresis bonus for the previous
   plan's near term was part of this, required beside the old plan as a candidate, and was built as `plan_now`'s
   `previous_plan` and `hysteresis_bonus`. It is taken out (the owner, 2026-11-23: "do we actually really need the
   hysteresis bonus? Does it cost performance? Does it make the code more complicated?", and then: "Yes, remove it"): no
   game has shown it needed, an argument added later breaks no bot where one taken out does, and it comes back in phase
   3 if its games show plans flipping, from the commit before the one that took it out, bfff4b6. What was measured of it
   is in Open 16.
10. **No caps on production structures.** Their number is bounded by the economics; the physical bounds stay: what
    the bot lets a plan start of an item, `start_limits`, its expansions say, with no limit by default, two
    refineries a base, one add-on a barracks, one of each upgrade, supply 200, and room to build near a base once the
    map supplies it.
11. **Every input is visible and the bot's to change** (the owner, review of #239). What the game shows is a public
    `PlannerState`, which `Planner.read_state()` reads and `plan_now(state=...)` takes back changed, a base about to
    fall left out, say; it holds only what the game shows, never an assumption. What the bot assumes is an
    `EconomyModel` handed to each `plan_now`: what each worker at a field or a refinery brings in a second, a list from
    the first worker on, the MULEs' income and the walks; and `expected_losses`, the `expansions` to take next and
    `start_limits` beside it, the most a plan may start of a unit type or an upgrade, none for 0 (the owner, 2026-11-19,
    over `new_command_center_limit`, now one entry of it): a plan makes only what the reward values and what that needs,
    so the limits are for what the model adds itself, add-ons, the orbital command and expansions, and a bot that opts
    out by situation hands another mapping to that plan. The constructor keeps only how to solve: the grid, the limits
    and the windows; the limits have since moved to `plan_now` (Open 18). Workers stay pooled over every field and
    refinery (Open 10). The plan a new one keeps to and the bonus for it were `plan_now`'s `previous_plan` and
    `hysteresis_bonus` too (the owner, 2026-11-18, over the reward holding them, and over the planner keeping to its own
    last plan, an input the bot would not see): they say how plans follow one another, not what the bot wants, so a
    reward is built once and handed to every plan. Both are taken out (decision 9), and go there again if they come
    back.

## Measurements

| what | result |
|---|---|
| 7 min, 10 s intervals, 588 integers, integrated reward | usable plan in 1 s, proven within 5% in 4 s, 4% gap left at 60 s |
| same, terminal reward | 10 to 30 s for a sensible plan |
| 10 min, uniform 10 s, 840 integers | 24% gap after 10 s |
| 10 min, widening grid, integer to 1:30, 126 integers | proven optimal in 1.2 s |
| 10 min, 2 s near term, integer to 1:30, 630 integers | optimal in 4.2 s; 1 s intervals, 1260 integers, in 7.9 s |
| 10 min, doubling grid, 476 integers | optimal in 5.8 s |
| big structures whole to 10:00, +112 integers | 0.5% gap at 10 s, optimal at 25 s, same near-term plan |
| concave reward | a mix of types; 9% gap at 10 s instead of 0.5% |
| all-fluid LP | 10 ms, 3% above optimal, fractions of a command center over three intervals, no rounding feasible |
| Python matrix build | 18 to 150 ms |
| the planner's reference, starts held as running totals | optimal in 2.5 to 4.3 s, from 8.4 to 10.4 |
| replans from 3:00 and 6:00, times by the state's income, 245 to 265 integers from 419 | optimal in 2.1 to 5.2 s, from 4.2 to 18.2 |
| a wide reward, 38 items, upgrades' times by cost, 1,291 integers from 1,494 | optimal in 14 to 30 s, from 36 to 38 and a 2.1% gap at 40 s |
| the planner's reference on intervals of 34 steps doubling from 544, 57 intervals, 401 integers | optimal in 1.5 to 2.2 s, from 2.5 to 4.3 |
| replans and the wide reward on that grid | optimal in 1.8 to 3.6 s, from 2.1 to 5.2, and in 5.1 to 13.1 s, from 7 to 30 |

The gap is the solver's bound on how far the incumbent may be from optimal, relative to the whole objective; a
large one means a poor incumbent or a loose bound, and the plans were judged by their content. Objectives are not
comparable across grids, since each grid rounds differently; the simulator of phase 6 is the judge of a plan in
absolute terms.

## Design

A package `src/sc2nachos/extensions/planner/`, laid out as speed mining is: `__init__.py` exports `Planner` and the
reward's data types, and the rest is private modules. NachOS depends on numpy and scipy already, so HiGHS comes with
it. Everything reads the game through the public api, which `tests/test_extensions.py` holds every extension to, so
the package could move to one of its own unchanged.

```python
class Extensions:
    def __init__(self, api: Api[object]) -> None:
        self.speed_mining = SpeedMining(api)
        self.planner = Planner(api, grid=TimeGrid.doubling())  # phase 3 adds how it plans again
```

- `_model.py`: the items the race can make, read from `api.data`: cost, build time, supply used and provided,
  producers and their capacity, tech requirements, morphs and add-ons; the race's rules on top: what occupies a
  townhall (a Terran morph, a Zerg queen), the builder's interval, MULE income, chrono boost and warp-in later. The
  item set is pruned to what the reward names, their prerequisites, producers, supply, workers, expansions and
  refineries. Each unit type counts as one of its `equivalent_types` (#248): the one an order makes rather than one
  morphed from another, and of two, the one needing fewer techs, so a hellbat counts as a hellion (the owner: one unit
  to a planner); a rich refinery counts as the refinery its order makes.
- `_grid.py`: interval edges from segments. Each item's integrality window comes from its cost, or from the bot.
- `_state_planner.py`: `StatePlanner`, the planner without an api, which plans from a state handed to it; `Planner`
  hands it the state it reads.
- `_planner_state.py`: the state as plain values, `PlannerState`, read from the api when `plan_now` asks: resources,
  supply, the alive count of each type, each item in production with its time left, each structure an SCV builds and
  whether one walks there first, upgrades done and researching, and the fields, refineries and free geysers at the bot's
  bases. A bot may change it and hand it back.
- `_economy_model.py`: `EconomyModel`, what the bot assumes of its economy (decision 11), with defaults measured in
  game.
- `_reward.py`: the reward as data the matrix builder reads, and the extension's public interface: per-type weights or
  concave segments, coverage (effectiveness, enemy counts per interval, values), floors, the discount half-life and the
  terminal value. The bot builds it; the planner never guesses it.
- `_milp.py`: the matrix from model, grid, snapshot and reward; the solve with a time or node limit; the plan from
  the solution.
- `_build_plan.py`: the `BuildPlan`: items in order with predicted start times and the predicted resource and count
  curves, read as `planner.plan`.
- `_runner.py`: `plan_now()` synchronous, and the background mode: one process per `Planner`, since two apis in one
  process must coexist and NachOS keeps no module-level state; the interval, the triggers the bot raises, and
  re-anchoring a plan on arrival.

The planner orders nothing. It never touches a unit, and it holds nothing a `UnitDict` should, since a game state
holds plain values. It handles no event: it reads the game when `plan_now` asks.

In AvocaDOS, `Extensions` in `core/api.py` builds the planner, and a `PlanManager` extending `BotManager` takes
the reward from the build, asks for a plan every 10 seconds of game time, keeps the last one, sets the priorities of
the due items' objectives, and draws the plan in the debug overlay (phase 2, Open 25). A build order becomes a reward
with constraints: `cc_first` is a command center before any barracks and a worker-heavy discount, beside the
hand-written objectives it keeps for scouting. The triggers and the reward from the strategy come with phases 3 and 4.
AvocaDOS plays the planner from the release that carries it, 0.10.0.

## Working in NachOS

NachOS's `.claude/CLAUDE.md` and `AGENTS.md` apply to every phase there: one step at a time, a design change planned
with the owner before it is built, a branch off a fetched `origin/main`, a pushed commit frozen, measurements and the
run that proved them in the commit message and the PR body, and every pull request reviewed on GitHub before it is
called ready. A decision recorded in `.claude/plans/next-steps.md` stands until the owner reverses it, and the planner
goes in there as the work in progress. Its scope line, which lists build orders and economy management as not
NachOS's, is amended in the first PR, as "Open" records: a planner is a solver any bot hands its reward, and the
strategy stays the bot's. The quality bar is NachOS's from the first line, met with fewer, larger PRs per phase.

## Phases

1. **The extension, for Terran, synchronous**, in NachOS, built in phase 1's pull request, its exit's 3 seconds met
   since the grid was cut to a worker's build time (Open 7). Model from `api.data`, grid, reward, matrix, solve,
   plan, `plan_now()`. Tests on tiny instances with known optimal plans (the first depot at 8 seconds from 50
   minerals and twelve SCVs; one marine at a time from one barracks; the command center with the fifth SCV after
   uninterrupted SCVs), on the toy's cases as `tools/benchmark_planner.py`, and on made-up games through
   `sc2nachos.testing` for the snapshot. A section under "NachOS's own" in `docs/extensions.md`, this plan moved
   in, and `next-steps.md` pointing here. Exit: the toy's results reproduced from the game's data, and the
   reference configuration, doubling grid with the windows above, solved within 3 seconds on a developer machine.
2. **Playing it**, in AvocaDOS on 0.10.0, built as AvocaDOS #107 (Open 25). `PlanManager` driving objective
   priorities, the overlay, and a build `BuildOrderName.PLANNER` in `enabled_builds` with a static reward. Games
   against the built-in AI through `scripts/run.py`. Exit: it wins against VeryHard on the pool's maps as the current
   builds do, and plays a recorded game to the end without an error logged; both met on #107's branch. Then an
   AvocaDOS release, and `/sc2-match`. Then, still in AvocaDOS and before the hand-written builds go: an opening plan
   to each strategy, found ahead of a game and read from a file, a check for when to plan in game, and a reward that
   follows the game's state (Open 26), which overlaps phase 4.
3. **Replanning**, in NachOS. The background process, the interval and continuous mode, the triggers, a hysteresis bonus
   again if its games show plans flipping (decision 9), and the old plan kept as a candidate by re-scoring: its starts
   delayed until the new state can afford them, by the planner's own program through scipy, and the better of it and the
   new solve's plan kept. No highspy to start with (the owner, 2026-11-23, Open 2), which was to bring a warm start as
   an optional dependency, its wheel in AvocaDOS's ladder zip (`LOCKED_WHEELS` in `scripts/release_helper.py`). Exit:
   AvocaDOS's step time unchanged with planning on, and a release on the ladder.
4. **The reward from intel**, in AvocaDOS. Coverage from the unit profiles and the enemy's counts, a forecast from
   scouted tech, expected losses from what is under attack, floors from the threat. The composition
   optimizer's target as a progress term, or its objective as segments. Exit: the composition responds in scripted
   scenarios, and the ladder results do not fall.
5. **The other races**, in NachOS. Protoss: power and pylons, chrono boost, warp-in. Zerg: creep, larva as a flow
   per hatchery, injects, the consumed drone. Exit: the demo bot, or a made-up game of each race, plans without an
   error, and the docs say what each race's model holds.
6. **Later, if wanted.** An event-driven simulator that replays a plan or a recorded game's orders through the same
   income model, to validate the model against recordings, re-time a plan to the second, and serve a sequence-search
   solver for rewards the MILP cannot express. A compiled simulator is the one place compiled code would pay, and
   would be a package of its own.

## Open

Each point is as it stands. How each was reached, with every measurement, is in the commit messages of #239, and in this
file as it was at `807304c`.

1. **NachOS's scope line: settled** (the owner, 2026-11-07). The planner is in NachOS's own extensions, and
   `AGENTS.md`'s scope line says so: a solver any bot hands its objective is in scope, as pathfinding is a solver over
   the map, while the objective itself, strategy, build orders and economy rules, stays the bot's. A package of its own,
   `sc2nachos-planner`, was weighed and set aside: the model's coupling to the game data is tested in-tree, and the
   public-api test keeps a later split a day's work.
2. **highspy: not to start with** (the owner, 2026-11-23, who had it measured early, "should we really wait that long?",
   and to the recommendation: "Ok agreed"). Phase 3 starts on scipy alone: the old plan's starts delayed until the new
   state can afford them, scored by the planner's own program, and the better of it and the new solve's plan kept.
   Measured with highspy 1.16.0 beside scipy's HiGHS 1.12.0 on seven cases. The direct call is no faster, 29.4 s in all
   against 29.8. A start from the problem's own best plan still takes most of a solve to prove. A start helps a wide
   reward under a 1-second limit, and only from a plan the new state can afford, since HiGHS drops one it cannot. Where
   the old plan had to be delayed first (the owner: "Ok go on"), the warm start gave nothing that scoring it again does
   not. highspy is looked at again only if games show a need, and then for a solve stopped from outside and plans handed
   over as they are found, which scipy has not.
3. **The item set: a wide reward is not proven in 3 seconds, and is left so** (the owner, 2026-11-23: "Leave it as is").
   A reward on 13 army types and 8 upgrades brings 38 items and up to 1,251 whole variables, where the reference has 14
   and about 400. On today's planner over 5 minutes (`tools/benchmark_planner.py items`, twelve cases) it has a plan
   after 3 s in all twelve, 0.1 to 1.5% short of the best where not proven, and is proven in 2.4 to 3.7 s from a game's
   start and 7 to 22 s from mid-game. The time limit is the bot's, `SolveReport.gap` says how far a plan may be from the
   best, a reward on fewer types is proven sooner, and most of what a plan 1% short lacks is in the far term. Not built:
   pruning to what a plan can reach within its horizon, which phase 2's games may call for. An upgrade done or being
   researched stays an item, since leaving those out changed nothing that shows. Where no plan is found in time,
   `plan_now` returns `None` and `plan` stays the one before (the owner, 2026-11-19), where it raised.
4. **Build space.** A bound on structures per base from the map, as the one physical limit the model lacks;
   `api.placement` may answer it.
5. **Replanning defaults.** The interval and the budget are parameters; their defaults come out of phase 3's games, as
   does whether a hysteresis bonus is needed (decision 9).
6. **The discount against the solver.** A discount made a 7-minute solve faster and a 10-minute one slower; settle it on
   the real model.
7. **Phase 1's exit, the reference configuration solved within 3 seconds, is met**: proven optimal in 1.5 to 2.2 s over
   10 minutes since 2026-11-19, and in 1.4 to 2.5 s over the default 5. It took 8 to 10 s at first. Two changes got it
   there: each item's starts counted so far by each interval's end (2026-11-18, the owner: in #239, not a pull request
   of its own), the program's 87,024 coefficients becoming 14,417, and the grid cut to a worker's build time (decision
   2).
8. **The count-form cut holds only where an interval's starts are whole: confirmed** (the owner, 2026-11-23: "Yes
   confirm"). The toy applied it in fluid intervals too, where it is no valid cut: in 16-second intervals a barracks
   made a marine every 32 seconds, not every 17.86. Held to whole intervals, the toy's linear case was worth 6.4% more,
   with 7 barracks instead of 13.
9. **A build no interval divides is rounded to the grid either way.** A start sits on an interval's first second, so
   production chained on one producer starts a whole number of intervals apart. For workers the grid answers it
   (decision 2): an SCV starts every 272 steps, as in the game. For the rest, a build that runs into an interval by less
   than a share of it leaves the interval free: `Planner(max_ignored_overrun=...)`, a quarter by default (the owner,
   2026-11-20, to whom a marauder's 480 steps planned as 544 was plainly wrong, and who chose a parameter and the
   quarter over the nearest interval). A marauder is then planned every 476 steps, a siege tank every 714 for its 720,
   and a marine every 408 for its 400. Not to be built (the owner, 2026-11-19): starts queued behind the build ahead,
   worth some 0.07% on a grid where every chain is exact, for a count done by each item and interval. Interval lengths
   of each item's own were weighed and were no better.
10. **Workers per base: not built** (the owner, 2026-11-23: "I would really like to have workers per base, but I don't
    think we can afford it"). The planner pools workers over every field and gas building. A new base's fields count
    from `EconomyModel.new_base_walk_time` after its townhall is done, 8 seconds by default, and its first workers then
    pay `initial_harvest_delay` as any worker starting does (the owner, 2026-11-27: "OK I think I like option 2. But it
    should be a new parameter so it can be set to zero"). Until then a new base had no number of its own (the owner,
    2026-11-23: "SCVs should already be delayed by 3 seconds when they start to mine or change their assignment to the
    new base"), and the error left was estimated at 30 to 75 minerals an expansion; measured, a worker sent to a newly
    built natural lost 10.8 seconds of mining against 3 charged. Workers per base, with transfers, would roughly double
    the program's variables, estimated and not measured; a prototype outside the package is a few hours' work, and not
    made.
11. **What an item needs first is whole** (the owner, 2026-11-20, and 2026-11-21, who made it a fraction and named it,
    the planner to offer many arguments since nobody knows yet how it works best). `Planner(unlock_fraction=1.0)`, the
    default, adds a 0 or 1 for each needed tech and interval. Without it a hundredth of a factory unlocked a starport,
    and a bot that followed the plan never built the factory. With 0 the program is what it was. It costs 64 whole
    variables on the reference, proven in 2.3 to 4.4 s from 1.7 to 2.5 over 10 minutes, which the default 5 minutes make
    up for (Open 12). Open: a wide reward from mid-game, which a fraction above 0 leaves unproven in 3 s.
12. **`plan_now` plans over 5 minutes by default** (the owner, 2026-11-21), where every measurement before was over the
    toy's 10. Horizons of 4 to 6 minutes plan the next 30 seconds alike, within 0.7% of the best, and 3 minutes do not,
    up to 5.1% off. What a short horizon cannot see is what pays back late: over 5 minutes a reward on army units alone
    starts no command center, where over 10 it starts one at 0:49. The owner: the expansion is built if the bot adds it
    to the reward. 1 a second for each SCV beside that reward starts it at 0:49 over 5 minutes too.
13. **A plan says how its workers split, and moving one costs time** (the owner, 2026-11-22: "we definitely want to
    report this in the plan and we definitely want to have an interruption when reassigning a worker, before the new
    income kicks in. Something like 2 or 3s would be enough"). What followed from it, all the owner's, 2026-11-22 and
    2026-11-23:
    - **The split and the delay.** A `PlanInterval` holds its `miners` and `collectors`, and
      `EconomyModel.initial_harvest_delay`, 3 seconds by default, is how long a worker that starts to collect brings in
      nothing. The 3 seconds are assumed, not measured in game.
    - **Every start of mining pays too** ("I think workers immediately assigned to mining should pay too"): a new SCV's
      first walk to a field, and a worker moved between minerals and vespene. The solve is a tenth to a quarter slower
      in all, and a plan from a game's start worth 0.6 to 1.5% less.
    - **A builder back pays it too, out of its walk back** (the owner, 2026-11-27: "I am not sure I like the
      inconsistency between minerals and gas"). A builder back at the minerals had paid its walk back alone, and one
      back at a refinery its walk back and the delay as well. Each now walks back for its walk less the delay and pays
      the delay as it starts, at minerals or vespene alike, so that the two together are its walk back, and all of the
      delay where the walk is shorter. Gone with it are the variables and the row that let a builder start to mine for
      nothing: 45 variables and 45 rows on the default grid, the integers as they were. It solves as fast (the
      benchmark's `reference` and `replans` in 30.7 s before and 31.7 after, single runs), its plans are worth up to
      0.4% more, most likely from builders that go straight on to another build, which no longer pay the delay, and the
      example bot plays as well (42 of 126 games won against Cheater 3 after, 47 before, within the noise).
    - **A plan holds its intervals** ("Would it not be better to have a new class that represents all these values for a
      single bucket and then have a single tuple over objects of this class?"), each a `PlanInterval`. An interval was a
      bucket until he renamed it ("I don't really like the name").
    - **An interval runs from one moment to the next**: a `PlanMoment` holds what is expected at an edge of the grid,
      and one interval's end is the next one's start, the same object. Decided against, for now: an interval holding its
      items, since a bot carries a plan's items out in order.
    - **A plan can be held against the game later** ("I think we need some mechanism to evaluate where a plan was
      optimistic or pessimistic. And I mean not just for development, but even for the user, so they can tweak their
      parameters"): `BuildPlan.deviation_of(state)` returns a `PlanDeviation`, whose `collected`, `resources` and
      `units` say which of the economy, the bot and losses was off. `moment_at` reads what the model has within an
      interval, which jumps at the edges, not a straight line ("Didn't you say before that straight line interpolation
      is wrong for the plan?"). Left for phase 2: when each item started against when it was planned, and whether the
      planner keeps a history.
    - **A reward on units is a list of terms** ("ideally we only have one generic way to specify unit weights and
      provide helpers for simpler cases"). A `RewardTerm` counts groups of units and holds what their count is worth; a
      plain weight, a curve, a floor and a coverage were four spellings of it. It stays one class with helpers. A
      reward's parts stay mappings rather than functions, since the types a reward names are the items a plan weighs.
      Added to a term the same day, none at a cost in solve time that shows: `requirements`, upgrades it is worth
      nothing without, each of which a plan starts whole; `RewardTerm.combination`, the smallest count of several groups
      (asked for synergies "such as between Medivac and bio units"; the name his, and the groups in one list: "if they
      are symmetric, it's generally weird that one comes first and the other second"); `start` and `end` ("just having a
      start and end time on each reward item and then use multiple items to build the time dependence"); `time_factor`
      ("a `Callable[[GameTime], float]` to the RewardTerm, which returns a scaling factor for the entire curve for each
      point in time"); and `count_factor` ("let's add count_factor too").
    - **The stock left at the horizon is worth a little**: `Reward.resource_weight`, 0.0001 a mineral and a vespene by
      default. Income is then never worth nothing, so no worker stands idle in a plan's last intervals and no start of
      mining is counted that no worker makes. Open: the default suits weights around 1, and a reward of much smaller
      ones wants it smaller, which nothing checks.
14. **A start is paid from the stock at its interval's start and half the interval's income** (the owner, 2026-11-23:
    "Is this not too optimistic in the planner, that we can use resources that are yet to come in to already start the
    build time at the start of the interval?"). The half rounds a start to the nearer edge of the grid, and is
    `Planner(spendable_income_fraction=...)` ("Agreed to the Planner argument"), for a bot whose plans prove optimistic
    to lower. Measured against finer grids on the growing reward: in the first 24 seconds a half is at most 0.3%
    optimistic; after them the army at the horizon is within 0.3% from 0:00 and 6:00 and 4.7% too large from 3:00, where
    the long intervals are at fault more than the share. Some seconds of income in place of a share ("Maybe that would
    scale better across different interval lengths, or is the percentage the better approach?") scaled no better.
    `BuildPlan.moment_at` reads the stock below nothing where the model has it so ("Wouldn't it be more truthful however
    to just report the negative stock?", after "let's go with never below zero" the same day).
15. **Three exported names say what they are of** (the owner, 2026-11-23: "I agree with the three renames, I will review
    the other names with the rest of the pr"). `BuildPlan` was `Plan`, `PlannerState` was `GameState` and `EconomyModel`
    was `Economy`, and `Planner.game_state()` is `Planner.state()` ("Maybe it should be called `Planner.state()`?", and
    then: "Rename it"). A bot imports the classes bare and may have a game state or an economy of its own, and
    `test_nachos_names_no_extension` keeps every extension's exported name out of the core's source.
16. **The code review of 2026-11-23 left three points, all settled since** (the owner: "OK do the code review and
    afterwards I will do my review"). Fixed with it: an add-on of a type the plan does not make left its host free; a
    curve's piece with no count to end at was taken; the harvest delay charged no miner where the economy has no rate
    for a collector; `Reward.weighted` took a numpy number for a curve; and a state made by hand with a unit in
    production that is no item raised a `KeyError`. The three:
    - **A supply deficit was forgiven for the whole plan, and is held now** ("Yes, build it"). From 20 supply used of
      15, a plan started one depot and six marines, 26 supply against a cap of 23. A row in deficit now takes a whole
      variable for whether the shortfall is made up, and nothing more is used unless it is. A state with no deficit gets
      the program it had; one with a deficit up to 45 variables more, and a wide reward's proof 2 to 5 s longer.
    - **The hysteresis bonus was paid in shares, and is taken out** ("I don't think we can afford to make the planning
      more expensive just for the hysteresis bonus", and then: "Yes, remove it", decision 9). The third marine expected
      earned a third of the bonus for one started, and exact would have been a whole variable for each item of the
      previous plan. Plans do flip without it; whether that costs a game is phase 3's to find.
    - **Of the loss rates of two types that count as one, the highest is taken** ("The highest"), a hellion's and a
      hellbat's; `start_limits` takes the lowest. A negative rate stays refused ("Would there be anything fundamentally
      wrong with negative rates?"): the program solves with one, and its units multiply for nothing.
17. **A loss rate may change with the game time**, until the loss rates were taken out (Open 21) (the owner, 2026-11-23:
    "I would build the time dependent rate for sure. I'm not sure about the one-off losses: can these not also be
    modelled by a sharp peak in the time dependent rate?"). A rate stays the share of the units lost a second, which
    keeps a count linear in the plan's starts. A number of units a second would need a whole variable for each unit type
    and interval, and is left out. A rate is read at every game step of the plan rather than once an interval, so that a
    peak loses its share wherever it falls on the grid: a loss at once is a peak, with no argument of its own. A rate is
    a number or a `TimeDependent[float]` (#261, which came of his asking for `TimeSeries` here, 2026-11-24: "Should we
    not utilise this more, e.g. for the time dependent loss rate?"; and "B", over a function read a step at a time): a
    `TimeCurve`, a `TimeSeries` that covers the plan, or a function in a `TimeFunction`. A bare function is refused, by
    pyright and by a `TypeError` that names `TimeFunction`, and a recorded series that covers fewer steps than the plan
    raises its `IndexError`. A number gives the program it gave, to the last bit. A changing rate adds no variable and
    no row: the program takes 4.7 ms to build with no losses and 8.7 with three functions. A term's `time_factor` and
    `count_factor` stay functions of the game time, read once an interval.
18. **The owner's first round of review, 48 comments, 2026-11-25.** What a comment asked for and needed no decision of
    his was done as it asked; eight questions of design went to him one at a time; and ten threads were answered with no
    change and stay open on GitHub, each with a reply, for him to accept or object to.
    - **Done as asked:** renames; a `PlanItem`'s `duration` and `end`; plainer docstrings ("Your docstrings are
      completely incomprehensible!", on `PlanMoment.units`); two workers a field by default ("I think we only want to
      assign up to two SCVs per mineral field"); a gas building's third worker at about half of the first two, measured
      with `tools/sweep_gas.py` and held in the game-behavior page; `GridSegment`; a dataclass's checks in `_validate`,
      now a rule of the code style; the private constants one function reads written in that function ("I don't
      understand why we introduce module constants for such things"); and `GameTime(minutes=...)`.
    - **A plan's result** ("Maybe call it PlanResult or PlanOutput?", "why `objective` and not `reward` - which one is
      better?"): he chose "BuildPlan + SolveReport". The class keeps its name, what it is worth is its `reward`, and
      `gap`, `is_optimal` and `seconds` are a `SolveReport` it holds.
    - **Wall-clock times** ("Why not timedelta?"): he chose "Float seconds", as `HandlerTiming` has them.
    - **Upgrades in a moment** ("Why are units floats but upgrades a frozenset (i.e. integer)?"): he chose "Shares, in
      both". `PlanMoment.upgrades` maps an upgrade to the share of it done, and `PlanDeviation` gains them.
    - **The walk's name** ("I don't like the name. It needs to indicate that this is specifically for construction"): he
      chose `builder_walk_time`, over `construction_walk_time`, which I recommended.
    - **New bases** ("Actually we should let the user just pass a list of expansions to the planner, and then the
      planner can look up the number of mineral fields and geysers, right?", and to a default: "Yes, but required").
      `plan_now(expansions=...)` takes the expansions not built on yet, in the order the bot takes them, and with none a
      plan starts no command center. A townhall in production needs no entry (2026-11-26: "So not every townhall will be
      built as an expansion, so throwing an error could be a problem", and: "Yes replace the error"): the state holds
      what it brings, a worker build's `mineral_fields` and `geysers`, those of the expansion it stands at or is aimed
      at, and none anywhere else. Where a base brings more fields or more geysers than the one before it, a whole
      variable an interval holds the earlier taken whole first, up to 57 whole variables more and no slower that shows.
    - **A term's weights** ("I think we should name things after the concept that they hold, not how it's implemented"):
      he chose "WeightCurve class, field weights".
    - **A default half-life** ("I think we want to use some `half_life` by default, what do you think?"): he typed "3
      minutes", where I had offered 4, 2 and none.
    - **The long file** ("This file is quite long - can it be logically be broken down?"): he chose "Yes, four modules",
      every method moved as it is, 54 programs the same to the last bit before and after.
    - **The solve's limits** (2026-11-26: "Do you think we should allow the planner more time? E.g. 5 seconds instead of
      3? And should this be linked to the time at which we request a new plan?", and to moving them to the call: "Yes
      all 3"). `time_limit`, `node_limit` and `relative_gap` are `plan_now`'s. The default stays 3 seconds: a wide
      reward is 1.7, 1.1 and 0.6% short of the best after 3 s and 0, 1.1 and 0.6% after 5. Linking the limit to the time
      between plans waits for phase 3.
    - **What he would say of the rest** (2026-11-26: "can you go over this PR again and anticipate any other similar
      comments or suggestions I may have?", and to the eight I listed: "All of them"). Built: `Planner`'s and
      `plan_now`'s docstrings as a plain paragraph an argument; `PlanItem.product`; `Reward.resource_weight`;
      `WeightSegment`; one constructor, `RewardTerm.weighted`; neutral words in the state; `TimeGrid.edges` as
      `GameTime`s; and `ProductionItem`. It showed a fault already there: the default grid's edges, summed in seconds,
      fell a hair short of their game steps, and a plan's times are now put on a whole step where they are within a
      millionth of one.
    - **My own review of the round** (2026-11-26: "Ok do your review first"): ten findings, all in the round's own
      changes, all fixed. The ones that change what a bot sees: an expansion with a townhall on it, anyone's, is left
      out of `expansions`, and only its free geysers count; and a worker's second command center queued reads its second
      order.
    - **Answered with no change:** `deviation_of` stays on the plan; `read_planner_state` stays a function behind
      `Planner.state()`; `LinearProgram` stays private until a second user shows what it should offer; a lower bound
      than 100 starts an interval gained nothing that shows; the planner is Terran's alone for now; a `ProducerActivity`
      and a `UnitCompletion` are no `Progress`; `upgrade_completions` stays a mapping; what each field and geyser has
      left is left out, since the planner pools its workers; and `SECONDS_TOLERANCE` guards sums of floats, not game
      steps.
    - **The guide and this section made shorter** (2026-11-26: "We add a huge amount of documentation text in this pr.
      Can we check if we can make it more concise?", and to cutting both: "Guide and plan file"). The planner's guide is
      a page of its own, `docs/build-planner.md`, which says how to use it and leaves each argument to its docstring;
      this section keeps each decision, its date and his words.
    - **A plan as text** (2026-11-26, of what AvocaDOS will still need, to a printout and a helper for the items left:
      "Two the two smaller things first I think?"). `BuildPlan.to_string()` and `PlanItem.to_string()`, named as
      `GameTime`'s is. The helper for which items of a plan are still to do waits for his word: counting by the state is
      wrong where a unit died or a command center morphed, and a bot that ticks off what it starts needs none.
19. **Gurobi, optional, on its size-limited licence** (the owner, 2026-11-26: "I think we want to support gurobi via the
    free license, making use of highs pre and post solve abilities", "mostly contained to the LinearProgram class", and
    "We would only be running with a single thread"). `Planner(solver=Solver.GUROBI)`, behind `pip install
    sc2nachos[gurobi]`: HiGHS's presolve, Gurobi on one thread, HiGHS's postsolve. The licence counts the program as it
    is handed over, 2000 variables and 2000 rows at most; every benchmark program is over that as built, 2508 to 4471
    rows, and 13 of 14 fit after the presolve, 990 to 1998, the 10-minute `double90` grid's 2896 not. On those 13
    Gurobi proves the plan 5.6 times sooner in the median, 1.6 to 10.7. A program Gurobi refuses is solved by HiGHS
    within the time left, and `SolveReport.solver` says which. highspy comes in for this alone; Open 2 stands for
    HiGHS's own solve. Settled with the owner the same day, in #262:
    - **Always the presolve** ("OK agreed"), also for a program that fits as built: on 32 programs of 2 to 3 minutes
      that do, Gurobi alone was faster by 1.11 times in the median, 0.76 to 1.61. Worth building only with a licence of
      no limit, and measured then.
    - **An enum, not solver classes** ("OK agreed"): settings, when one is needed, as a dictionary of the solver's own
      parameters beside it, `plan_now`'s limits winning. The dispatch is a `match` that ends in `assert_never`.
    - **HiGHS's presolve is a class, `HighsPresolve`**, and Gurobi a function on a `MatrixForm`, presolved or not; the
      solver layer is a package of its own, `planner/_milp/`, the rest of the planner flat. From the second round:
      `HighsPresolve.run` presolves and its constructor stores; `_milp` lists what the planner takes in its
      `__init__`; and a conversion names both kinds, a rule of the code style now.
20. **The owner's second round of review, 87 comments, 2026-12-25** ("Address and fix everything that you agree with.
    Report the rest back to me with your thoughts."). Done as asked, with the names this file's earlier entries use
    for them:
    - **Names.** `Reward.weighted` is `Reward.from_unit_weights`, and `RewardTerm.weighted` and
      `RewardTerm.combination` are one `RewardTerm.from_units`, which takes a unit type, a mapping or a list of
      mappings ("I don't like the name `weighted`", "there is barely any justification to having to separate
      methods"); the `from_` is the code style's, and his `create` and `build` stay open to him.
      `WeightCurve.up_to(weight, count)` is `WeightCurve.constant(weight, end_count=count)`. `Planner.state()` is
      `read_state()`, `BuildPlan.deviation_of` is `measure_deviation`, `collected` is `collected_resources`,
      `NewBase` is `PlannedExpansion`, `ProducerActivity.producer` is `producer_type`, a `WorkerBuild`'s fields and
      geysers end in `_added`, a `GridSegment`'s `interval_length` is `interval_duration`, and in the solver package
      `Solution` is `SolverResult`, `constrain` is `add_constraints`, `RowExpression.add` is `add_coefficients`.
    - **MULEs as a share of the energy** ("more natural to express mule income as a ratio of how much is used for
      mules (vs scans or saved)"): `EconomyModel.mule_energy_fraction`, 0 to 1, in place of
      `mule_minerals_per_orbital_second`, which is now read from it. Its default stays 1.0, all of it, which changes
      no plan; his "The default should maybe be `0.5`" was open, since it changes every plan with an orbital command,
      and is settled: the owner, 2026-12-26, asked whether to keep 1.0 or change it to 0.5 once 0.5 was modelled as
      MULEs called at their times, "Keep 1.0".
    - **The economy's helpers are its methods**: `minerals_mined_a_second` and `builder_walk_time_of`, whose default
      for a townhall is `new_base_walk_time` ("arguably they should agree"). Its measured rates are module constants.
    - **A `ProductionItem` holds a `Cost`** in place of four numbers ("Should we use a `Resources` or `Cost` class
      instead?").
    - **The solvers' arguments**: `Solver.HIGHS` the default of `LinearProgram.maximize`; `display` on both solvers;
      `threads` and `presolve_with_highs`, `True` by default, on Gurobi's ("I think presolving should be gated behind
      a boolean argument"). None is an argument of `Planner` yet. What takes over where Gurobi gives nothing is logged
      by the caller that decides it.
    - **`BuildPlan.units_at_horizon(min_count=0.05)`**, which `to_string` prints.
    - **A blank line after an `if` that returns early**, in the planner, its example bot and its benchmark, and a rule
      of the code style from here on; the rest of the library gets it as it is touched.
    - **The tests are a folder**, `tests/planner`, a file a test class.

    Not changed, each answered on its thread and his to decide:
    - **The loss rates** ("the planner could delay building units in order to reduce the (time proportional losses)").
      Measured from the game's start for marines alone, 5 minutes, proven with Gurobi: at 0, 0.005 and 0.02 of the
      marines lost a second, the first barracks starts at 0:30 in each, the marines started by 2:30 are 15, 15 and 15,
      by 4:00 42, 43 and 44, the barracks at 5:00 5.9, 6.3 and 6.5 and the SCVs 17.4, 17.5 and 17.8. So the pull is
      there and small: a marine alive pays a second at a time, and waiting gives that up. A list of losses at times
      needs a whole variable a loss, where a plan dodges by having none of the type alive at that time; a `TimeCurve`
      as the rate already makes a loss at a time, as a share.
    - **Inheritance in the program** (`PlanVariables`, `PlanConstraints`, `PlanProgram`: "Is inheritance a good fit
      here?", "This class has a lot of slots"): it is one class cut into three files. Composition, with the
      settings, the workers' variables and the stocks grouped, is offered as a change of its own.
    - **A term that requires unit types** ("or does that add code or variables?"): it can, by the mechanism upgrades
      use, for a whole variable an interval for each required type.
    - **`create_` names** (`create_doubling_grid`, `create_uniform_grid`, `create_constant`): the code style has a
      classmethod that builds a shape name the shape, as `Grid.zeros`; a rule for the whole library if he wants it.
    - **`GridSegment` as an `Interval` of the main library, `TimeGrid` as `PlanIntervals`, `on_a_whole_step` on
      `GameTime`, the HiGHS conversions on `MatrixForm`, `read_planner_state` on `PlannerState`, a class for a block
      with its coefficients, `scv_built`, `TerranModel.units`, `until` for `horizon`**: kept, each for the reason its
      thread gives.
21. **The owner's answers on the five threads he left open, 2026-12-25** ("I closed and replied to the threads. Can
    you action what I replied?"):
    - **No loss rates, and the units a bot expects to lose left out at the start** ("OK maybe we should just remove
      loss rates altogether, since I am not convinced about the usefulness. What we should probably support is for
      the user to somehow subtract a number of integer units at T0, e.g. in case they are certain to lose a barracks
      in the next 20 seconds, we should probably plan without it (but this needs to be a user call)"). Decisions 6 and
      17 are reversed: `plan_now(loss_rates=...)` and `_survival.py` are gone, a unit alive stays alive over a plan,
      and supply is never given back. `plan_now(expected_losses={UnitTypeId.BARRACKS: 1})` is the bot's call: the
      plan starts from the state without those units, each as the type it counts as, their supply given back, the cap
      at most what the units left provide, and no more workers collecting than SCVs are left. What such a unit is
      making stays, and so do the fields and gas buildings, which the state does not tie to a unit; a bot that loses
      a base changes the state it hands over. A negative number raises, and so do more than the state has alive. The
      name and the argument's place, on `plan_now` rather than a method of the state, are mine and open to him.
    - **Composition in the program** ("We should not use inheritance that way. This should be restructured using
      composition.", and to grouping the slots, "yes (see also below)"). `PlanInputs` holds what a plan is planned
      from, a field with a docstring for each of what were `PlanProgram`'s thirteen arguments. `PlanVariables` holds
      the inputs, the program and the variables, grouped as `ItemStarts`, `ResourceStocks` and `WorkerVariables`, in
      13 slots for 27, and what is counted from them is public. `BuilderWalks` holds the SCVs' walks. The constraints
      are functions over a `PlanVariables` in `_plan_constraints.py`, and the reward is in `_plan_reward.py`.
      `PlanProgram` makes the variables, adds the constraints, builds the reward, solves and reads the plan. The
      variables and rows are added in the order they were, and no benchmark plan changed.
    - **A term may require unit types** ("I think it could be useful, e.g. to reward helions extra if an armory exist.
      So yes let's add it."): `RewardTerm.required_unit_types` beside `required_upgrades`, which was `requirements`.
      The term is worth nothing until a finished unit of each required type is alive, each as the type it counts as,
      at a whole variable an interval for each, held at no more than the count alive. A required type is an item of
      the plan as a valued one is. They are two fields rather than one set of both for the next entry's reason.
    - **A unit type and an upgrade whose ids are the same number compare equal**, both being `IntEnum`s: a supply
      depot and Infernal Pre-Igniter are 19, a refinery and banshee cloak 20, a barracks' tech lab and ship weapons 2
      the same, 76 pairs in all, nine of them Terran's. In one set or as keys of one mapping they are one. Found while
      building the entry above, in `start_limits`: a limit of no supply depot also forbade Infernal Pre-Igniter. The
      program now keeps the limits of unit types and of upgrades apart, which mends a mapping that holds one of the
      two. A mapping written with both, `{SUPPLY_DEPOT: 0, BLUE_FLAME: 1}`, is one entry before the planner sees
      it, and `item.product == UnitTypeId.SUPPLY_DEPOT` is true of that research. Open to the owner: two arguments
      in place of `start_limits`, or ids of different enums that do not compare equal, in the core.
    - **Ids of different enums no longer compare equal** (the owner, 2026-12-26: "would there be a way to add a
      offset integer to update and unit enum values, so that they can sit in the same dict without conflicts?", built
      as #273 and merged). `start_limits` is one mapping in the program again, and one written with both of a pair,
      `{SUPPLY_DEPOT: 0, BLUE_FLAME: 1}`, is two entries, which the test of it now passes in.
      `RewardTerm.required_unit_types` and `required_upgrades` stay two fields: one set of both is possible now, and
      the owner's to ask for.
    - **MULEs in drops** ("would modelling discrete mule drops be difficult or cost additional variables? I don't
      think so right?"). It would cost no variable, and nothing is changed, because the game's own income from MULEs
      is steady: a MULE mines for 1440 steps, 64.3 seconds (in game, `units.md`), and the 50 energy for the next
      takes 63.5 seconds at 0.7875 a second (stated), so an orbital command that calls each as it can has one mining
      all but all the time, which is the model's rate from when the orbital command is done, since it is said to
      start with the energy for one. What the model does not have is the state's own: energy banked now, which is
      MULEs at once, and a MULE already mining with time left. Both would be constants of the first minute, read
      into `PlannerState`; offered, not built.
    - **MULEs are drops after all, where not every 50 energy calls one** (the owner, 2026-12-26: "the thing is for a
      relative value of 0.5 (which is somewhat realistic) the current approximation of a constant income over the life
      of the orbital is no longer accurate, I think?", and of a reserve: "in a real game the player would save some
      orbital energy (either absolute or relative) for scans"; then "Yes, as drops"). The steady income is the game's
      only at a fraction of 1: at 0.5 a MULE mines for 63.5 seconds and none for the next 63.5, so the steady rate is
      off by up to half a MULE, 112 minerals an orbital command. An orbital command done within the plan now calls
      its MULEs at times two numbers of `EconomyModel` set: `mule_energy_reserve`, the energy kept before the first,
      0 by default, and `mule_energy_fraction`, which spaces the ones after. A MULE's 225 minerals are counted evenly
      over the 63.5 seconds its energy takes to gain, so that at a fraction of 1 they are one stretch and the program
      is the one it was, bit for bit. It costs no variable: the share of each interval a MULE mines in is a
      coefficient of the orbital command's starts. An orbital command standing at the plan's start still mines at the
      average rate, since the state holds no energy; reading it, which also gives banked MULEs and a scan cast, is
      the next step, offered and not built. Measured before it was built, on the default grid: half the energy
      spent on MULEs costs 1.8% of the reward from the game's start over 5 minutes and 3.5% from 3:00, and over 10
      minutes from the start the plan at 0.5 builds no orbital command, which the model values for its MULEs alone.
    - **The reserve is whole scans over all orbital commands, the fraction a slower gain, and the energy is read**
      (the owner, 2026-12-26, of the entry above, which this replaces in part: "I think we need the energy read.
      separately, I think I would prefer to set a energy reserve globally (over all orbitals) instead of a separate
      reserve for each orbital. And ideally it should be in units of 50, such that having 25 at two separate orbitals
      does not count as one unit of 50 (it cannot be used to scan)"; then "maybe scanning should be modeled as a
      reduction in the energy generation rate. E.g. 0.5 means that the energy only generates half as fast [...] it
      might impact the time until the scan reservation is reached (which is probably realistic, since scans will be
      used even while a player is trying to reserve)"; then "Yes, build all three").
      - `EconomyModel.scans_kept`, a whole number, 0 by default, in place of `mule_energy_reserve`. Every orbital
        command has the energy of a MULE or a scan at times of its own, each a whole 50 on that orbital command; the
        first of those times over all of them, as many as `scans_kept`, keep a scan, and every other calls a MULE.
      - `mule_energy_fraction` is the share of 0.7875 energy a second that an orbital command gains for MULEs and
        kept scans, so a kept scan takes 127 seconds to gain at 0.5, not 63.5. Energy it already has counts in full.
        Without a scan kept the plans are those of the entry above.
      - `PlannerState.orbital_command_energies`, read by `read_state`: an orbital command that stands calls its MULEs
        from the energy it has, two at once from 100, none for 51 seconds from 10. `None`, for a state made by hand,
        takes each at 50, which is the steady income of before at a fraction of 1.
      - Which times keep a scan is known when the program is built wherever the state's orbital commands decide it. It
        takes variables only for the times an orbital command the plan starts could keep one before the state's have
        kept them all: the scans kept so far, and a whole 0 or 1 for whether all are kept, one of each a time.
      - Mine, open to him: the scans are kept before any MULE is called, the earliest energy first; a kept scan is
        never spent in the plan; an orbital command is not held to 200 energy; an orbital command expected lost takes
        the least energy with it.
    - **A MULE alive when the plan starts mines on** (the owner, 2026-12-26, asked "Yes, build it"). The energy read
      alone left it out: an orbital command that had just called a MULE read as 16 energy and nothing mining, where
      the steady income of before had covered it, so a replan with all the energy for MULEs counted about 110
      minerals too few an orbital command. `PlannerState.mule_times_left`, read by `read_state` from the timed life
      the game reports of this player's own MULEs (`units.md`), holds each one's; it mines for that time less the
      0.8 seconds a MULE lives past the 63.5 it is counted as mining, so that the next MULE follows without a pause.
      It is a constant of the program, whatever the economy's fraction says.
    - **Mineral fields run out** (the owner, 2026-12-26, of the model improvements I listed: "mineral fields running
      out", and of the proposal "Yes, build it"). A main has four fields of 1800 minerals and four of 900 (corpus,
      all seven games). `PlannerState.mineral_field_contents`, read by `read_state`, holds what each field has left,
      and a plan takes each field away once that is mined at the full rate of a field, two SCVs' 129 a minute by
      default, from the plan's start: 7 minutes for a full small field. No variable; `None`, for a state made by
      hand, never runs out, and so does a field the game reports no minerals of. Left out, mine and open to him: a
      field mined below full lasts longer; the fields of an expansion the plan takes never run out; a MULE does not
      empty a field faster. **Measured, it changes little**: on the default grid, each proven best, the reward
      moves by 0.00% to -0.08% for the replans at 3:00 and 6:00 over 5 and 10 minutes, with what two SCVs a field
      would have left by then, since their 16 fields leave room for every SCV once the main's small ones are gone;
      by -0.46% from the game's start over 10 minutes where the plan stays on one base; and by -0.01% where it
      expands. I had told him the income was overstated materially, which these plans do not show.
      Asked whether to push it or drop it for so small a gain, the owner, 2026-12-26: "Push it".
    - **The income model against two games, and no third worker a field** (2026-12-26, the owner: "Run the check
      against a real game"). The example bot, its army only defending, played PylonAIE_v4 against the very easy Zerg
      for 13 minutes twice, and each of its 39 plans was held against the game 20 seconds on (build 75689). Minerals
      collected, the game's against the plan's: -9% and -11% in the first 20 seconds, the SCVs walking to the
      fields; about -2% up to two SCVs a field, 0:20 to 5:00; +4% to +25%, mostly +9% to +11%, from 6:20 to 9:20,
      where 11 to 28 SCVs beyond two a field, which speed mining does not take, gathered on their own; -23% and
      -24% as a third base finished and 16 miners walked there at once; -5% to -10% from 10:00 with up to 11 bases
      and 11 MULEs, unexplained. Vespene within 2% over all plans. I offered to measure what a third SCV adds and
      make it a default; the owner: "it's almost never ideal to put a third worker on a mineral field, so I don't
      think we should model it". So the default stays two a field, as decided in the first review, and a bot that
      leaves more there mines more than its plan says.
22. **The owner's review of 2026-12-26**, nine comments. Six applied as asked: the economy's measured rates written
    out as numbers, its default tuple written out, and its MULE helpers its methods ("I feel like a broken record
    asking the exact same question again and again, but why are these not methods of `EconomyModel`?"); the helpers
    of `_plan_reward.py` named for what they return ("They are not descriptive at all");
    `PlannerState.without_expected_losses` ("should this be a method of `PlannerState`?"), public because an
    extension reads no private attribute off another object; and the helpers that take the model and plain values
    its methods, `add_ons_of`, `types_morphed_from`, `start_limits_by_counted_type`, with
    `WeightCurve.worth_a_second_of_count`. Three were choices, each asked of him with my recommendation, which he
    took each time:
    - **A discount of any shape** ("Can we allow more general discounting, without making the problem more
      complicated? E.g. for the offline initial build order optimization, I think it's reasonable to have 0 reward
      the first x minutes (or are increasing rewards not possible)?"; his choice: "Build Reward.time_factor").
      `Reward.time_factor`, a function of a game time that every second's worth is multiplied by, on top of the
      half-life, asked at each interval's end as a term's is. No variable and no constraint, and it may rise. From
      the game's start over 6 minutes with nothing counted before 4:00, a plan has 28.7 SCVs, 2 orbital commands
      and 98.8 marines at 6:00, against 17.4, 1 and 80.3 with no discount, each proven best in under 3 seconds.
    - **One `requirements`** ("technically these could now go into a single frozenset, `requirements`. But not sure
      if we should"; his choice: "Merge into requirements"). `RewardTerm.requirements` holds upgrades and unit
      types, as `start_limits` does, and `required_upgrades` and `required_unit_types` are properties of it. It
      reverses the two fields kept in decision 21.
    - **A `PlannerStateReader`** ("should such functions be methods of the `TerranModel`?", on the functions that
      read the api by the model; his choice: "New PlannerStateReader"). The model says what Terran can make and
      holds no api, so the nine functions are methods of a class that holds both, in `_planner_state_reader.py`.
      It reverses "`read_planner_state` stays a function" of the earlier reviews.
    - **`PlanReward` and `PlanConstraints`**. Every helper of `_plan_reward.py` and `_plan_constraints.py` took the
      `PlanVariables` first, which I pointed out and recommended making classes of, as `MuleIncome` is; the owner,
      2026-12-26: "Yes, make the two classes". Each holds the variables, and `PlanProgram` calls
      `PlanConstraints(variables).add_to_program()` and `PlanReward(variables).build_expression()`. It reverses
      "the constraints are functions over a `PlanVariables`" of decision 21. No benchmark program changed.
23. **The owner-style review of 2026-12-26** (`/owner-review 239`), 59 clear findings applied, the owner: "apply all
    the clear ones". Renames, docstrings and duplicates only, and no benchmark program changed:
    - **In the source**: a name says what it holds (`edge_seconds`, `interval_seconds`, `item_index_by_unit_type`,
      `unit_completion_seconds`, `resource_counts`, `host_type`), "per second" for "a second" and "fraction" for
      "share" in names, "worker" where `EconomyModel` says worker, "segment" for a curve's piece. `RowExpression`'s
      `summed` and `weighted_sums` are one `weighted_sum`, `SolverResult` and `WorkerTier` are keyword-only,
      `TerranModel._add_on_of` is a method, and `OwnUnit` asks `is_doing(AbilityId.BUILD_REACTOR)`.
    - **In the tests**: the helpers are named as `tests/support.py` names its own, `make_order` there replaces two
      copies, and `make_main_base_game`, `minerals_collected_by` and `_read_planned_expansions` replace what several
      tests wrote out. `test_the_last_segments_count_is_ignored` asserted nothing and now does.
    - **In the benchmark**: the constants one function reads are in it, the nine cases are a table, `windows` is the
      case `fluid-after`, and the starts by minute follow the horizon, where `--horizon 300` printed five empty
      columns.
    - **In the docs**: the guide's sample plans every 20 seconds by `min_interval`, where `api.step % 448` never fired
      on turns that miss a multiple of 448, and reads the workers from `plan.interval_at(api.time)`.
    - **Left for the owner**, 19 questions and 6 threads, the first three: nothing plans without an api, so
      `plan_now`'s body is written again in the tests and in the benchmark; the reader's and the economy's bare pairs
      and float seconds on public classes; and `ProductionItem.product`, which is never `None`.
    - **Read again by the session that built the planner**, which agreed with every change to the code and found five
      wordings to change, the owner: "Yes, fix them". `TimeGrid.doubling` says again why its interval is 34 steps,
      `PlanProgram` names where the facts its docstring gave up stand, and `PlanConstraints` holds the one that stood
      nowhere else, a state over its supply cap.
24. **The owner's answers to those 19 questions and 6 threads, 2026-12-26** ("Walk through them"), one at a time, all
    applied on #239:
    - **A planner without an api**: `StatePlanner`, public, holds the model of Terran and how a plan is laid out, and
      plans from a `PlannerState` handed to it. `Planner` reads the game and hands the state to one. The tests'
      `make_best_plan` and the benchmark call it, where each wrote `plan_now`'s body again, and `PlannedExpansion` is
      exported for it.
    - **Classes for bare pairs**: `MuleSchedule` and its `MiningWindow` take the MULE timing off `EconomyModel`, the
      reader's counts are an `OwnUnitCounts`, what an expansion brings is a `PlannedExpansion`, and the income is two
      methods. `_production_under_way` and `rate_tiers` stay tuples. `ProductionItem.product` is its field.
      `PlanProgram` builds the `MuleIncome` and hands it to the constraints, so the import goes one way.
    - **In the core, in this pull request** (the owner: "In this PR"): `Expansion.free_geysers`,
      `InProduction.position`, `Resources.ZERO`, `Supply.LIMIT` and `GameTime.to_whole`.
    - **Behavior**: a plan of no intervals is refused. A last segment's `end_count` ends the curve, where it was
      ignored, and `WeightCurve.constant(weight, end_count=n)` is one segment. A mineral field that reads 0 is no
      longer taken to never run out: of the corpus's 644,698 reports of a mineral field 602,468 read 0, all of them
      snapshots in the fog, and none of the 42,230 in sight (corpus), and the reader takes only the fields at the
      bot's own bases.
    - **API**: `PlanItem.kind`, a `ProductionKind`, which the example bot picks its command by;
      `Planner.has_production_not_shown`, the example's check, with counting such commands in the state left as a step
      to plan (next-steps.md); `solver_display`, `gurobi_threads` and `gurobi_presolve_with_highs` on both planners,
      the threads Gurobi's alone since SciPy's HiGHS takes no thread count; `max_ignored_overrun_fraction` for
      `max_ignored_overrun`.
    - **Names and returns**: four private methods and `_build_interval_weights` are named verb first.
      `RowExpression.add_coefficients`, `add_expression` and `PlanVariables.add_starts_to` return nothing, so a row
      is built in statements. The solvers' entry points are `MatrixForm`'s methods, and `_weights_to_weight_curve` a
      `WeightCurve` classmethod, by the rule that a helper is a method.
    - **Left as they are**, the owner's call on each: `half_life=None`; `interval_at` past the horizon, which stays
      `None`; `time_limit` and `SolveReport.seconds` in float seconds, since they are wall-clock time and no game time;
      `PlanMoment` beside `PlanDeviation`, and `BuildPlan`'s name; the `_milp` package's files.
    - **A new worker pays the initial harvest delay in a plan, though the game charges it none** (in game): kept (the
      owner: "I thought having new workers not pay the delay would add additional variables?"). It would: to tell a
      new worker from a moved one takes 135 continuous variables and 45 rows on the default grid. #268 measured the
      game collecting 4 and 21 minerals fewer than planned with the delay as it is. `initial_harvest_delay` says so.
    - **Tests and benchmark**: the reward-term tests and the state reader's tests are in files of their own, nine
      tests take one plan from a fixture, and `make_best_plan` has no `found_by`. The benchmark keeps `reference`,
      `replans` and `items`, on the planner's default walks of 8 seconds to a new base and 3 to any other structure,
      where they walked 25 and 6; its six toy cases are gone, the toy's results staying in "Measurements" above.
    - **The programs**: the round left all 42 programs of the benchmark's nine cases what they were at d71fab27,
      compared by a hash of each program's matrices, with the nine cases run on the changed planner before the six
      were removed.

25. **Phase 2 as the owner settled it, 2026-12-27**, and what its games showed (AvocaDOS #107):
    - **The planner build is an interim, to compare** (the owner: "To be clear, later on we want to they rid of all
      the existing curves etc. but I think you are suggesting the planner as a build only as an interim solution so
      can we can easily compare?"). `BuildOrderName.PLANNER` is one of the builds AvocaDOS draws, beside the
      hand-written ones, whose curves go once the planner covers what they do.
    - **Enabled, a plan every 10 seconds, the turn waiting up to 3, and no hybrid** (the owner: "You can enable it, it
      only goes onto the ladder once we make a release anyway. I think we can plan every 10 seconds and block for up
      to 3s. However, I think medivaca should also be done via the planner, rather than a hybrid"; then "Yes, build
      it"). The reward is the example bot's and a term for a medivac to each 8 supply of marines and marauders, so
      that factory, starport and medivacs are the plan's.
    - **How a plan is carried out.** Each standing objective's utility curve gives the plan's items of its type a
      priority once each is due, 5 seconds before its planned start, the earliest due the highest, so decision 8
      holds: an order, not a timetable. An item counts as started once its objective counts one more than when the
      plan was made, so the bot's own counts must hold what `PlannerState` holds: the games showed an SCV inside a
      refinery, an add-on going up, and a command not shown yet each missing from them, and the review of #107 a
      structure whose SCV left, which the plan takes as going up and no objective then resumed.
    - **The expansions offered are those the bot would build on.** With none offered a plan starts no command
      center, which the first four games played: three won, one lost to Terran at 8:02.
    - **Against VeryHard, six games on six of the pool's maps, two against each race**: the planner build won 6 of 6
      in 9:43 on average, `cc_first` 6 of 6 in 10:03, neither logging an error. A plan was found every time, 353 of
      353, 5 to 30 of a game's plans proven the best within the 3 seconds, and items started a median of -0.1 to
      0.2 s from their planned start, at most 8.6 s late.
    - **A step takes 13.5 to 16.1 ms on average with planning, where `cc_first` takes 4.5 to 5.3**: the 3 seconds a
      plan blocks, every 10 seconds of game time. Phase 3's background process is what takes it back.

26. **Opening plans, and when the hand-written builds go: the owner's direction, 2026-12-27**, after the planner
    build played AvocaDOS itself. Nothing of it is built in AvocaDOS yet.
    - **What the games against itself showed** (both sides #107's branch, the sides swapped by map, each side under a
      name of its own, no error logged, a plan found every time): against `cc_first` the planner build won 0 of 7, in
      11:23 to 14:23; against `plus_one_timing` 6 of 7. It starts one expansion, at about 2:20, and no third base in
      the two games read, where `cc_first` has three bases by 7:00 and five by 11:00. Why its plans stop at two bases
      is not looked into: the reward and the 5 minutes it plans are as they first were.
    - **What a plan cost there**: 1,018 plans over 13 games, all by HiGHS, 2.51 s on average and 3.0 s, the limit, at
      the median, 352 of them proven the best. A program had 1442 to 1577 variables, 422 to 631 of them whole, and
      2700 to 3068 rows (41 plans of one recorded game). A plan's report holds the size since 0.10.1 (#277), and
      AvocaDOS #107 logs it with each plan.
    - **A plan is saved to a file and read back** since 0.10.2 (#278): `to_file` and `from_file`, and `to_dict` and
      `from_dict` for a bot's own file, the names the owner chose ("rename them to to_dict / from_dict"). The file
      does not say what the plan was made from, since a plan does not know the build of the game its data came from.
    - **The direction** (the owner: "So I think each "strategy" will have a offline optimized starting plan (loaded
      from file). I don't know where best to store the tool or reward that was used to calculate it (it might be best
      stored on the strategy too). It will also have a check if we need to start with online planning. The reward for
      online planning should not be fixed but depend on the game state (e.g. on the enemy composition). I'm not sure
      we need the objective system at all anymore, since we are just following the plan? Also, I would be open to
      retire the current strategies in the same pr, we can run the comparison matches between two different versions
      of avocados (but happy to hear your view on this)").
    - **Settled: the hand-written strategies go only once the planner wins against them** (the owner: "After it
      wins", to "retired only after the planner beats `cc_first`, or in the same pull request"). Retiring `cc_first`
      before would make the bot on the ladder weaker, and two versions of AvocaDOS can play each other from two
      checkouts, so going later costs nothing.
    - **Settled: the objective system keeps what carries things out and loses what decides** (the owner: "Yes, keep
      that half", to "keep that half and lose only its curves, or be removed entirely"). The utility curves that say
      what to make and when go, and the plan starts its due items through the construction and production code as it
      is, which picks the SCV, the place and the trainer, and resumes a structure. The army's, scouting's, defense's
      and repair's objectives stay, since a plan knows nothing of them. #107's bugs came from translating a plan into
      the curves' priorities.
    - **Built in AvocaDOS #107, before the owner's review** ("Yes, rework first", then "Yes, build it"). Each turn
      the plan manager hands the objective manager the plan's items that are due and not started, as work in the
      plan's order, and before them each structure going up with no SCV. The objective manager hands each to
      `ConstructionHandler.build`, `ProductionHandler.train` or `ResearchHandler.research`, which take plain values;
      a handler answers `STARTED` once the command went out, which starts the item, and a worker only sent ahead
      does not. Nothing is inferred from an objective's count any more, and a unit lost is made again by the next
      plan.
    - **One priority for all of a plan's work** (the owner: "why do we still need the resource manager to reserve
      resources? I would think with a fixed plan where we cannot jump ahead, the reserving happens automatically?").
      It does, among the plan's own items: reservations are rebuilt each turn in the order items are handled, so the
      plan's order is all they need. One setting says where the plan stands against a repair, and two of the three
      are gone. The resource manager is still what counts what a turn has spent, and what the handlers the other
      builds share call; it shrinks once those builds go.
    - **Its games, no error logged and a plan found every time**: against the VeryHard computer 6 of 6 in 8:32 on
      average, where the curves won 6 of 6 in 9:43, a step taking 13.4 to 16.0 ms as before; against `cc_first` 0
      of 7 as before; against `plus_one_timing` 5 of 7 where it was 6 of 7, which seven games do not tell apart,
      the more so as these ran seven at once and 27% of their plans were proven the best where it was 35%. The
      plans take their expansion between 1:30 and 3:20 in the games of both versions.
    - **The owner-review skill on #107, before the owner's own review** (the owner: "Before I review myself, can you
      run the owner review skill from the nachos repo on this PR?"). An agent that had not seen the pull request
      raised 35 findings, applied in a sixth commit but one. The plan manager keeps the last plan's items not started
      in place of indexes, and reads the last plan from the planner; a handler answers `COMMANDED`, not `STARTED`;
      the four start limits did nothing and are gone; an expansion an SCV is ordered to build on is no longer offered
      to the planner; sending an SCV back to a structure is `ConstructionHandler.resume`, which the objective manager
      calls before the turn's items for the structures the plan manager names. After it 6 of 6 against the VeryHard
      computer, one game of 17:41 on Ultralove against Terran that three more plays did not repeat (9:27, 6:33, 8:30).
    - **Settled: a plan says which structures going up it still wants, explored before #107 is merged.** On sending
      an SCV back, the owner: "we don't want to resume construction unconditionally - if the current plans does not
      want/need that construction anymore, we should just cancel it. Thinking about it, this probably applies even to
      constructions with an SCV". Then, told it takes one whole variable to each structure going up: "I think we
      want to explore cancellations before 107. We want this for structures, given how few variables it takes, but
      let's already consider that we may want to support units being trained later on when we design this PR". No
      plan can say it today: the state reader counts every structure going up as one that arrives, one with no SCV
      after a walk (`WorkerBuild.builder_walks_there`), and each enters the program as constants: when it counts,
      when its builder is free, the supply, fields and geysers it brings. A game's plan has about 1,490 variables,
      450 of them whole, and 2,800 constraints, and one to three structures going up.
    - **Proposed for cancelling, which the owner answered "Yes, build it" (2026-12-27)**:
      - In the program, everything under way is kept or not, and what it brings is multiplied by that: 1 for what
        cannot be cancelled, a whole variable of 0 or 1 for what can. A structure not kept brings nothing, frees its
        builder at the plan's start and adds three quarters of its cost to the stock there, as the game refunds
        whatever the progress (`docs/reference/game-behavior/abilities-and-orders.md`, cancels and refunds). Written
        this way, a unit in training is later one more thing under way with a variable, its producer freed and all
        of its cost back.
      - `plan_now` and `StatePlanner.plan` take `cancellable_types`, the unit types a plan may cancel, none by
        default, which leaves the program as it is today.
      - `BuildPlan.cancellations` lists what the plan cancels, each with its type, its kind, the time it had left,
        what comes back and the NachOS id of its unit, which `WorkerBuild` gains for the purpose; a plan's file holds
        them.
      - A structure not begun, its SCV on the way, is left out at first: what the game has taken for it by then is
        not in the game-behavior pages.
      - To measure before AvocaDOS turns it on: the same states planned with and without, cold; and in games how
        often a plan cancels and how often the next starts the same again (Risks, churn), since under a third of a
        game's plans are proven the best.
    - **Built as #280**, merged on the owner's word (2026-12-28, "merge 280") and released as 0.10.3 ("Yes,
      release it"), with what differs from the proposal and what it found:
      - The variable is whether a structure is cancelled, not whether it is kept, so that every constant of the
        program stays what it is: with "kept", a state that already uses more than it has, more supply than cap or
        more builders than SCVs, would have pushed the plan to cancel. The price: such a state cannot cancel a depot
        unless the plan adds as much supply.
      - The refund comes back in the plan's first interval, not into the stock at its start, so the plan's first
        moment still reads the state's stock. A cancelled refinery's geyser is free again; a cancelled command
        center's expansion is free only for the next plan, since the bot hands over expansions without those being
        built on. `cancellable_types` takes one type or a collection.
      - Measured (`tools/benchmark_planner.py cancellations --time-limit 10`, sixteen solves, all proven): three
        whole variables more; 22.0 s without and 24.9 s with over the sixteen, one solve three times as long (2.05 to
        6.12 s); 0.7 to 1.0 % more reward. With nothing cancellable the program hashes as main's.
      - **A plan on army units alone cancels a command center going up**, as it takes no expansion either: at 6:00
        the benchmark's plan cancelled the armory, the factory and the command center. A bot on such a reward leaves
        `UnitTypeId.COMMAND_CENTER` out of the types it hands over, which the guide says. It is the same gap as the
        plans that stop at two bases.
      - A structure not begun stays left out, and the reason given above was wrong: the game-behavior pages do say
        what the game has taken for it, its whole cost, when the build order was given and not when the builder
        arrives (`abilities-and-orders.md`, builds and work lost; `sweep_orders`). So the state's stock is right for
        one, and the planner charges nothing more. The owner asked what cancelling one would cost, taking it as not
        paid for yet (2026-12-27); I first called the missing charge a bug on main and proposed a fix, which the owner
        asked for as its own pull request, and dropped it on reading those pages, with nothing built. Not measured:
        whether the cost comes back in full when the bot gives the SCV another order.
      - What the owner meant by not paid for (2026-12-27): "Any good bot will move command to the location before the
        resources are ready and then only give the build command once the worker arrived. This is the optimal way to
        play and what the planner should assume." The planner's own items already assume it: a structure is paid at
        its start, and its builder walks before. AvocaDOS plays so too, on main and in #107
        (`ConstructionHandler.build`: `fast_move` ahead, the build order within `construction_start_distance`), which
        I first misread as ordering directly. Such a structure is not in the state during the walk, so a new plan
        lists it again or drops it, and AvocaDOS then drops the planned construction: nothing to cancel in the
        planner. Only `examples/terran_planner_bot.py` orders the build directly, and the guide does not say how to
        carry a structure out.
      - A cancel worth less than the solve's gap is the solver's choice, since the cancelled variable has no weight
        of its own. I proposed a small weight against cancelling, to break the tie toward keeping; the owner
        (2026-12-28): "Leave as is". `BuildPlan`'s docstring says so.
      - The owner-review skill on #280 (2026-12-27, the owner: "Yes, run it"), 31 points, the agreed ones a third
        commit. Leaving `UnitTypeId.COMMAND_CENTER` alone out does not keep a command center, since the flying one
        counts as one: a bot hands over `UnitType.Structure.type_ids - UnitType.AnyCommandCenter.type_ids`. The
        refund's rounding up is now measured for structures going up (an engineering bay 94 of 125, a barracks 113 of
        150; `sweep_orders cancels-offered`). A cancelled structure's SCV walks back before it works. Left as they
        are, each the owner's choice: `UnitUnderWay` and not `UnitInProduction`, `PlanCancellation.kind`, ids and
        not a `UnitType` group, by type and not by structure, the refund in the planner's model and not the core, and
        a demo bot that does not cancel.
      - Measured in games (2026-12-28, AvocaDOS #107's seventh commit, every structure cancellable, six games
        against the VeryHard computer, all won, no error): 14 structures cancelled, none to four a game, and 11
        followed by a start of the same type within a minute. Each cancel's state was read back from the game's
        recording and solved to the proven best with and without cancelling:
        - 4 of the 14 were mistakes of a plan the 3 s limit cut off: the best plan for the state cancels nothing.
        - The other 10 are the best plan's, and gain 0.003 to 0.26 % of its reward. In all ten the bank held 8 to 78
          minerals. Six are loans: the plan cancels for minerals now and starts the same type again 3 to 30 s later,
          a supply depot with 1 s left cancelled and a depot started 3 s later.
        - None was what cancelling was built for, a structure the bot no longer wants. The reward is the same all
          game, so the planner itself had ordered each of them shortly before.
        - With a plan counting half the cost back in place of three quarters, 4 of the 14 states cancel; with a
          quarter, none (`ProductionItem.cancel_refund` patched for the solve).
        So with a reward that does not change, cancelling gives loans and noise.
      - **A penalty on a cancel, not a smaller refund** (the owner, 2026-12-28, to a proposal to turn cancelling off
        in AvocaDOS and later have a plan count less than the game's refund): "I think rather than turning it off, we
        should try to suppress mistake cancellation. Changing the refund amount isn't great, because then the model
        diverts from reality. Instead, can we add a cancellation penalty (per unit type), without introducing any new
        variables?" Built on his "Yes, build it" as #282 (open): `cancel_penalties` of `plan_now`, one number or a
        number for each unit type, 0 by default, the coefficient of each structure's cancel variable in what the
        solver makes the most of, and `BuildPlan.reward` given without it.
        - The 14 states solved to the proven best: 10 cancel with no penalty, 5 with 15, 2 with 25, none with 50.
        - Under the 3 s limit, six solves at once: all 14 cancel with no penalty, one with 50.
        - The same six games with 50 for every structure, AvocaDOS played against #282's branch: all won, 4 structures
          cancelled where 14 were, 3 followed by a start of the same type within a minute where 11 were. Three of the
          four are supply depots of plans the limit stopped 0.0 to 0.5 % from the best; the fourth an engineering bay
          with 11 s left, given up by a plan proven the best and not started again, not looked into.
        - Merged and released as 0.10.4 on the owner's word ("Yes, merge and release", 2026-12-28). AvocaDOS #107
          takes it in its eighth commit, with `config.plan_cancel_penalties` at 50.
      - **The penalty grows with the structure's cost, in AvocaDOS** (the owner, 2026-12-28): "I think the
        cancellation penalty should be proportional to the structures cost (plus a constant)." Asked whether as a new
        argument of `plan_now`, a number for each mineral and vespene of the cost, or in AvocaDOS through the mapping
        `cancel_penalties` takes: "I think we do it in avocados". So NachOS is unchanged. AvocaDOS #107's ninth commit
        hands the planner 25 and 0.3 for each mineral and vespene ordering the structure costs, 47.5 for a refinery
        and 145 for a command center.
        - The 14 states solved to the proven best: none cancels, as with 50. With 25 and 0.2, 10 and 0.3, or 0 and
          0.4, one does, the same refinery.
        - The same six games on 0.10.4: all won, 1 structure cancelled where 4 were with 50, a refinery of a plan the
          limit stopped 0.3 % from the best, started again 15 s later. Six games do not tell 1 from 4.
        - The ten measured loans did not gain more for a costlier structure: the refinery gained the most, the
          barracks the least. The share of the cost is there for costly structures and for a reward that follows the
          game's state.
      - **A plan that cancels starts none of the type for a while: on main (#284), and not shown to help**
        (2026-12-28). The owner asked whether a rebuild is the cancelling plan's or the next one's. Of the 11
        structures the six games cancelled and started again within a minute, 8 were started again by the plan that
        cancelled them, whole or in fractions, and 3 by a later plan alone; plans being 10 s apart, a later plan
        gave the command for all but one. Asked how a rule against it would be built, and then: "Yes, build it".
        `cancel_restart_delay` of `plan_now` is one row to each cancellable structure and no variable: the starts of
        its type by the last interval that starts within the delay are at most their bound if it is kept, none if
        cancelled.
        - The 14 states solved to the proven best, no penalty: 10 cancel with no delay, 6 with 30 s, 5 with 60 s, the
          solve time unchanged.
        - Under the 3 s limit with AvocaDOS's penalty: 1 cancels with no delay, 2 with 30 s, 2 with 60 s. The rule
          takes the rebuild out of a plan, not the cancel of a plan the limit cuts off, and such a plan is the worse
          for a long delay: a supply depot cancelled with no depot for 61 s, 8.0 % from the best.
        - The same six games with the penalty and 30 s: all won, 1 structure cancelled and started again, as with
          the penalty alone.
        - Merged on the owner's word, against a recommendation to close it for want of a measured benefit: "I think
          we merge it. As you say, it's off by default" (2026-12-28). It is in no release yet, and AvocaDOS #107 does
          not use it.
    - **Plans are solved by Gurobi in AvocaDOS, locally and on the ladder** (the owner, 2026-12-28: "I also thing we
      should use gurobi, both locally and on the ladder"). Built in #107: a setting, Gurobi on one thread by default,
      the planner made with HiGHS where Gurobi cannot start, and the ladder zip ships gurobipy and highspy, 18.1 MB
      with them. The same six games, a plan's limit 3 s: 334 plans, every one solved by Gurobi and none too large for
      its license, 292 proven the best, 87 %, where HiGHS proved 98 of 320, 31 %; a plan took 0.45 to 1.01 s at the
      median by game where it took 3.02 s. Whether a ladder bot is the "non-production, non-commercial use" Gurobi
      gives that license for is the owner's call, and no game was played on the ladder with it.
    - **The opening plan is built in #107, a file to the build, made by the game that finds none** (the owner,
      2026-12-28: "I think we should already add the offline optimized starting plans in 107", and "I would suggest
      that we don't have a separate script, but the optimization is just performed in the moment that the file is
      not missing"). It needed nothing new of NachOS: `StatePlanner` with a `fluid_after` of the horizon, and
      `to_dict` and `from_dict`.
      - **How long an opening can be**, for AvocaDOS's reward from the game's start on the default grid, every item
        whole: 5 minutes, 86 items, is proven the best in 4.8 s by Gurobi on four threads, 12.2 s on one, and 68 s
        by HiGHS. 7, 8 and 10 minutes are within 0.28, 0.40 and 0.22 % of the best after 10 minutes of Gurobi, and 7
        minutes within 2.0 % of HiGHS. A plan of 7 minutes whole for 5 is proven in 75 s by Gurobi. Whole items cost
        3.6 % of the reward over 5 minutes.
      - **The grid is what limits an opening plan, not the solver.** On the default grid an interval is 12 s long
        from 1:37 and 24 s from 3:14, and a plan lists an item at the start of its interval and starts it anywhere
        in it. A grid of 6 s all through is 2.7 % from the best after 10 minutes, one of 4 s 6.4 %, both by HiGHS,
        the license of Gurobi refusing them. Planning in game hides this, each plan's fine intervals being the next
        seconds.
      - **A plan of 10 minutes takes a third base**, two command centers, which none of 5 minutes does: the horizon
        is why the build stops at two bases.
      - **What AvocaDOS does**: the file holds the plan with the reward and the settings it was made from, and a game
        that finds none made from those makes it as it starts, 11.3 s with Gurobi, and writes it. The NachOS that
        made it is recorded and not compared, since a game against a NachOS checkout would write the committed file
        anew each time. The build plays by the plan to 4:00, or until an item is not started 20 s after the interval
        it is planned in, and plans every 10 s from then on. A test fails while the committed file is not the one
        the build would make.
      - **Its games**, the same six, Gurobi on one thread: all won, in 7:38 on average where it was 9:10 with no
        opening plan, which six games do not tell apart for sure; all six played by the plan to 4:00, and no error
        was logged. Not played: with the plan ending at 3:00.
      - **Against the hand-written builds**, both sides #107, the sides swapped by map, seven maps each: 2 of 7
        against `cc_first`, where it was 0 of 7, and 7 of 7 against `plus_one_timing`, where it was 5 of 7. All 14
        played by the opening plan to 4:00 with no error logged; of 722 plans 688 were proven the best, every one
        solved by Gurobi, in games of up to 17:27. The games do not say how much is the opening plan and how much
        Gurobi. The hand-written strategies stay: `cc_first` still wins 5 of 7.
      - **An opening plan gets a grid of its own, fine at the start, and earliest starts make that affordable.**
        The owner, 2026-12-28: "I think for the opening plan we need to use a separate time grid, that is finer for
        longer", and of a grid of 6 s to 4:03: "when it comes to actually optimizing the starting build, we can afford
        to spend an hour or even a few hours on it. I think it's important to have 3s intervals in the beginning
        though. can we make the planning cheaper in other ways? E.g. is it possible to ignore unit types or upgrades
        prior to a certain time (e.g. ignore stim prior to minute x)?" Of an argument for that: "Yes, build it". It
        is `earliest_starts` of `plan_now` and `StatePlanner.plan`, #286: the game time before which a plan starts
        none of a type, which adds no variable and no row. `latest_starts`, the time after which a plan starts none,
        is in #286 too, for what a bot stops making: "while we are at it, should we not also add a latest_start
        option? For example if a user does not want to build a certain unit after some time", and of the proposal:
        "Yes, add it". A plan may still start one in the interval its latest start lies in, and no solve was timed
        with one. #286 is merged and released as 0.10.5 on the owner's word ("Yes, merge it", "Yes, release it").
        - **Finer grids, with no earliest start**, AvocaDOS's reward over 5 minutes, every item whole, Gurobi on one
          thread, 5 minutes for each solve: 6 s to 4:03 then 12 s, 45 intervals, is proven the best in 228 s, in 112 s
          on four threads and 41 s on eight; 3 s to 1:00 before that, 55 intervals, and 3 s to 2:00, 65 intervals,
          are refused by Gurobi's license, 2,001 and 2,376 rows after presolve, and HiGHS ends 2.5 and 4.4 % from the
          best.
        - **With earliest starts**, the same, Gurobi on four threads, 10 minutes: times that say only what the tech
          chain allows change nothing, the presolve finding those itself, the two grids of 3 s staying refused and
          HiGHS ending 1.9 and 2.9 % from the best. Times set by judgment, Stimpack from 1:40, the factory from 2:30,
          the starport from 3:20, the medivac from 4:00 and a dozen more, bring both under the license: 3 s to 1:00 is
          proven the best in 221 s and 3 s to 2:00 in 145 s. Stimpack starts at its 1:40 in both, so that time was set
          too late: a plan that starts something at its earliest start is the sign to look for.
        - **The plans of 3 s take no expansion** in their 5 minutes, one base with three barracks and 36 SCVs, where
          that of 6 s builds a command center at 0:48, their rewards within 1 % of each other. Over 5 minutes an
          expansion barely pays, so an opening is to be solved over a longer horizon than it is played for. Not looked
          into: whether the grid or the times set by judgment tip it.
        - **Hours of HiGHS do not stand in for the license.** After an hour on one thread HiGHS is 1.0 % from the
          best on the 5-minute plan of 3 s to 2:00 with no earliest start, at the reward Gurobi proves the best with
          them, so those times cut nothing off there, and 0.7 % on an 8-minute plan the license refuses.
        - **The horizon and the expansions decide the opening, not the grid** (the owner: "Yes, measure it"). On a
          grid of 3 s to 1:00, 6 s to 3:02, 12 s to 4:03 and 24 s after, items whole for 4 minutes, Gurobi on four
          threads, with earliest starts loosened until no plan starts anything at one: 5 minutes takes no
          expansion, three barracks from 0:36 (183 s); 6 minutes a command center at 0:57 and a barracks at 1:06
          (32 s); 7 and 8 minutes with two expansions build two command centers, 0:54 and 1:18, before the first
          barracks at 1:37 (10 and 15 s); 8 minutes with one expansion opens barracks 0:45, command center 1:12
          (157 s). The planner knows of no enemy, so a longer horizon is a greedier opening. For 8 minutes the
          license takes a grid of 3 s only where it coarsens from 3:02 on.
        - **No reward before 2:00**, the owner's: "I would also suggest setting the reward factor to 0.0 for the first
          2 minutes, if we don't do this already. What half time are we using btw?" The half-life is NachOS's
          default of 3 minutes, which AvocaDOS does not set, and nothing zeroed the first minutes. `Reward.time_factor`
          does it with no change to NachOS, and it changed none of four openings it was tried on: before 2:00 the
          reward is SCVs, which every plan trains without a pause anyway. It is in the build's reward all the same.
        - **Built in AvocaDOS #107** (its thirteenth commit, on the owner's "Yes, build it" of one expansion and no
          reward before 2:00): the opening plan on 3 s to 1:31, 6 s to 3:02, 12 s to 4:03 and 24 s after, 8 minutes,
          whole to 4:00, one expansion, twelve earliest starts, on NachOS 0.10.5. Proven the best in 261 s on four
          threads, 1,842 rows after presolve. It opens command center 0:54, barracks 1:03, Stimpack 2:19, where the
          plan it replaces opened barracks 0:42, command center 1:12, and a grid of 3 s to 1:00 with the same
          settings barracks 0:45, command center 1:12: which of two openings worth nearly the same a plan takes
          turns on the grid.
        - **A plan held back does not always start at its earliest start**: a barracks held to 0:45 started at 0:48,
          the interval after the first it might, worth the same. So AvocaDOS takes a first start within 10 seconds
          of the time for the sign that the time is set too late.
        - **Its games**: the six against the VeryHard computer all won, in 8:45 on average where it was 7:38; 0 of 7
          against `cc_first`, where it was 2 of 7, and 7 of 7 against `plus_one_timing`, where it was 7 of 7. No
          error in 20 games, 878 of 894 plans proven, none by HiGHS. Four games left the plan at 3:16, each for the
          reactor planned at 2:50 not started 20 s after its interval. Seven games do not tell 0 of 7 from 2 of 7,
          but the finer grid has not made the build better against `cc_first`.
        - **Why the reactor was not started** (the owner: "Yes, look into it"): vespene came 8 to 10 s later than the
          plan has it, in all twenty games, since a plan counts a collector's vespene from the start of its interval
          and the bot sent the worker only then; and the marine planned after the reactor took the one barracks with
          no add-on, since an item that could not start held back only its own product. The owner, 2026-12-28: "I
          agree with these two fixes but let's not run quite as many games at the moment. There are more changes I
          would like to make and running so many games slows us down". Built as #107's fourteenth commit: workers
          are sent to collect 5 s ahead of the plan, and an add-on that waits keeps its barracks. In four games, the
          pairings that left the plan, all play it to 4:00, and the first reactor starts 3 to 7 s late where it was
          10 to 13 s. Vespene is still about 5 s behind, concussive shells 12 to 16 s, and the second refinery
          starts 4 to 5 s late as before. **A handful of games a change, not twenty**, until the owner says
          otherwise.
        - **The reward, the owner's, 2026-12-28**: "I think we should make some changes to the reward. I don't see
          the point of the army time factor, so I would remove it. I think orbitals need to give reward, but should
          only use 75% of their energies for mules. Worker reward should probably have at least one kink: e.g. 1.0
          until 60 and 0.5 until 80 workers. Maybe combatshield and marauder slow can also get a reward that scales
          with their respective units, similar as we have for stimpack", and "Yes, build it" of: no army time
          factor; an SCV 1.0 up to 60 and 0.5 to 80; an orbital command 1.0, about what the MULEs of a quarter of
          its energy would mine; plans on `EconomyModel(mule_energy_fraction=0.75)`, the bot's MULEs unchanged;
          Combat Shield 0.15 a marine up to 60 and Concussive Shells 0.2 a marauder up to 20, their flat weights
          gone, Stimpack as it was. All in AvocaDOS, #107's fifteenth commit, with no change to NachOS.
        - **Its opening plan** is proven in 292 s, 1,934 rows after presolve, 66 under the license's limit: command
          center 0:48, three barracks by 1:43, Stimpack 2:07, reactor 2:25, orbital commands 2:56 and 3:26. Six
          games: 3 of 3 against the computer, 0 of 2 against `cc_first`, 1 of 1 against `plus_one_timing`, no error.
        - **A plan starts an add-on on a barracks that is busy.** The reactor at 2:25 started 9 to 21 s late in five
          of the six games, and the sixth left the plan for it. Two barracks stand then, one with a tech lab and
          free, one with no add-on and training the marine of 2:19. `_constrain_producer_time` counts the seconds
          all barracks can make and `_constrain_add_ons_and_morphs` one add-on a host: nothing says the host with
          no add-on is the one that is free.
        - **Decided: the planner tells a host with an add-on from one with none**, for a time that is an argument.
          The owner, 2026-12-28: "Yes, propose a fix"; of two kinds of barracks, "It sounds what you are suggesting
          is the correct fix, but I am a bit worried about the additional variables. Will this be a configurable
          change?"; and "Yes, build it" of `add_on_hosts_apart_for`, zero for the planner as it was and the whole
          plan by default. Built in NachOS as #287, merged as c4ff938 and released as 0.10.6 on the owner's word
          ("Merge and release"):
          - Each unit a host trains without a tech lab has a variable an interval for its starts at a host with
            none. Two rules replace the one for all hosts: the hosts with none hold those starts and the add-ons
            going up, the hosts with one a unit a tech lab and two a reactor. The rule for all hosts stays where
            the state has more add-ons than hosts.
          - `PlanItem.producer_has_add_on` says which host the plan means, and `ProducerActivity` has a field of
            that name with no default.
          - With zero the program is main's bit for bit. AvocaDOS's opening plan is 1,967 rows after presolve with
            hosts apart for 4 minutes and 1,983 throughout, against 1,934 together and the license's 2,000; a
            version with a third row an interval came to 2,004 and was refused.
          - That plan, apart for 4 minutes: proven in 329 s, reward 11775.0 against 11783.9, reactors at 2:19 and
            2:50, each on a barracks that trains nothing.
          - Left open: it does not tell a tech lab from a reactor.
          - **AvocaDOS took it**, on the owner's "Yes, do it", as #107's sixteenth and seventeenth commits: the pin
            at 0.10.6, in-game plans telling hosts apart for 2 minutes and the opening plan for its 4, each unit
            trained at the host its item says, and the opening plan made again (327 s, 1,967 rows, reward 11775.0).
            Six games: 3 of 3 against the computer, 0 of 2 against `cc_first`, 1 of 1 against `plus_one_timing`,
            no error, 204 of 225 plans proven, none refused by the license. The first reactor started at 2:23 to
            2:32 where it started at 2:34 to 2:46, the second at 2:52 to 2:59 where it was planned at 3:14.
          - **Marauders still start late**, 20 to 26 s in three of the six games, and Ley Lines left the opening
            plan at 3:16 for one: a marine whose item says a barracks with an add-on takes the tech lab while the
            reactor is full.
          - **The bot keeps the tech lab for a marauder that is due**, on the owner's "Yes, build it"
            (2026-12-28) to that proposal over telling a tech lab from a reactor in NachOS, which would add rows
            to an opening plan 33 under the license's limit. #107's eighteenth commit: a plan unit that is due
            and needs a tech lab keeps a free structure with one from a unit that needs none. The same six
            games: 4 of 6 as before, and in the five that played the opening plan to 4:00 no marauder more than
            18.8 s late, the latest item of a game 9.3 to 18.8 s where it was 11.2 to 23.4 s.
          - **Found in those games, not fixed**: the game dropped a tech lab's command two steps after it went
            out (Persephone, 1:54), the plan had the item as started, and the build left the opening plan at
            2:33. A plan made in game recovers by its next plan; the opening plan never makes the item again.
          - **Why the game dropped it**, looked into on the owner's "should we maybe first understand why the
            command was dropped?" (2026-12-28). Measured in game on build 75689 with scratch scripts, not yet a
            sweep, and not yet in `docs/reference/game-behavior/`:
              - An add-on's command is answered `Success`, raises no action error and gives no order while an
                **enemy** unit stands on the add-on's 2x2 site. An own or a neutral unit there does not block,
                nor does an enemy unit 0.5 outside the footprint. The placement query for the add-on at the site
                answers `CantLandLocationInvalid` then, and also for an enemy unit just beside it.
              - **It sticks**: the same structure then drops every later command for the same kind of add-on,
                with the site clear: at once, after a refused stop or cancel, after 400 steps, after a marine
                trained and cancelled. 80 in a row in a recorded `cc_first` game. A command for the other kind
                of add-on is taken, and once that is cancelled the first kind is taken again.
              - Under the `control_enemy` cheat the game reports `CantBuildLocationInvalid` and nothing sticks.
              - Own units, on the owner's "what if we place an own unit to block and keep commanding it to
                stay on that spot": an idle marine, and one ordered back onto the site every step, are pushed
                aside and the add-on is built. A marine or an SCV on hold position stays: the command is dropped
                with a `CantBuildLocationInvalid` action error, and nothing sticks. A sieged tank, a burrowed
                widow mine and a supply depot there do as an enemy unit does: no error, and the kind sticks.
                So it is what the game cannot push aside that sticks, and what it reports no error for.
              - The repeats do reach the game, on the owner's "are we not just dropping the command in NachOS or
                in the bot": the record of the Torches game holds 182 reactor commands to the one barracks, each
                answered `Success`, and the experiments send raw requests.
              - Lifting off and landing does not clear it, on the owner's "does lifting and landing the
                barracks fix it?": not on the same spot, for a tech lab or for a reactor, nor 22 away, where the
                site is another. The kind sticks to the structure, not to the site.
              - Not tried: a factory or starport, longer than 400 steps.
          - **Handing the item out again is built but not committed**, on the owner's "Yes, build it", and is
            not enough alone: in its six games (4 of 6 as before) a probe stood on the reactor's site on
            Torches at 2:24, and the item was due again 181 times, every command dropped. Proposed to the owner
            instead: hold an add-on's command while an enemy unit is on its site, and pass over a structure
            for the kind of add-on it dropped. Taken out again, since the owner chose the hold alone.
          - **The hold is built**, AvocaDOS #107's nineteenth and twentieth commits, on the owner's "Let's only
            do the first part, block the command if the add-on location is blocked" (2026-12-29). A structure is
            passed over for an add-on while an enemy unit on the ground, or an own unit that cannot move, is
            within half a tile of touching the add-on's site; the add-on keeps its barracks free of marines
            meanwhile. Six games, 4 of 6 as before, all six played the opening plan to 4:00, no enemy unit near
            a site before then in any.
          - **What the game does is a sweep now**, `sweep_orders.py add-on-site-held`, with the findings in the
            game-behavior pages (#288), and it found what the scratch runs had missed:
              - The drop is of the command given **with no point**. Aimed at the structure's own position the
                same command is never dropped in silence: taken on a free site, refused with
                `CantBuildLocationInvalid` on a held one with nothing lasting, and taken by a structure that
                dropped it with no point. Barracks, factory and starport, both add-ons, 6 of 6 each.
              - An own unit holding position holds the site too, in silence and for good: the scratch run that
                saw an error there had asked for no observation since the hold, which changes the answer.
              - A drone holds the site up to 1.22 from its center, an infestor up to 1.40.
          - **NachOS aims an add-on given no target at its structure's own position**, built on #288, merged
            as 1bbbff2 and released as 0.10.7 on the owner's word ("Yes, merge it and make a release",
            2026-12-29). The owner, 2026-12-29, asked whether to do it in NachOS for every bot or in
            AvocaDOS alone: "Yes we should prevent this from happening in NachOS". It is done where commands
            become actions, so `build` and `command` both get it and the `Command` keeps no target. Before
            building, the sweep tried the aimed command with every unit on the site it had tried with no point:
            what holds the site gets an error and nothing lasts, and the player's own idle units still let it
            build. A test in the game fails without the change. AvocaDOS #107 pins 0.10.7 since its
            twenty-first commit, with no change to its code; its hold stays, since an add-on the game gives up
            still counts its plan item as started. Six games on it, 4 of 6 as before, all six to 4:00: 26 add-on
            commands, each sent aimed at its structure and answered `Success`, 26 add-ons seen, and on Ley Lines
            the hold acted in a game for the first time, for the computer's SCV at 2:22. Left open: the bot does
            not read `api.action_failures`, so an opening plan's add-on the game gave up is not made again.
          - **A plan's item the game refuses or gives up is handed out again**, AvocaDOS #107's twenty-second
            and twenty-third commits, and the hold is taken out. The owner, 2026-12-29, asked whether the hold
            was still needed on 0.10.7: "I think the retry is better, but should it not also apply to other
            structures? They can also get blocked by enemies or own units on hold position", then "Yes, build
            it and also cover the killed SCV".
              - The plan manager keeps each started item with its command and reads `api.action_failures`
                every turn; a failure of that command's unit and ability puts the item among the items left
                again. A structure is watched until it stands at its site, and handed out again when its
                builder is dead before that, for which the game reports the death alone.
              - The item waits `config.plan_retry_delay`, 2 seconds, as work no handler is asked for and that
                counts as not started, so an add-on keeps its barracks meanwhile. The twenty-second commit set
                it aside instead, which gave the barracks to a marine; my review found it, the twenty-third
                fixed it.
              - Ten games: 4 of 6 on the twenty-second, 4 of 4 on the twenty-third with the first win against
                `cc_first` in a batch (Pylon, 14:06). Seen in a game: a refusal matched 46 times on Ley Lines,
                and on Pylon a barracks given up 84 loops after its command, as the SCV arrived. Not seen in a
                game: an add-on given up, and a builder killed on its way; the tests hold both.
              - **Found by it, and fixed** in AvocaDOS #107's twenty-fourth commit on the owner's word ("Yes,
                fix it", 2026-12-29): on Ley Lines the bot sent a starport 26 times and a barracks 20 times to
                (45.5, 62.5), a site on a neutral unbuildable plate at (45, 61), which the game refuses as the
                command is sent. AvocaDOS's site search and placement check now also read
                `api.placement.dynamic`, which closes a plate's 2 by 2; NachOS needed nothing new. On that
                game's recording the site is no longer offered, and four games on it (3 of 4) had no build
                refused or given up.
              - **Left open**: an item the game refuses every time for another reason is still tried again
                every few seconds while a plan lists it; and Ultralove's two plates keep a structure off 7
                tiles more than `api.placement.dynamic` closes ("Not understood yet").
        - **Fewer games for now.** The owner, 2026-12-28: "let's not run quite as many games at the moment. There
          are more changes I would like to make and running so many games slows us down". Four to six a change.
        - **The owner's review of AvocaDOS #107** (2026-12-29, 39 comments), applied in its twenty-fifth and
          twenty-sixth commits. What it settles, in the owner's words:
            - **A plan's settings are the strategy's**: "most of these settings should be part of the strategy
              object, since they may be different between strategies, instead of the config object (which holds
              things like thread numbers etc)"; "the reward should be a attribute of the strategy"; "the opening
              plan should also be a attribute of the strategy". So `BaseStrategy.reward` and `opening_plan`, an
              opening plan's settings as its own fields, and those of the plans made in game in the strategy's
              `Parameters`. `config.plan_add_on_hosts_apart_for` stayed in the config at first, since NachOS's
              `Planner` was built with it before a strategy is chosen; with `plan_now` taking it (Open 27, 0.11.0)
              it is the strategy's too, since #107's twenty-seventh commit.
            - **No fallback to HiGHS where Gurobi cannot start**: "I'm not sure I actually want this safety layer
              - I think crashing would be OK...?". NachOS still solves a plan too large for the license with HiGHS.
            - **A missing id is curated in NachOS**, not guarded against in the bot: "should we not just currate
              missing IDs in NachOS, instead of having this try except here?".
            - **AGENTS.md stays small**, AvocaDOS's too: "shouldn't the AGENTS.md file remain small and focussed?".
            - **Shorter names**, and plan code in a folder of its own, `bot/plan`.
            - **The reward**: no constant for Stimpack ("we have the per unit reward"), the higher levels of
              infantry weapons and armor ("can we add the higher upgrade levels too? Should these also count per
              unit?"), no limit of 60 and 20 on the two unit upgrades. Counted per unit at 0.15 a marine for
              weapons and 0.12 for armor, which are the agent's numbers, not the owner's.
            - **Found doing it**: the opening plan's program is at the size Gurobi's license takes, 1998 rows of
              2000 after presolve; weapons and armor per unit were refused at 2007, so the opening plan starts no
              armory and no second level. And +1 weapons, planned at 3:26, started at 3:57 to 4:12 in four games
              of four. The owner asked "are we not modelling the delay in moving to the gas building in NachOS?",
              and the agent answered that the planner models none, which was wrong, as the owner said ("I really
              thought that we have a delay for moving workers to collecting gas in the planner"): it is
              `EconomyModel.initial_harvest_delay`, 3 seconds, Open 13. The opening is 3 to 9 s behind its plan
              before any vespene is spent (SCVs +3.2 s from 0:12, the barracks +4.3 to +8.2 s, the refineries
              +3.6 and +4.5 s on Torches), so what the refineries bring starts that late. Why the opening runs
              behind is open, and not known to be NachOS's.
            - Eight games: 3 of 4 on the twenty-fifth commit, 4 of 4 on the twenty-sixth.
        - **The owner's second review of AvocaDOS #107** (2026-12-29, nine comments), applied in its commit
          adc1906: "I mainly want to tweak the reward a bit at this point. In particular, I want the resemblance
          of a standard barracks first build, without rushing the engineering bay".
            - **A plan from a game's start builds its command center first, whatever the weights**: an orbital
              command at 2.0 or 4.0, marines at 1.0 or 1.5 and the reward counted from 1:00 or from the start
              all leave the command center at 0:54 and the barracks after it. Going barracks first costs the plan
              about 300 of its 12,500, which a term has to bring in over the half minute the barracks stands
              sooner.
            - **What brings the barracks first is a term for it.** Offered marines worth 10 more from 1:30 to
              2:30, the owner: "I don't really see a reason why marines would be worth more between 1:30 and
              2:30. Maybe this could also be achieved by increasing the reward for marines (and possible
              marauders) and maybe adding a segment?". Offered the first four marines worth 5 more each: "that's
              a really heavy reward difference for the marine. I would rather try other things. Maybe start
              counting reward from 1 minute? Give the first barracks a reward?". Built: the first barracks worth
              12 a second, the reward counted from 1:00 ("Yes, build it"). At 10 the barracks comes at 1:06, at
              12 at 0:36.
            - **The medivac's weight decides between medivacs and an engineering bay**, since both want the
              vespene: at 0.7 the plan makes no medivac in 8 minutes and builds an engineering bay at 3:26, at
              0.75 it builds one starport with a reactor and no engineering bay, at 0.8 two starports ("also we
              are now building two starports?").
            - **The other weights**, the first the owner's and the rest the agent's numbers: an orbital command
              2.0 ("let's try 2.0"); a level of weapons 0.10 with a marauder for as much as a marine and a level
              of armor 0.08 with a marauder for one and a half ("I don't think marauder's get twice as much value
              from an attack upgrade as marines, I think it's closer to 1:1"); Stimpack with no end count.
            - **The opening plan takes two expansions** ("I think this is an issue with the reward function,
              rather than \"knowing of the enemy\". I think we should allow up to 2 expansions and then tweak the
              reward"), read with the MULE fraction from the build's parameters, where each was repeated.
            - **Upgrade levels as one whole variable from 0 to 3 would save nothing** (the owner asked: "could we
              save some variables in our model?"). Read in the model, not built: each level is an item with its
              own cost, time and requirement, which a count of levels cannot tell apart without a yes or no for
              each; and a term's worth is the units times the level, a product a linear program writes only with
              a yes or no for each level. Each level costs a whole variable and a prerequisite row an interval,
              and its term a variable and two rows.
            - **An `end_count` costs a term a variable and two rows an interval** it counts in, where a term of
              one group and one weight with no requirement costs nothing (the owner asked). A term of a time
              window alone, `start` and `end`, costs nothing either.
            - Four games: 4 of 4. From 4:00 to 7:00, 67 of the 74 plans made in game went to HiGHS for their
              size, unproven in 3 seconds, where the games before had 1 of 72.
            - **A plan made in game has no interval shorter than 3 seconds** (AvocaDOS 709c22a,
              `Parameters.plan_grid`). The owner: "maybe we could make the time grid coarser?", then on a grid with
              half the default's count of each interval: "You went quite a bit coarser. Is 1.5s actually a good
              shortest unit or would 3s serve us just as well?", and to compare by one plan, not by games: "there
              will be a lot of randomness involved". Decided: "Yes let's do 3s as the smallest interval".
              - One plan from the state the opening plan has at 4:02, 5 minutes ahead. The default grid: 45
                intervals, 2106 presolved rows, refused by Gurobi, HiGHS unproven after 120 s. 3 s shortest with
                the default's counts: 37 intervals, 1851 rows, proven in 5.5 s on four threads, and **the same
                plan**: the same number of everything, each type's first start within 3 s but Concussive Shells
                (12 s). The opening plan's grid already had 3 s as its shortest.
              - **Halving the count of each interval changes the plan** (`initial_interval_count=8`, 29 intervals,
                1334 rows): one engineering bay where the others build two, at +5 s where they build it at +91 s,
                and 79 marines to 16 marauders where they make 72 to 19. Six games on it had the engineering bay at
                4:04 to 4:24. With 3 s shortest as well (23 intervals, 1073 rows) the plan is nearer the default's.
              - Four games on the 3 s grid: no plan of 122 by HiGHS, 91 proven and 31 at their 3 seconds; three
                won, Ley Lines against the VeryHard Terran lost at 6:50, as one of three was on the halved grid.
              - Seen on the way: two `TimeGrid`s of the same segments do not compare equal, so AvocaDOS's test
                compares by identity.
    - **Proposed to the owner, and not answered yet**:
      - The strategy gives the reward for the game's state.
      - The order: the reward that follows the state, then the third base, and the hand-written strategies last.
      - AvocaDOS: handle the army objectives (attack, defense, group-up, scouting) apart from what makes things,
        which contend for the bank where those contend for units, as a PR of its own after #107. The owner,
        2026-12-29: "let's leave this for later, I will review 107 first".

27. **What shapes a plan is an argument of the call that makes it; the solver is the planner's, and may be set
    later** (the owner, 2026-12-29). It began with AvocaDOS #107, whose strategy could not set
    `add_on_hosts_apart_for` because the planner is built before a strategy is chosen: "shouldn't the extension take
    `add_on_hosts_apart_for` as a regular per plan argument, rather than when creating the extension?", then the rule,
    "unless there is a good reason not to, anything that can be configured on a per-plan basis, belongs into an
    argument of the function call", and for the solver's settings "the alternative is to allow Planner attributes to be
    writable, e.g. you can set the thread number". Offered both for all ten, the owner: "build the split".
    - `grid`, `fluid_after`, `add_on_hosts_apart_for`, `max_ignored_overrun_fraction`, `unlock_fraction` and
      `spendable_income_fraction` are arguments of `Planner.plan_now` and `StatePlanner.plan`, with the defaults they
      had, and no longer of either constructor. The planner kept nothing between plans that depended on one. Items 11,
      14 and the `fluid_after` of the Decisions above name them as `Planner(...)` arguments, which they were then.
    - `solver`, `solver_display`, `gurobi_threads` and `gurobi_presolve_with_highs` stay arguments of the constructors
      and are attributes a bot may set, for the plans from then on. Setting `solver` to Gurobi checks that Gurobi
      starts, as building with it does, so a bot still fails where it chooses the solver and not at its first plan.
    - `Planner.grid` and `StatePlanner.grid` are gone: a plan's intervals say what grid it was made on.
    - It breaks a bot that passes one of the six to a constructor. AvocaDOS #107 does, and takes it with the release.
28. **A state says how many of its workers are idle** (the owner, 2026-12-29: "build the NachOS fix").
    AvocaDOS's opening ran 3 to 5 s behind its plan from the first seconds: the plan had 78 minerals collected by
    0:06 and three games 30 to 35, since a plan took every SCV of its state that neither collects nor builds to be
    mining, the twelve of a game's start too, which bring in nothing until each has walked to a field, mined and
    walked back. The owner asked "Does fixing this introduce new variables? Wouldn't reducing the starting minerals
    down also help?": it adds none, and fewer minerals would have the plan buy its first SCV 3 s late.
    - `PlannerState.idle_workers`, 0 by default. A plan counts them out of those mining at its start, so each
      that mines or collects starts to, and pays `initial_harvest_delay` (Open 13), by the variables and rows that
      charge a moved worker. No variable and no row is new.
    - `Planner.read_state` says every SCV that neither collects nor builds at a game's first step, and none after
      it: the game has all twelve on a gather order and counted as harvesters from step 0, so its orders do not tell.
      A bot says the count of its idle workers or scouts itself.
    - A plan of 150 s from a game's start has 38 minerals collected by 0:06 and 199 by 0:20 with the twelve idle,
      for 75 and 236 without; the games had 30 to 35 and 210 speed mined, and 180 by 0:20 on plain gathers.
    - The name is the owner's (2026-12-29): "Instead of "workers_not_working" we should just call it
      "idle_workers" throughout this PR". It was `workers_not_working` in #292's first two commits.
    - A bot changes nothing. AvocaDOS's opening plan is made from a state written by hand, which has to say the
      twelve, and its file made again, once this is released.
29. **A plan's structures are measured for how long they stand idle** (#297; the owner, 2026-12-30, on AvocaDOS's
    opening plan, whose barracks stood at 1:22 and started its first marine at 2:01: "one thing to watch in the
    opening plan are idle buildings, that would indicate that the plan is not good. Can we write a function that
    measures idle building time by type of a plan?", and on building it: "Yes, both").
    - `StatePlanner.measure_idle_time(plan, until=...)`, and `Planner.measure_idle_time`, give a `ProducerIdleTime`
      for each set of structure types that make the same things and of which one stands before `until`:
      `producer_types`, `idle`, `standing` and `idle_fraction`, each time added up over every structure.
    - A structure stands from when the plan expects it done and is idle while it trains nothing, builds no add-on
      and researches nothing. A reactor is a second place. The townhalls are one set, since an SCV comes from any;
      one that morphs neither stands nor is idle. Research keeps a tech lab busy, not its barracks.
    - It is exact for a plan from a game's start: a plan does not hold what was being made as it started, so a
      structure training then reads as idle until the plan starts something there. Items a plan starts in fractions
      count whole where they are listed, so `until` is best set to where the plan starts its items whole.
    - A structure built for what it unlocks reads as idle all the time it stands: the factory of AvocaDOS's opening
      plan, 64 of 64 s. A check on a plan has to leave such a type out, or accept it.
    - Up to 4:00 on AvocaDOS's opening plan of v1.5.0, and on the one with its army worth a quarter more (AvocaDOS
      #110): barracks 59 of 215 s (27%) and 44 of 324 s (13%), townhalls 14 of 336 s and 18 of 292 s, the barracks'
      tech lab 6 of 82 s and 25 of 101 s.
    - Released in 0.12.1. AvocaDOS #110 logs the numbers as a game reads or makes its opening plan.
30. **A reward term may count mineral fields and geysers** (the owner, 2026-12-31: "the planner model knows about how
    many mineral fields we have right? Can it somehow be added to the reward?", then "Add it to NachOS"). AvocaDOS
    values 20 SCVs to a townhall, mined out or not, so its plans put off a third base, and it tied two ladder games
    (5257347 and 5257484) mined out on two bases.
    - A term's group counts them as `UnitTypeId.MINERAL_FIELD`, which a reward refused before, so no reward means
      anything else than it did: the state's until each runs out, and a new base's once workers have walked there.
    - Geysers count as `UnitTypeId.VESPENE_GEYSER` (the owner, 2026-12-31: "could we support vespene geysers in the
      same way?"): with a refinery or free, so that a refinery adds none, and a new base's from when it is done.
    - Every kind of field and of geyser counts alike, under the one type. A term may not require one, nor name another
      type of them.
    - They count at each interval's end, as units do, and the workers have those of its start (review of #301).
      `BaseResources` counts both. Where the planned expansions differ, a reward that counts either adds the variables
      that take them in order a second time.
    - On 24 states of those two games, SCVs worth something up to 2.5 a field in place of 20 a townhall have the next
      base start sooner in 16 plans and as soon in 8. With two a field and three a geyser it starts later than with
      2.5 a field in 11 and as soon in 13, since geysers outlast fields.
    - The planner demo bot values SCVs so, two a field and three a geyser. Three games against the Hard computer won,
      and three with its old reward: a third base by 5:00 to 7:00 in each, where the old one had two.
    - Open: a plan assumes that geysers never run out, for a term and for its collectors. `PlannerState` holds how many
      gas buildings have vespene left, not how much.
31. **A plan may be solved in stages** (the owner, 2026-12-30, on AvocaDOS's opening plan, whose supply depots are
    listed in pairs past 4:03, where its intervals are 24 s: "we optimize like before but then only take the first
    minute or so of that plan. Then we use the 1 minute state to start a new optimization", and "maybe as a new
    argument to `plan_now`").
    - `stage_count`, 1 by default, `stage_duration`, a minute, and `keep_worker_split`, on, of `plan_now` and
      `StatePlanner.plan`. Plain arguments and no class of their own, on the owner's word: "I'm not sure if we want
      the user having to create an extra class for this".
    - Each stage solves the whole plan from the same state, with what the stages before started held by its variables'
      bounds, rather than from a state worked out at the stage's start. Such a state would have to hold what the
      model knows and `PlannerState` does not say, and the plan would have to be put together from pieces.
    - A stage ends at the grid's next edge, on the owner's word: "I don't think we should require strict grid
      compatibility".
    - The workers' division is kept too by default (the owner: "why do you not fix the mining and gas split too?"),
      and freeing it is an argument ("I think split free vs fixed can be another boolean argument"). Freed, what was
      kept stays affordable, since every stage holds the bank above nothing over the whole plan.
    - A stage before the last is whole, and tells hosts with an add-on apart, at least until the next one starts: a
      start kept in fractions, or a marine kept without its host, would leave the next stage nothing to hold.
    - What a stage keeps has its whole numbers rounded first, and the workers' division solved again for them, an LP
      of hundredths of a second. A solver takes 2.9999998 for whole, and the workers it leaves fit that,
      so with both held as they were, 1 of 87 plans in stages from made-up states had a stage with no plan, its
      constraints 1e-6 short. Solved again, none of 118 has.
    - `SolveReport` reports on the individual stages, a `StageReport` for each (the owner, review of #302), and the
      plan file's format is 2 with it. A file of format 1 is refused and has to be made again: AvocaDOS's opening plan
      with the NachOS that has this.
    - Keeping the split costs a plan: a builder's walk before a stage's start is in intervals already divided. The
      owner had it documented and not changed (review of #302), on 8 plans that lost at most 0.02%. Of 25 more, by
      reward and stage length, 11 lost more, up to 0.94%, and one of 25 without walks lost 2.1%. The default is open.
    - The seven solver settings are one dataclass inside the planner, `SolverSettings`, which `StatePlanner.plan` puts
      together and `StagedPlanSolver.solve`, `PlanProgram.solve` and `LinearProgram.maximize` take (the owner, review
      of #302). A stage replaces its time limit alone.
    - Moving the horizon out with each stage was tried and left out: no gain from 8:00, and worse from 6:04, whose
      first stage sees too little to open as the longer plan does. It can come as an argument later.
    - On AvocaDOS's opening plan to 8:00, with intervals of 3 s to 1:01, 6 to 2:01, 12 to 3:02 and 24 after, and
      four stages: 3 s intervals to 4:03, proven the best stage by stage in 10 s by Gurobi, where the plan of today,
      3 s to 1:31 in one stage, takes 67 s. The largest program is 11131 rows, and 1635 after the presolve, of the
      2000 the size-limited license takes; 1691 with the workers divided anew. Without the held starts it would be
      3961. Replayed in a throwaway simulator, the prototype's plan, on the same settings, is worth 1.2% more than
      today's by the opening's own reward. No game has been played with one yet.
    - `tools/benchmark_planner.py stages` solves the reward of `opening` in one stage and in four: 0.4 s and 4.2 s.
    - Open: AvocaDOS takes it for its opening plan once it is released, and plays it against the plan of today.

## Risks

- **Solve time on the full model.** A time limit with the incumbent, the old plan kept when nothing feasible comes
  back, and the item pruning. Measured before anything plays.
- **Model error.** The income model, walks and rounding drift from the game; replanning absorbs drift, the
  collection-rate score calibrates the income, and the simulator of phase 6 measures the rest.
- **Churn.** Plans flipping between near-equal alternatives cost workers walking and money saved for nothing; the old
  plan kept as a candidate, re-scored (Open 2), is not optional, and a hysteresis bonus comes back if phase 3's games
  show the flips cost (decision 9).
- **Execution.** The plan names a barracks, the construction manager must place it; an unplaceable item is a trigger
  and a dropped item, not a stall.
- **Determinism.** Background planning depends on wall-clock speed; the synchronous node-limited mode keeps tests
  and recordings reproducible.
