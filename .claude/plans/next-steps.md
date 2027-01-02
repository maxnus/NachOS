# Next steps for nachOS

Written 2026-09-21 as a handover to the next agent, who will not have the previous agent's memory. It holds where
the work stands, what the repo owner has already decided, and the next steps in order, with what each depends on.
The working agreements (how to pace, commit, push and review) are in `.claude/CLAUDE.md`, which Claude Code loads
by itself.

Keep this file current: when a step is done, say so here in the same pull request, and cut what no longer helps. A
decision gets a line or two: what it rules out, and why where that is not plain. What was built is in the code and
the docs, and who chose what over which alternative is in its issue or pull request. The decisions in full, as they
stood before they were cut to that, are `git show 582149c:.claude/plans/next-steps.md`, and they still stand.

## Where things stand

As of 2026-12-27:

- **The build planner is the work in progress**: `sc2nachos.extensions.planner`, a solver of build orders any bot hands
  its reward. [planner-plan.md](planner-plan.md) holds its decisions, the measurements behind them, its design and its
  phases. Phase 1, the extension for Terran, synchronous, is on main (#239, 2026-12-26) and in 0.10.0; phase 2 plays
  it in AvocaDOS, as a build of its own beside the hand-written ones (AvocaDOS #107, open). A plan may cancel a
  structure going up it no longer wants, designed so that a unit in training can follow: on main (#280, 2026-12-28)
  and in 0.10.3, and only where that gains more than a penalty the bot sets (#282, in 0.10.4), which #107 sets by
  the structure's cost (planner-plan.md, Open 26). Then in AvocaDOS, to be planned with the owner: an opening plan to
  each strategy, read from a file, and the hand-written strategies gone once the planner wins against them, which it
  does not yet: 0 of 7
  against `cc_first`. Phase 3,
  replanning in a background process, follows in NachOS. `examples/terran_planner_bot.py` plays it too, a whole bot
  in one file held to the demo bots' bar.
- **M4 is done**: its slice 7 became `OwnUnit.issue` (#240), and shortcuts for common orders wait (section 1).
- **M5's swap is done**: AvocaDOS runs on NachOS, on the ladder since its v1.4.0 (2026-11-01). Its exit gate, a day
  on the ladder and the comparison of `AverageStepTime` with the baseline (AvocaDOS's plan, the first of "Open"), is
  open.
- **M6 is done**: AvocaDOS pins NachOS's releases from PyPI, 0.1.0 first (AvocaDOS #87, 2026-11-04), then 0.2.0,
  which speed collects (AvocaDOS #90). A release is made as `docs/maintaining/releasing.md` says.
- **0.3.0 is out** (2026-11-05, from 4c82513), with #226 to #235. Its notes say what a bot has to change: the `Vision`
  renames (#227), an extension's handlers at `EventPriority.BEFORE` or `AFTER` alone (#232), `Units` where there were
  tuples (#229, #230), speed mining letting go of a worker the bot orders elsewhere (#231), and a handler of
  `AnyUpgradeEvent` handed upgrade inference's `EnemyUpgradeAssumedEvent` (#233). AvocaDOS #91, open, takes it: it keeps
  a number of collectors, speed mining picking their refineries and `release_collectors` those to let go, reads when
  each tile was last in sight off `api.vision`, and starts its turn clock at `BEFORE` and ends it at `AFTER`, after
  speed mining, so that its step time stays the whole turn.
- **0.4.0 is out** (2026-11-05, from 9f56f9a), with #236 and #237: orders given apart go out as one command where one
  order could have named their units. Its notes say a bot changes nothing in its code, only what `api.action_failures`
  lists. AvocaDOS took it in AvocaDOS #95.
- **0.5.0 is out** (2026-11-14, from 606626a), with #238 and #240 to #249. Its notes say what a bot has to change:
  `issue` takes no `data` (#241); the order a bot gave is an `IssuedOrder`, and what a unit reports doing an `Order`
  (#242); `InProduction` and `Research` are a `Progress`, read through `product` and `fraction` (#247), a structure's
  morph reading how far it has got where it read `None`; and a grid's `argmin()` and `argmax()` answer a `Point`, the
  `Tile` being `argmin_tile()` and `argmax_tile()` (#238). Its 48 in-game tests passed on 606626a (sc2 run
  43625063574), and AvocaDOS's tests failed only on the renamed `InProduction` reads. AvocaDOS #97 takes it: its
  production trains a unit, builds an add-on and morphs an orbital command, and its `units_in_production` leaves out
  what makes a structure, which it had left out by a progress of `None`.
- **0.5.1 is out** (2026-11-15, from 01113bf), with #250 to #252: `UnitType.NonStructure` (#251), and a
  `SourceField`'s `max` and `min` read quicker (#252). AvocaDOS #99 takes it: its `units_in_production` asks
  `api.in_production(UnitType.NonStructure)`, and its effect threat is a `SourceField` (Fields, step 3).
- **0.6.0 is out** (2026-11-15, from cfa5be5), with #253. Its notes say that a bot's `falloff=w` is
  `edge=Edge.LINEAR, edge_width=w` now, the default edge `Edge.SHARP` taking no width, and that it adds `Edge.SMOOTH`.
  Its 48 in-game tests passed on cfa5be5 (sc2 run 43749840344), and AvocaDOS's tests on it, unchanged. AvocaDOS #99
  takes it.
- **0.7.0 is out** (2026-11-17, from 5a8fb0e), with #254. Its notes say that a bot's
  `add_circle(Circle(center, radius), value, ...)` is `add_circle(center, radius, value, ...)` now; that a linear or
  smooth edge is centered on the circle's edge, so 0.6.0's `add_circle(Circle(center, r), value, edge=e, edge_width=w)`
  reads as `add_circle(center, r - w / 2, value, edge=e, edge_width=w)` does now; and that a field has no truth value,
  as a grid has none. Its 48 in-game tests passed on 5a8fb0e (sc2 run 44089362974), and AvocaDOS's tests failed only on
  its two `add_circle` calls. AvocaDOS #99 takes it.
- **0.8.0 is out** (2026-11-18, from 1b571a3), with #255 and #256: a field's `spacing` moves from the field to its
  reads over an area, which read at points 0.1 apart by default, and a unit's `speed` is gone, `speed_with(buffs=False,
  on_creep=False)` now, beside the new `current_speed`, which counts creep and buffs where the unit stands. AvocaDOS #99
  takes it.
- **0.8.1 is out** (2026-11-18, from 8c42dbb), with #257: the buff a viper's Consume puts on the structure it drains,
  `VIPER_CONSUMED`, which had ended AvocaDOS's AI Arena match 5118204 (AvocaDOS #98) when upgrade inference read an
  enemy unit's buffs and `Unit.buffs` raised `UncuratedIdError`. AvocaDOS #104 takes it.
- **0.9.0 is out** (2026-11-25, from 0d10a82), with #258, #259 and #261: `TimeDependent` and its three kinds, with a
  `TimeSeries` read by a call and by `start` and `end`; `py.typed`, Python 3.14 in CI, a creep tumor's own burrow as
  `CREEP_TUMOR_BURROW` and the collapsible towers' buffs skipped, the first of "Toward 1.0" (Next); and the Zerg demo
  bot, the Terran one renamed. AvocaDOS #105 takes it.
- **0.10.0 is out** (2026-12-27, from ee0bea4), with #270 (`api.techs`, `api.is_unlocked`, totals on `Units`), #271
  (`ResourcesAndSupply` and `api.budget`), #265 (commands, above), #273 (each id enum its own range of values, and
  `game_id`), #274 (the buffs and combat sweeps), #239 (the build planner) and #275. #265 and #273 break a bot's
  code. AvocaDOS #106 takes it.
- **0.10.1 and 0.10.2 are out** (2026-12-27, from 4d93bd6 and 1cc98f6), both adding to the planner alone: a plan's
  report holds the size of its program (#277), and a plan is saved to a file and read back (#278). AvocaDOS #107
  takes 0.10.1.
- **0.10.3 is out** (2026-12-28, from 122f0d0), adding to the planner alone: a plan may cancel a structure going up
  (#280). A bot changes nothing unless it builds a `BuildPlan` by hand, which now takes `cancellations`.
- **0.10.4 is out** (2026-12-28, from 6b557b1), adding to the planner alone: `cancel_penalties`, what a cancel has to
  gain before a plan makes it (#282). A bot changes nothing.
- **0.10.5 is out** (2026-12-28, from 2509283, on the owner's word: "Yes, release it"), adding to the planner alone:
  `cancel_restart_delay`, for how long a plan that cancels a structure starts none of its type (#284), and
  `earliest_starts` and `latest_starts`, the game time before which and after which a plan starts none of a type
  (#286). A bot changes nothing. AvocaDOS #107 pins it since its thirteenth commit.
- **0.10.6 is out** (2026-12-28, from c4ff938, on the owner's word: "Merge and release"), adding to the planner alone:
  a plan tells a host with an add-on from one with none, for `add_on_hosts_apart_for`, the whole plan by default
  (#287). A bot that carries plans out trains each unit at the host its item's `producer_has_add_on` says, and one
  that makes a `ProducerActivity` by hand now says `producer_has_add_on`. AvocaDOS #107 pins it and trains so since
  its sixteenth commit.
- **0.10.7 is out** (2026-12-29, from 1bbbff2, on the owner's word: "Yes, merge it and make a release"): an add-on
  given no target goes out aimed at where its structure stands, since with no point the game drops it in silence
  while a unit holds its site, and from then on (#288). A bot changes nothing, and now finds a held site in
  `api.action_failures`. AvocaDOS #107 pins it since its twenty-first commit.
- **0.11.0 is out** (2026-12-29, from e37f40c, on the owner's word: "Merge and release"), a minor version since it
  changes what a bot passes: what shapes a plan is an argument of `plan_now` (#291, the owner: "build the split").
  `grid`, `fluid_after`, `add_on_hosts_apart_for` and the three fractions left the planner's constructors for
  `Planner.plan_now` and `StatePlanner.plan`, and the solver's four settings may be set on the planner later. A bot
  that passed one of the six to a constructor passes it to `plan_now`. AvocaDOS #107 pins it since its twenty-seventh
  commit, where `plan_add_on_hosts_apart_for` moved from its config to its strategy's parameters.
- **0.11.1 is out** (2026-12-29, from abee375, on the owner's word: "Merge and release"), adding to the planner
  alone: `PlannerState.idle_workers`, the workers of a state that neither mine, collect nor build, which a plan has
  bring in nothing for `initial_harvest_delay`, and which `read_state` says of all twelve at a game's first step
  (#292; the name is the owner's). A bot changes nothing; one that makes a game's start by hand says the twelve.
  AvocaDOS #107 pins it since its twenty-eighth commit, where its opening plan starts from twelve idle workers and
  is made again: another opening, with both refineries by 1:19 and +1 weapons at 2:56 for 3:26. To make it, the
  engineering bay may start from 2:00 and Concussive Shells from 4:00, the agent's choices, the second to stay
  within Gurobi's license (1982 rows of 2000). In four games minerals reach the plan's count 0.0 to 1.7 s late
  until 1:40 where they were 2.6 to 4.9 s late, vespene at most 1.0 s late in three and 5.1 s in one where it was
  17 to 33 s late, and +1 weapons starts 4.8 to 7.7 s late where it was 31 to 46 s; all four play the opening plan
  to its end. Three won against the VeryHard computer, one lost to `cc_first`.
- **AvocaDOS #107 hands a plan's item out again** when the game refuses or gives up its command, or its builder
  dies before the structure stands (its twenty-second and twenty-third commits, on the owner's word, 2026-12-29);
  the add-on hold is gone. It showed the bot sending structures to a site on an unbuildable plate, which the game
  refuses every time (Ley Lines, 46 tries in one game): fixed in its twenty-fourth commit by reading
  `api.placement.dynamic`, with nothing new needed of NachOS (`planner-plan.md`).
- **AvocaDOS #107 solves its plans with Gurobi and plays by an opening plan** for its first 4 minutes, made by the
  game that finds none in its file. Both needed nothing new of NachOS (`planner-plan.md`, Open 26).
- **The owner reviewed AvocaDOS #107** (2026-12-29); its twenty-fifth and twenty-sixth commits apply the review. It
  left two things for NachOS (`planner-plan.md`). One is done: `Planner` took `add_on_hosts_apart_for` only as it was
  built, so a bot could not set it for a strategy chosen later, which 0.11.0 changed. The other was the agent's
  mistake: that the planner counts no delay for a worker sent to collect. It counts 3 seconds.
- **Why AvocaDOS's opening ran behind its plan**, measured from the recordings of three games against the plan's
  own `collected_resources` (2026-12-29, the owner: "Yes, look into it"). Both causes are fixed.
  - **A plan from a game's start counts its twelve workers as mining already.** The plan has 78 minerals collected by
    0:06 and the games 30 to 35, and they stay 3.0 to 3.8 s behind, about 43 minerals, until 1:45. That is the
    3 seconds of `initial_harvest_delay`, which a plan charges a worker that starts to mine, and none of these:
    `_constrain_work_starts` takes every SCV of the state that neither collects nor builds to be mining. NachOS's.
    **Fixed in 0.11.1** (#292, the owner, 2026-12-29: "build the NachOS fix"): `PlannerState.idle_workers`, which
    `read_state` fills at a game's first step (`planner-plan.md`, Open 28).
  - **The bot's collectors stand three and one at two refineries, where the plan counts on two and two.** The plan
    asks for four before the second refinery is done, the third goes to the first, and nothing moves it. Between
    2:20 and 3:26 the games collect 3.5 to 3.65 vespene a second for the plan's 4.39, 80 to 83%. AvocaDOS's.
    **Fixed in AvocaDOS #107's twenty-ninth commit** (58d7e4b, the owner, 2026-12-29: "fix it"): every 16 steps
    its expansion manager moves one collector from a refinery with three to one with fewer than two. The opening
    plan made on 0.11.1 has both refineries done within six seconds, so its games had them two and two already;
    with the fix a collector was moved four times in two games of four, and vespene is as it was, on time. Before
    either, 5 to 8 moments of a game's 32 to 66, 10 s apart, had three at one refinery and fewer than two at another.
    Nothing was needed of NachOS: speed mining's `collect` moves a held collector to the refinery it is handed.
  - **The rest is not told apart**: by 3:26 the games had 29 SCVs for the plan's 33 and their minerals were 6 to
    12 s behind. With the first fixed, minerals are 2.9 to 7.0 s behind from 3:15 to 3:52.
- **The owner's second review of AvocaDOS #107** (2026-12-29) is about its reward: "I want the resemblance of a
  standard barracks first build, without rushing the engineering bay". Applied in its commit adc1906, with nothing
  needed of NachOS (`planner-plan.md`). The opening plan now builds its barracks at 0:36, where it built a command
  center at 0:54 and the barracks at 1:06, then a factory, one starport and medivacs from 3:38, and no engineering
  bay in its 8 minutes. Four games: 4 of 4.
  - From 4:00 to 7:00 nearly every plan made in game was then too large for Gurobi's size-limited license and
    solved by HiGHS, unproven in its 3 seconds (67 of 74, where the games before had 1 of 72). **Fixed in its commit
    709c22a by a coarser grid for the plans made in game**, the owner's idea: no interval shorter than 3 seconds,
    `TimeGrid.doubling(initial_interval_duration=GameTime(steps=68))`, which gives the same plan as the default grid
    (`planner-plan.md`). Still open: that plan has 1851 of the license's 2000 rows, which is little room.
- **AvocaDOS #107 is merged and released as AvocaDOS v1.5.0** (2026-12-29, the owner: "Yes merge both", by a merge
  commit as he chose, and "The license is fine, let's deploy it and see how well it works"). It is on the ladder.
  - **It won 2 of its first 11 ladder games**, where v1.4.6 won 24 of 38 in the two days before. Every game ended
    by the game's rules, none by a crash or a timeout. Which build played each is not known: the logs are private
    and no token is on this machine. Whether to put v1.4.6 back was asked and is not answered.
  - **What the owner saw in its games** (2026-12-30): "It builds the barracks early but then doesn't build marines
    from it. Also sometimes it builds the refinery without assigning collectors when finished. It also builds a
    second refinery very early. Additionally, sometimes new online plan is not proven best. I wonder if we should
    try using 2 or 4 gurobi threads and maybe increase the time limit to 5s too." The first three were in the
    opening plan, which the bot played as planned: the first marine at 2:01 from a barracks done at 1:22, a
    refinery at 0:30 with 0.1 to 0.5 collectors until 1:12, which the bot rounds to none, the second at 1:55.
  - **AvocaDOS #110** (open) makes the army worth a quarter more, every weight alike, and gives a plan four Gurobi
    threads and 5 seconds; the owner on the reward: "OK, that looks like a good improvement". Its opening plan has
    the first marine at 1:25, 14 marines and marauders started by 4:00 for 7, and two collectors from 1:37, as
    its first refinery is done. Four games: 3 of 4, all 149 plans made in game proven the best, where 91 of 122
    were on one thread and 3 seconds.
  - **Open from it**: the second refinery is no later (1:31), since a plan prefers two refineries of two
    collectors to one of three, and no argument holds back only the second; the bot rounds a plan's collectors,
    half to none; how many cores a ladder game gives is not known.
- **A plan's structures are measured for how long they stand idle** (#297, the owner's idea, 2026-12-30;
  `planner-plan.md`, Open 29).
- **A plan may be solved in stages**, each on a grid that starts over where the last one ends (the owner's idea,
  2026-12-30; `planner-plan.md`, Open 31). Next, once released: AvocaDOS's opening plan in four stages, compared with
  the plan of today in games.
- **A reward term may count the mineral fields and geysers at the bot's bases** (the owner, 2026-12-31;
  `planner-plan.md`, Open 30). AvocaDOS takes it with the next release. Next, to be discussed with the owner: geysers
  that run out within a plan.
- **0.12.1 is out** (2026-12-30, from 7b74dce, on the owner's word: "can you merge the NachOS PR and make a
  release?"), a patch since it only adds the idle-time measure; its 51 in-game tests passed on that commit. 0.12.0,
  the same day, added the ladder zip builder and its workflow (#294, #296). AvocaDOS #110 pins 0.12.1 since its
  third commit (2738620), on the owner's word: "AvocaDOS should log idle times of the opening plan. Furthermore, I
  would like to log the first 20s of planned items for every new plan in AvocaDOS".
  - A game's log says for how long the opening plan's structures stand idle up to the plan's end, as it reads or
    makes the plan, and after each new plan's line, and the opening plan's, what the plan starts in its first 20
    seconds (`config.plan_logged_ahead`).
  - `sc2nachos.ladder_zip` imports `packaging`, which a bot's own check of what its zip imports then finds:
    AvocaDOS lists it as on the ladder image, where `ladder_image.json` has it.
  - One game on it left the opening plan at 3:46: the factory was started 10.2 s late and the starport then not
    within 20 s of its interval. The four games before played the plan to its end.
- **AvocaDOS #110 is merged and released as AvocaDOS v1.5.1** (2026-12-30, the owner: "Merge and release"), by a
  merge commit, 3419126. It is on the ladder in place of v1.5.0. How it does there is not read yet, nor which build
  plays each game, nor how many cores a ladder game gives its four Gurobi threads.
- The consuming bot is AvocaDOS ([github.com/maxnus/AvocaDOS](https://github.com/maxnus/AvocaDOS), branch
  `main`). Its `docs/plans/nachOS-plan.md` holds what is left of the migration on its side, and
  `docs/plans/archive/nachOS-plan.md` the milestone plan (M0 to M6) with every nachOS PR it took. It has no
  python-sc2 left (AvocaDOS #68), its game map searches run on `Grid` (AvocaDOS #70), and its expansions and start
  locations (AvocaDOS #84) and speed mining (AvocaDOS #76, #85) are NachOS's.

## Decided, so not to be proposed again

The issue, discussion or pull request named holds the reasons, and the alternatives weighed.

### Commands

- **A bot gives a unit a command, and the game reports its orders** (the owner, 2026-11-27, #265, reversing #242's
  `IssuedOrder`): `unit.command(...)` and `units.command(...)` return a `Command`, a name of `sc2nachos.commands`, and
  what goes out is an action (`ActionToSend`; the reported one is `state.UnitAction`). A
  command is *staged* until its turn's end, then *sent*, refused or taken, and *pending* while staged or sent and not
  refused within the last two observations. "Issued" names no stage: the game answers an action naming several units
  `Success` if any of them can take it, so nothing may claim a unit took a command. The bullets below keep the names
  of their own pull requests.
- **A unit has `staged_commands`, `pending_commands` and `commands(since=...)`** (the owner, 2026-11-27, #265), over
  `issued_to(unit, include_sent=True)`, whose fixed window could not answer "did I stim within a stim's length"; over
  one method with a flag per stage, since the common case is staged and pending together; and over an issued-only
  history, which no question needs. Pending is a timer, never checked against the observations; matching sent
  commands against reported orders is a step of its own (Next). `commands` keeps 60 seconds of game time and raises
  for a `since` further back, so no bot reads a cut-short answer.
- **Several units are commanded through their collection, and the book is private** (the owner, 2026-12-12, review of
  #265): `units.command(...)`, `units.train(...)` and `units.build(...)` on `Units`, `api.staged_commands` and
  `api.staged_cost` on the api, and no `api.commands` nor public `CommandBook`. Over a shorthand `api.command`, a
  second spelling that would have left `api.commands` public beside it.
- **NachOS checks nothing an order needs** (#46): minerals, vespene, supply, queue room and tech are the game's to
  judge and the bot's to budget, and `api.action_failures` lists what the game refused. No budget, no `can_afford`,
  no `api.orders.cancel`: a built version with all of that was dropped as too complicated for what it bought.
- **No order priority, no hold and no order state.** A unit takes the last order a turn gives it, a structure's train
  included, and a bot that ranks its orders keeps the rank itself, in a `UnitDict` it empties at each turn's start.
  NachOS never holds an order until a unit can start it (#126, reversing #115 to #120): that belongs in the bot, or in a
  layer above the order book. Nothing follows an order once sent (#69, #115): the `IssuedOrder` is a handle, and the bot
  reads its units, events and `api.action_failures`.
- **An unqueued order a unit is already carrying out is not sent to it** (#68), though a train or a research always
  is. `force=True` sends it anyway, dropping the unit's queue, so there is no `clear_queue` (#77). A production
  order gets no "replace": a cancel frees no queue slot and no minerals in the same step (#43).
- **One public id per action** (#103 to #107): a family that does one thing for different performers is one id, its
  per-unit ids only in `RawAbilityId`, with no `GENERAL_` prefix, and the leveled researches keep an id per level. An
  ability that behaves differently by its target is split into custom ids, one per behavior: `UNLOAD` and
  `UNLOAD_AT`, `LIBERATOR_SIEGE_AT` (#101, #126).
- **`api.orders.issue` orders one unit or many**, with no `issue_all` (#130): what every unit of a command carries
  out goes out as one command naming them all, anything else as a command to each. A research, or a placement at one
  target, given to several raises `ValueError`, since only one of them can carry it out.
- **`unit.issue(ability, ...)` is `api.orders.issue(unit, ability, ...)`** (#240), through the order book its tracker
  holds: a second spelling for one unit, which the owner chose over the review checklist's rule (2026-11-08). The docs
  and the demo bot order one unit through it and several through `api.orders.issue`. Every tracker holds a book:
  `MadeUpUnits` has its own, `orders`, which sends nothing and so holds every order its units were given (the owner,
  review of #240, over raising for its units, and over emptying it at each observation, code the order book would
  carry for a test helper alone).
- **An order carries nothing of the bot's** (the owner, review of #240; #241): no `data`, so `IssuedOrder` takes no
  type parameter. Nothing read it, not the demo bot, the extensions (speed mining chose not to, review of #231) or
  AvocaDOS, and a bot keeps its own data per unit in a `UnitDict` (#200).
- **The order a bot gave is an `IssuedOrder`, and what a unit reports doing an `Order`** (the owner, 2026-11-08,
  #242), over `Order` and `UnitOrder`, which said nothing of how they differ; over `PendingOrder`, since a sent order
  stays the same handle and `api.orders.pending` holds the unsent alone; and over `ReportedOrder`, the name
  `sc2nachos.testing` gives the tuple a test makes a unit's order from. The reported one stays in `sc2nachos.units`, so
  a bot's old `from sc2nachos.orders import Order` fails at import, or in the type checker where it is imported under
  `TYPE_CHECKING`, rather than meaning the other; `test_package.py` checks that `sc2nachos.orders` names no `Order`.
- **`train`, `build` and `research` order by what is made or researched** (the owner, 2026-11-08, #245), on
  `api.orders`, which translates, and on each unit, which forwards. Each (maker type, product) pair is made with one
  ability (a test checks it on the game's data), read off each ability's `products`, so a warp gate's zealot is its
  warp-in where a gateway's is a train, and a rich gas building, which the products leave out, is read off its own
  creation ability. `train` orders what a structure or a larva makes that is not a structure (53 abilities), and `build`
  a structure a worker makes and an add-on (57 maker and product pairs), over one method for everything a unit makes,
  and over `train` alone; morphs, an orbital, a lair or a baneling, and changes of mode, a lift or a siege, stay
  `issue`. A research given to a type not among its `researchers` raises `ValueError` naming them, a barracks's tech lab
  for Stimpack, over passing it to the add-on. Units whose types make one type with different abilities, a gateway and a
  warp gate, raise and are ordered apart, so each method returns one `IssuedOrder`. Self types keep `train` to a
  structure or a larva, `build` to a worker or an add-on's host and `research` to a structure. The demo bot keeps
  `issue`, since its budget and its count of builds go by ability.
- **Orders given apart go out as one command where one order could have named their units** (#237): of an ability
  every unit of a command carries out, sent as one game ability, at one target as the game keeps it and queued alike,
  joined across the whole turn unless that would send a unit's commands out of the order it was given them. An
  archon's merge and a load-all never join (`ABILITIES_JOINING_OTHER_ORDERS`), nor does a command aimed at one of its
  own units. The owner chose this over grouping the orders in AvocaDOS's squad micro (2026-11-05), whose order to each
  unit had sent a ladder game to 22,717 APM.

### Units and their types

- **python-sc2's conveniences that bots generally use belong in NachOS** (review of AvocaDOS #52, #175): a bot
  moving over will expect them. They are named and shaped as NachOS's own, as AGENTS.md has it.
- **A unit's type stays a type parameter**, `Unit[UnitType.Refinery]`, over a class per type, which would need an own
  and an enemy class of each of the 342 types and groups and made reads slower (#185). A read only some types have
  takes a self type, but the shield reads, `construction` and `rally_targets` stay on every unit: asking a Zerg
  unit's shield is no type error. No `Unit.is_type(group)`: a type guard cannot narrow the object a method is
  called on, so `UnitType.X.includes(unit)` stays the one spelling (#202).
- **`Units` is immutable, with no operators** (#35, #182): `combined_with` and `without`, by NachOS id. Every handler
  shares `api.units`, and its covariance and its id index need it unchanged. It equals, and hashes as, another of the
  same units in the same order, never a tuple or a list (the owner, 2026-11-04, over unordered), so `Order.units` and
  the actions' `units` hold one.
- **NachOS names only the categories the game draws**: no `army` and no `mobile` (#157). What counts as army is the
  bot's call, through the type groups, `of_type` and `excluding_type`.
- **`UnitType.NonStructure` is every type `Structure` leaves out** (the owner, review of AvocaDOS #97, 2026-11-14,
  #251), so that a bot asks `api.in_production(UnitType.NonStructure)`, over a set of those ids in AvocaDOS and over
  its filter by `Structure`. The first group of the types another leaves out: read from the tables' structure
  attribute, so every type is in one of the two, and a group of non-structures alone, `Worker` or `BarracksUnit`, is in
  it. Singular, as `Structure` is. `Units.non_structures` reads it.
- **A unit type names what makes it, not what the tables alias it to** (#75): no `UnitTypeData.base_type`, the
  game's `unit_alias`, which aliases an adept's shade to the adept. `morphed_from` gives a form's source, and
  `equivalent_types` the group of the types a unit converts between and back.
- **`UnitTypeData.equivalent_types` is the `UnitType` group of the types a unit converts between and back** (the
  owner, 2026-11-09 and 2026-11-10, #248), such as a siege tank sieged or not: the groups of two forms, and else the
  type's own class. Not one type chosen as theirs: the owner reversed `base_form`, since which form is the base is not
  clear for every unit. Only a change made at will both ways counts: not a changeling's disguise, a creep tumor's
  burrow or a locust's flight, which it takes off into by itself and a swoop ends; not a morph that costs, as into an
  orbital command; and not a gas building on a rich geyser, another structure than the plain one.
  `UnitType.AnyChangeling`, `AnyCreepTumor`, `AnyLocust`, `AnyRefinery`, `AnyExtractor` and `AnyAssimilator` hold
  those. The groups are curated in `tools/generate_unit_types.py`, over a new enum of the same groups, and checked
  against each corpus game's morphs. A hellbat is in `AnyHellion` (the owner: one unit to a planner); read through
  `unit.type_data` alone. Named `equivalent_types` by the owner, over `forms`, `unit_group`, `type_group` and
  `form_group`. `UnitType` moved into `sc2nachos.gamedata` for it.
- **Every `UnitType` class has `types_are_equivalent`, an inherited bool** (the owner, 2026-11-10, #248): True for a
  group of two forms and for every single type, its own equivalent types, so no class reads False in a group that
  reads True, as a subclass must keep what its class promises. It replaced `kind`, a `UnitTypeKind` of `SINGLE_TYPE`,
  `EQUIVALENT_TYPES` or `OTHER_GROUP` set on each class and never inherited, which `UnitType.SiegeTank` contradicted
  in `AnySiegeTank`. A single type is already a class with an `id`, and a type's group its `equivalent_types`.
- **`techs_granted` is worked out from `morphed_from`** (the owner, 2026-11-09, #248): the tech named after a type and
  after each type back along it, over reading the game's `tech_alias`, which it matches for every curated type.
- **The tech tree holds one record per id** (#188), generated by `tools/generate_tech_tree.py` rather than worked out
  at import. An id it says nothing of reads an empty record, never `None` or a raise.
- **A buff every unit of one type wears for as long as it is listed is skipped, not curated** (#215):
  `BuffId._SKIPPED_IDS`, never a member the ids remap to.
- **A bot's data per unit is a `UnitDict`** (#200), over data on the unit, which every extension would share untyped,
  and over a data type parameter on `Unit`, which would spread through every unit event and `Api`.
- **Own and enemy stay separate classes and events**, over a selector over one class (Discussion #66), which would
  lose `OwnUnit`'s typing. Every base event is an `Any…` event NachOS never hands out itself, and "opponent" names the
  other player, "enemy" its units (#131).
- **A niche case of one spell gets its behavior documented**, never event generation made more complicated for it,
  as for a neural parasite's takeover.
- **A morph the game reports no progress for is timed from observations** (#109, the owner, 2026-11-08), over the
  step the game reports carrying out its order: from the step of the observation before the first that shows it, so
  that one step a turn is always exact. This player's structures by their order, a cocoon of either side by its type;
  an enemy's structure shows nothing, and raises. `Unit.morph_progress` gives a `Progress[T]`, one generic class for
  how far making something has got (the owner), which `InProduction` and `Research` subclass, over an optional
  `producer` on it, with their times required, over `None` for a warp-in: a warp-in is timed by how fast it rises from
  the observation before the one that first lists it, 1/256 a step for 256 steps and 1/80 for 81. A morph or a warp-in
  not seen to begin, which only a scripted first observation has, raises, with no code of its own (the owner, over
  taking it as just begun).
- **With the fog off, what the player knew stays as it was** (#163): `api.units`, `Visibility` and every event read
  as with the fog on, and the whole game is `api.all_units`, which raises `FogOnError` with the fog on, over marking
  the unseen in one list.

### The package and its data

- **Only `__init__.py` and `__about__.py` stand at the top of `src/sc2nachos`** (#205). Everything else is in a
  package, most named for the `Api` attribute whose type it holds, over nesting packages, and `_shared` imports
  nothing else of NachOS.
- **`api.data` is static**: the game's tables, read once. Anything that depends on the game's progress is read from
  the state, never written into `api.data`.
- **A build time the tables get wrong is corrected in `api.data`** (#109, the owner): the lurker's 403 steps and the
  archon's 192, measured, beside the cost overrides, over leaving their progress unknown.
- **A tile is a frozen dataclass, not a tuple** (#137): as a tuple it passed pyright as a point and indexed numpy as
  an array index. Nothing checks at run time that a point is a point: pyright catches a tile or a unit given as one,
  and only what cannot work otherwise, `in`, a grid's index and `Point`'s arithmetic, raises `not_a_point_error`.
- **Not in NachOS**: an upgrade's progress as one number, which `api.researches` holds (#131); the repair rates, each
  one division of `total_repair_cost`; a forecast of when tech is there; a getter beside `api.data.units[t]`;
  `api.enemy.units`, which stays `api.units.enemy` (#121); and the numeric helpers `clip`, `lerp`, `remap`, `damp`,
  `s_curve` and `sticky_round`, which went back to AvocaDOS (#194).
- **The demo bots are the library's examples, one for each race** (#125; the owner, 2026-11-23, after Terran's
  alone): `examples/terran_demo_bot.py`, `zerg_demo_bot.py` and, to come, `protoss_demo_bot.py`, each a whole bot in
  one file run by `run_from_command_line`, which repeats its own budget and army rather than sharing a module. Each
  beats `Computer` at `MEDIUM` in all 21 games of the pool's 7 maps against each of the 3 races, and an in-game test
  plays one. What one needs that NachOS lacks goes into NachOS first, planned with the owner one gap at a time.
- **An id the curated enums leave out raises when read** (the owner, 2026-11-23, over a fallback or catching it in
  NachOS's extensions): that is how the ids are found fast.
- **An id's member is not the game's number** (the owner, 2026-12-26: "would there be a way to add a offset integer
  to update and unit enum values, so that they can sit in the same dict without conflicts?", then "Yes, own PR"). A
  member's value is its enum's offset plus its `game_id`, so a unit type and an upgrade are two keys of one mapping.
  The offsets are multiples of 2**32, none of them zero, so that a member written into a message raises rather than
  name something else (the owner, 2026-12-26: "Keep 2**32", over offsets under 2**30, which would keep a comparison
  about 1 ns cheaper and let the game take a member for some other id); `read`, `get` and a call of the enum take the
  game's id. From the owner's review of #273, the same day: `game_id` is a property ("to disallow overwriting"),
  worked out from the value; a read stays one lookup in a mapping of the enum's own, over adding the offset as main
  did ("Keep the mapping"); and the enums get no `game_ids` method for several members ("Leave it out"). One choice
  beyond the owner's words, a member never being false, is the agent's, open to him.

### The map

- **`api.expansions` is on the api, not on `GameMap`** (#122), which stays a pure reading of the protos and knows
  nothing of units. Where a townhall may stand is measured, never taken from python-sc2's distances, and the
  blockers are every neutral unit but a resource, with no `NeutralUnit` class.
- **`api.map.pathing` stays as the game sent it at the start** (#151): the grid to route on is `api.pathing.grid`, the
  game's own, asked for lazily, over NachOS laying footprints on the terrain. `Grid`'s methods know no structures, and
  paths on a grid come from semita, a package of its own, so that NachOS ships no compiled code (#148).
- **The placement grids keep what stands apart from what is reserved** (#123): `dynamic` and `reserved`, structures
  only.
- **NachOS does not scout** (#209): `api.enemy.start_location` raises `NotReportedError` on a map with more than two
  starts until the bot calls `Enemy.assume_start_location`, and the order to take expansions in stays the bot's too.
  A `StartLocation`'s reads raise where there is none, over `None`.
- **What this player sees is one `Vision`, at `api.vision`** (#227): `in_sight`, `explored` and `last_in_sight`,
  -1 for a tile never in sight, and one read, `time_unseen`, a length of time over a tile or an area,
  `GameTime.INFINITE` for one never in sight, over `None`. Not an extension, no aliases for the old grids, and
  `api.creep` stays out.
- **A value at every map position is a `Field`** (#18, the owner, 2026-11-06): a protocol that `Grid`, one value per
  tile, and `SourceField`, circles, both satisfy, over a cell size on `Grid` (#18's own proposal) and over a second grid
  class, either of which would make `Grid` do too many things. A protocol, not a base class: the two
  share no code. Named over `Layer`, `Surface` and `ScalarField`, though "field" also names a mineral field;
  `SourceField`, each shape a source, the sources adding up, over `ShapeField`, `AreaField`, `KernelField` and others
  (the owner: snappy but accurate).
- **A rectangle holds its lower edges and not its upper ones, as a tile does** (the owner, 2026-11-14, over closed
  rectangles): the convention of graphics libraries, whose rectangles sit on a grid of pixels, so that rectangles on
  whole tiles tile, agree with their tiles, and hold a point exactly where a grid's `bounds` covers it. What an area
  hands out agrees with `in` (#249): `closest_point_to` and `random_point` answer a point the area holds, the least a
  float can move inside an upper edge, and a circle's stepped toward its center, where rounding had left about half
  its edge points just outside.

### Running, recordings and replays

- **One `run_from_command_line`** plays a ladder game when given `--GamePort` and a local one otherwise. Its own
  arguments, such as `--RealTime` and a local game's `--ComputerRace`, are named in the ladder's style, over
  kebab-case and a `nachos` prefix, and one it does not read is left for the bot (#146). The runners are functions
  taking a built api, never methods of `Api` (#147).
- **NachOS declares numpy 2.0 or later** (#193), since the aiarena ladder's bot image carries numpy 2.0.2 on Python
  3.12, which its zip does not upgrade through pip.
- **`PlaybackTransport` stays strict** (#154): `PermissivePlaybackTransport` is a sibling, never a keyword on it or a
  subclass, which would break the strict class's promise to raise.
- **A replay played back names its player**, `player_id` 1 or 2, with no default (#160). An order, a chat, a drawing
  or a camera move in one gets no special code: the game refuses it, and `play` raises.
- **The corpus is NachOS's test data, never installed with the package**: a bot records its own games for its tests,
  and makes units through `sc2nachos.testing`, importing nothing of s2clientprotocol (#196).
- **The API reference is pdoc's**, from the docstrings, over MkDocs, which links no name in plain backticks, and is
  published at each release, not at each merge (#198).
- **The tests run on several workers when asked** (#235): `-n 8` for the in-game tests and `-n auto` for the unit
  suite, as AGENTS.md says, and `-n 4` in CI and the release (the owner, over making it the default and over keeping
  CI serial). Each worker's in-game clients take ports of a block of its own (the owner, review of #235, over leaving
  `free_port`'s window and over a fix in the library).
- **A local game between two apis is `run_local` with an `ApiOpponent`** (the owner, 2027-01-02), over a runner of its
  own returning both results, which would repeat all of `run_local`'s options. Both play one `steps_per_turn`, since at
  1 and 16 the time limit read a tie for one and a victory for the other. An opponent's exception is raised, over logged
  with the victory it gave the api returned.

### Extensions

- **Extensions are the one place for opt-in features** (#201), named over plugins, which suggest changing existing
  methods. A bot hands `Api(extensions=Extensions)` its own class, which builds each extension.
- **An extension's handlers run before every handler of the bot's or after every one** (the owner, 2026-11-04, #232),
  at `EventPriority.BEFORE` or `AFTER`, which only a handler subscribed while NachOS builds the extensions takes and
  which it must take; over reusing `HIGHEST` and `LOWEST`, where an extension's `TurnEvent` handler would still run
  after a bot's handler of the turn's other events. Upgrade inference runs before the bot, and speed mining after it
  (the owner, over before it), as #231 keeps it: it sees every order the bot gives in the turn before ordering any.
- **Speed mining takes workers only through `mine`, `collect` and `release`** (#202, #208), and only at a base with a
  finished townhall of this player's at the expansion's center: no long-distance mining, and no taking over a bot's
  plain gathers by itself, which the bot's own gathers could undo.
- **Speed collecting** (#222) gives a collector both moves on the line between the centers, its trip read off its
  order, since rich gas shows no cargo. One coming out stays on its plain return until past every collector of its gas
  building going in on its move, and is taken off a move it was sent lately (the owner, review of #222): lanes,
  waypoints, the one going in yielding, and moves by the count of collectors were each measured to collect less. The
  rule holds for every race, measured with SCVs only.
- **Speed mining picks every gas building, and releases the workers costing least** (the owner, 2026-11-04, #229), so
  that a bot holds only how many mine and how many collect. `collect` fills gas buildings to two, at the expansion
  nearest the worker with one under two, nearest its center first, before a third at any, which goes to the expansion
  nearest the worker with one under three, farthest from its center (the owner, over the farthest from its townhall at
  any base). `release_collectors(count)` and `release_miners(count)` release in the reverse of the picks, one the bot
  has ordered first (the owner, over a count to keep and over a read the bot passes to `release`).
- **Speed mining lets a worker go once the bot orders it elsewhere** (#231), in that turn, reversing #201 (the owner,
  review of #229, over keeping such a worker and ranking it first in the releases), so that a number kept is true. Run
  after the bot, it reads only the orders issued to a worker in the turn, telling its hand-overs' gathers and returns
  by their kind (the owner, review of #231, over marking its orders through `Order.data`); a refused order lets the
  worker go too, as documented (the owner, over reading the refusals).
- **Speed mining is a package**, a class to a file, as upgrade inference is (#225).
- **The build planner is an extension of NachOS's own** (the owner, 2026-11-07), over a package of its own,
  `sc2nachos-planner`: a solver any bot hands its objective is in scope, as AGENTS.md's scope line now says, and the
  objective stays the bot's. The plan's decisions stand as [planner-plan.md](planner-plan.md) records them.
- **Upgrade inference is an extension** (#206), and the core always reads the levels the enemy's units report.
- **Upgrade inference reads each turn's observation on `TurnStartEvent`, and not the one the game ended on** (the
  owner, review of #234, over reading that one on `GameEndEvent` too, as #206 did): `api.enemy.upgrades` at the end
  holds what the turns showed, and the levels the core read off the last observation.
- **Upgrade inference hands out what it adds to `api.enemy.upgrades`** (the owner, 2026-11-04): an
  `EnemyUpgradeAssumedEvent` for each upgrade, an `AnyUpgradeEvent`, at once as it reads, and none for what the bot
  assumes or for the levels the core reads.
- **Speed upgrades read off how fast enemy units move**, built in #226 (the owner, 2026-11-04, one question at a
  time). The rule the owner asked for is the simplest code that is right at least 99.9% of the time, cheap in the hot
  loop and with few code paths:
  - An option of `UpgradeInference`, on by default (the owner, over always on and over an extension of its own),
    `include_speed_upgrades` (the owner, planning step 3, 2026-11-04, over `speed_from_movement` and `from_movement`).
  - The rows give 12 upgrades a speed. Charge stays read off its buff, and the other ten are read off movement:
    Metabolic Boost, Glial Reconstitution, Centrifugal Hooks, Muscular Augments, Anabolic Synthesis, Pneumatized
    Carapace (overlord, transport overlord and overseer), Hyperflight Rotors, Gravitic Boosters, Gravitic Drive and Flux
    Vanes. Tunneling Claws, the twelfth, is open (below).
  - Each enemy unit of the types those ten speed up keeps a window, where and when it began. It begins again when the
    unit is not visible, is on another side than when first seen, has no `velocity` after a gap in the observations (a
    transport, a nydus, out of sight), or wears an acceleration zone's buff. A burrowed roach does not vote: its
    unupgraded speed is 0, so one standing still would vote against Glial Reconstitution. A hallucination votes as the
    unit it copies, since it moves at its owner's speed, upgrades included (the owner, planning step 3, over leaving it
    out, which would only drop votes).
  - A window of about a second compares the distance covered with two predictions, without the upgrade and with it,
    each summed step by step at the speed for the ground the unit stood on: Zerg ground types count creep too (the
    owner, over measuring off creep only), from a table measured in game, since the rows hold no creep speed. Where the
    distance falls between the two, as `u`, 0 without and 1 with: within `x` of 1 is a fast vote, within `x` of 0 a slow
    one, anything else none (the owner: within a small tolerance of the expected upgraded speed, over faster than
    allowed). With `x` below 0.5 the bands never overlap. A window does not vote where the two predictions are closer
    than the measured precision can tell apart, as for an ultralisk on creep, which Anabolic Synthesis speeds by only
    3% (tool `sweep_movement`).
  - A slice is the votes of one upgrade's units in one window's steps, on the one clock, and the first with a fast
    vote assumes the upgrade for good, from the game's first step (the owner, 2026-11-04, after #233). It reverses the
    score #226 built, which `git show 5ab07a2:.claude/plans/next-steps.md` holds in full: the probability that the enemy
    has the upgrade, by Bayes' rule on each slice from a floor of 1%, assumed at 99% and forgotten below 50%, the three
    arguments of `UpgradeInference`, and no vote before the earliest the upgrade could finish. By the rule of three over
    every slice the replays gave (#224), none of the 69,452 from an enemy that lacked an upgrade had a fast vote, after
    the earliest it could finish, and none of the 33,558 from one that had it only slow ones, so forgetting never
    fired. Before the earliest finish is unmeasured, where the owner judged a wrong assumption very unlikely; tool
    `replay_movement check` counts it. In #224, no wrong assumption in 433 playbacks, below 0.7% a playback. One fast
    vote counts beside any number of slow ones: the units of a slice move as one, and one with the upgrade can keep pace
    with slower units, as the one wrong vote of #224 did beside two fast ones, while one without it never moved
    steadily at the faster speed. A bot that wants one gone calls `Enemy.forget_upgrades`.
  - The window's length is an argument of `UpgradeInference`, `speed_window`, a `GameTime` of 22 steps by default
    (the owner, 2026-11-04, over `speed_window_steps`), and so is the band, `speed_tolerance`, 0.05 of the gap by
    default (the owner, review of #234), above 0 and below 0.5 so that a unit counts only nearer its speed with the
    upgrade: the replays checked these defaults alone.
  - Left out, as the checks above cover them: guards for a reaper's grenade, a force field, a falling tower, Graviton
    Beam, a hydralisk's lunge and the facing. One comes back only if the replays show the checks miss it.

### Kept as they are

Code the owner chose to keep as it is, which a review could otherwise propose to change.

- **A few nanoseconds are not worth a second code path or a duplicated check** (#175): "I don't think we need to
  chase 20 ns".
- **`UnitTypeData.build_time` is a stored field beside `_unrounded_build_time`** (#189), over a property derived from
  it, which built a `GameTime` at every read.
- **Speed mining's `_is_returning(order)` stays** (#208), over `OwnUnit.is_returning`, some 8 times slower.
- **Speed upgrades' cost a turn stays as measured** (the owner, step 4 of #226), 6.9 µs a turn over AvocaDOS's recorded
  games, over reading creep a tile at a time without the map, some 11 µs on a Zerg turn, and over walking `api.units`
  without building `api.units.enemy`, 1 or 2 µs: about a tenth of the rest of upgrade inference.
- **The fog-off view has no guard against `id_provider` giving an id a unit already holds**, since no path to it was
  found, and copies each fog-off observation whole (#163).
- **`playback` names a `ReplayPlayback`, and `game` a `GameProcess`** (the owner, #176, 2026-11-04), over
  `replay_playback` and `game_process`, which the rule that a name follows its class would give.
- **A circle's nearest and drawn points step toward its center until `in` holds them** (the owner, review of #249),
  over shrinking the distance by a margin, 0.13 µs a call cheaper but sufficient only as far as measured.

## Next

- **A local game between two bots**, in three steps (the owner, 2027-01-02). Step 1 is done, #306: `run_local` takes an
  `ApiOpponent`, both apis in one process, each on a client of its own ("Running, recordings and replays" above). Next:
  - Step 2, in AvocaDOS once a release carries step 1: its fight bench plays through it, in place of a game it sets up
    itself. Its results must stay within their error. `tools/_sandbox.py` stays as it is, as it drives clients with no
    api.
  - Step 3, to plan on its own with the owner: two bots, each in a process of its own, as a bot playing itself or an
    older version takes. NachOS would start both clients, create the game and run each bot's command with the ladder's
    arguments, and stop the one left over. Open: how it learns the result of a bot that writes no `--ResultFile`.
- **A template for NachOS bots**, a GitHub template repository, planned in [bot-template-plan.md](bot-template-plan.md)
  (the owner, 2026-12-29: "Yes, plan it"). The zip builder and the release workflow move into NachOS and the upload into
  aiarena-api, so that the template and AvocaDOS call the same code. Each of its "Open" is settled with the owner before
  the step it belongs to. Step 1 is done: aiarena-api 0.2.0 has `aiarena-api update-bot`. Step 2, the zip builder, is
  merged as maxnus/NachOS#294; step 3, the release workflow, as maxnus/NachOS#296; NachOS 0.12.0 carries both. Step 4,
  the template repository, is done: maxnus/nachos-bot-template (2026-12-30). Step 5 is done: AvocaDOS releases on the
  shared workflow, on Python 3.12, merged as maxnus/AvocaDOS#113. Step 6, the README's pointer to the template, is
  merged as maxnus/NachOS#300. Steps 7 to 10
  move AvocaDOS's nightly ladder check, which reports its crashes as issues, into aiarena-api and NachOS, for the
  template too (2026-12-30, the owner: "Plan it"), their Open 8 to 12 settled. Step 7 is done: aiarena-api 0.3.0 has
  `aiarena-api bot-games`, merged as maxnus/aiarena-api#5. Step 8 is done: NachOS 0.13.0 has the check, in
  `sc2nachos.aiarena` beside the zip builder, merged as maxnus/NachOS#299. Step 9 is done: the template runs the check
  each night, merged as maxnus/nachos-bot-template#1. Step 10 is done: AvocaDOS checks its ladder games on the
  shared check, merged as maxnus/AvocaDOS#115, so every step of the plan is done.
- **Matching sent commands against reported orders**, to plan with the owner, now that #265 is on main with the
  command vocabulary and the unit's three reads of its commands (above): a command stops being pending once the unit
  shows it, the window kept as a ceiling for what never shows as an order (a stim's buff, a MULE, a rally, a move
  finished within the turn).
- **Toward 1.0** (proposed 2026-11-22, when the owner asked whether NachOS was ready): first, in #258, `py.typed`
  (mypy read none of NachOS's annotations), Python 3.14 in CI, and the ids AI Arena's replays had shown raising, a
  creep tumor's own burrow and the collapsible towers' buffs, beside which ten playbacks every step of five games, three
  of them Zerg against Zerg, found no id left out. Decided since (above): uncurated ids keep raising, and a demo bot for
  each race. Still to plan with the owner, one at a time (proposed, not decided): a quiet period on a 1.0.0rc1 with no
  breaking change, since five of the nine releases since 0.1.0 broke a bot's code; a wider sweep of the season's
  replays of every race for the ids left, which checks too whether a changeling's disguise or a locust's take-off, made
  by the game as a tumor's burrow is, shows as the unit's order (review of #258); what 1.0 promises, `protocol`,
  `testing` and the extensions included or not, and how a rename goes after it; semita, alpha and required as
  `>=0.2.1` with no bound; and `needs_power` and the self types for energy, cargo and detection (section 1), which
  would break a bot if they came after.
- **The demo bots** (above), a pull request a bot, in this order (the owner, 2026-11-23):
  1. Done, #259: `zerg_demo_bot.py`, and `demo_bot.py` renamed `terran_demo_bot.py`. Each won all 21 games against
     `MEDIUM` (2026-11-23, build 75689). The Zerg bot's tumors wait out the 289 steps after their burrow before they
     plant (`docs/reference/game-behavior/units.md`). Found playing it, to plan with the owner, neither stopping it:
     - Speed mining's return refused with `CANT_FIND_DROP_OFF`, over and over, for a drone carrying minerals 6.3 from
       a finished hatchery of its own with no enemy near: 14 to 85 refusals a game in 4 of the 16 Zerg games on
       PylonAIE whose refusals were counted, and none of the 54 elsewhere nor the Terran bot's 21; from 5:44 and 7:09
       in the two whose steps were logged.
     - A creep tumor refused a plant with `CANT_BUILD_LOCATION_INVALID` at sites beside a base, where
       `api.placement.nearest_free(CREEP_TUMOR, ...)` found them free: (59.5, 117.5) on MagannathaAIE, 3 below the
       expansion center at (59.5, 120.5), 35 and 39 times in 2 of 6 games there while the bot ordered a refused tumor
       again, and 89 refusals of a site not logged in a third; and once each, (54.5, 124.5) beside a mineral field on
       MagannathaAIE, (92.5, 149.5) on PylonAIE, 1 from the drone above, and (116.5, 111.5) on UltraloveAIE.
  2. Power in the placement grids, in a pull request of its own, #260, open, that measures what the game requires
     (section 1), which also settles `needs_power` before 1.0.
  3. `protoss_demo_bot.py`: probes, pylons, gateways and a cybernetics core, zealots and stalkers trained at gateways
     with no Warp Gate research, and chrono boost on the nexus.
- **The build planner**, a phase at a time, as [planner-plan.md](planner-plan.md) orders them: after phase 1, playing it
  in AvocaDOS against this checkout, then replanning in a background process. Its "Open" holds what phase 1 found for
  the owner to settle: a wide reward's item set, which is not solved in 3 seconds, the count-form cut, and workers
  per base, which the owner wants to come back to. Its
  3-second exit is met since its grid was cut to a worker's build time. A step to plan with the owner first: the
  planner's state counting what the commands not yet shown make, so that a bot need not wait for
  `Planner.has_production_not_shown()` to be false before it plans (the owner, 2026-12-26: the check now, the state
  later).
- **A value that depends on the game time is a `TimeDependent`**, planned with the owner 2026-11-24, after the planner's
  loss rate (#239) raised it (the owner: "Maybe we need to have a think about how we make TimeSeries
  better in a separate session then, so that this can become the standard way of expressing time dependence. For example
  we could introduce a protocol (similar to what we did with Field) and have multiple implementation, one via a dense
  array (as it is now), one as interpolated points and one as a callable."). Each point below is his choice of that day:
  - **The protocol is one call, `rate(time)` for a value and `rate(times)` for an array of them through numpy**, and
    nothing else. He first chose two named reads, `value_at` and `values_at`, as a `Field` has ("A", over a plain
    callable with no read of many times), then added the call ("I would suggest adding __call__ to the protocol, so
    that every TimeDependent class is also a callable and the loser callable spelling can be used in places where we
    only need this functionality. I like the decorator too, though."), and then made it the only read ("I wonder if we
    should also accept a sequence of times in __call__ (and default where it applies) and get rid of value_at and
    values_at?", then "Ok let's do A"). So it parts with `Field`, whose reads are named. Sum, smallest, largest and
    rate of change stay off it: a moment is a whole step, so the values at every step of a range give them exactly.
    Measured over the 6720 steps of 300 seconds: a recorded series read by one numpy index takes 0.008 ms and a
    `GameTime` and a call a step 2.4 to 2.6, and values joined by `numpy.interp` 0.014 ms at once and 2.0 a step.
  - **The names**: `TimeDependent` the protocol, `TimeSeries` the recorded series as it is, `TimeCurve` a few values
    joined between their times, `TimeFunction` a function's wrapper ("TimeDependent and TimeFunction are good. I don't
    like InterpolatedValues", then "Let's use TimeCurve", over `TimeProfile`, `SparseTimeSeries` and
    `InterpolatedTimeSeries`). Over the protocol taking the name `TimeSeries`, which no bot could then build with
    `TimeSeries.empty`. The planner calls a term's worth by count its curve, so its docs keep the two apart.
  - **A time not covered raises `IndexError`, or reads the `default` the read was given** ("I think it's more elegant to
    give a default or fallback value when reading from the object. E.g. we would add a keyword argument to value_at."),
    a keyword of a recorded series's call alone, the one kind with times it does not cover, and no part of the
    protocol: first on the protocol, for all three kinds ("A"), then taken off it in the review of #261, 2026-11-25
    ("Do we really want to have the default in the protocol at all, if not all classes actually use it?", then "Yes,
    series alone"), a curve and a function having accepted one and never read it. So a consumer of any `TimeDependent`
    gives no fallback: it meets the `IndexError`, or takes a `TimeSeries`. A read of many times reads it at each time
    not covered, and raises `TypeError` for `None`, which an array of numbers cannot hold. `TimeSeries.at` is removed
    ("A"), being `series(time, default=None)`, which breaks a bot's `series.at(time)`. Over an `outside` value held by
    the series, as `Grid.with_outside` has, which every copy, slice and sum would carry.
  - **A recorded series keeps its indexing** ("Ok let's go with A"): `series[time]`, the one read the call also gives,
    a range as a new `TimeSeries`, and its writes. Over removing `series[time]`, which would leave a container written
    by index and not read by it. Its `start_time` becomes `start`, the constructor's argument too ("Btw the property
    should be just `start` not `start_time`"), and its `last_time` becomes `end`, still the time of the last value
    recorded ("Having start and last_time is a bit asymmetric  I think", then "A"), which a range leaves out as a slice
    leaves out its end. Over an `end` a step after the last value, where `series(series.end)` would raise, and over
    `first_time` and `last_time`. Both renames break a bot reading them.
  - **A recorded series reads a time between two steps at the lower step** ("I think for a series, a time between two
    steps should either use the lower one or raise.", then "A"), where it read the nearest: the value as of that time,
    each held from its step until the next, as a curve's `STEP` holds one. In the call, `series[time]`, both ends of a
    range and `derivative_at`'s time. Over raising, which a read a second back, 22.4 steps, would always meet. `append`
    still raises for a time between steps, and a length, a filter's size or a window, still rounds to the nearest. No
    bot's code breaks, and about half its reads between steps move a step earlier.
  - **A `TimeCurve` holds its first value before its first time and its last after its last** ("A"), so it covers every
    time. Over not covered there: the default is the reader's, and a curve handed to the planner is read by the planner.
    It is pairs of a `GameTime` and a value, the times strictly rising, not changed once made.
  - **A value is of any kind, not a number alone**, the owner's review of #261, 2026-11-25 ("Do we really want to
    restrict this class to floats? In principle anything that supports addition (and subtraction?) should work, such
    as `Resources` right?" and "Why does T need to be a float", then "A: any value", over the curve staying floats
    until a bot needs more). The protocol and `TimeFunction` take any value. A `TimeCurve` takes numbers, held as
    floats, or values that add, subtract and multiply by a number: `Resources`, a `Cost`, a `Point`, a `GameTime`.
    The protocol of those is `SupportsVectorArithmetic` (the owner, 2026-11-25: "SupportsInterpolation is a bad name,
    alternatives that are more descriptive or math motivated?", then "SupportsVectorArithmetic", over
    `VectorArithmetic`, `VectorLike` and `Interpolable`): the three are what a vector space asks, which a later cubic
    mode needs no more than. It is defined in `_shared`, being nothing of the game time's ("should this not go into
    `_shared` or somewhere more central?"), and public from `sc2nachos.gametime`, where its one user is. A recorded
    series stays numbers, being a numpy buffer with a mean, filters and a derivative. Many times of values that are no
    numbers give an array of objects, a value each. Measured over 6720 steps: a linear curve of `Resources` 3.2 ms, of
    floats 0.015, as before; a function of `Resources` 1.6 ms, of floats 0.99, where it took 0.91.
  - **A curve joins its values by its `interpolation`, an `Interpolation`**: `LINEAR`, the default, or `STEP`, each
    value held from its time until the next ("The advantage with the enum is that we can add more modes in the future.
    E.g. cubic spline interpolation", then "Let's call it STEP", over `HELD`, proposed since a step is a game step
    here). Over lines alone with a time given twice as a jump. A cubic mode waits for a bot that needs it, and for the
    choice between a plain spline, which overshoots, dipping below 0 through 0, 0 and 0.004, and one that does not.
  - **A consumer takes a `Callable[[GameTime], float]` or a `TimeDependent`, case by case**: the first where it reads
    a value at a time, which a bare function passes as too, and the second where it reads many at once. `TimeFunction`
    wraps a function, as a decorator too, calling it for each of many times. Over a consumer taking a `TimeDependent`
    alone. A consumer that reads many at once cannot tell a bare function from a `TimeDependent` before it reads, so
    it checks what comes back and names `TimeFunction` in its error; pyright refuses the function before that.
  - **The planner's `loss_rates` take `float | TimeDependent[float]`**, read by one call with every step ("B", over a
    callable read a step at a time), so a function there goes in a `TimeFunction`. A term's `time_factor` and
    `count_factor` stay `Callable[[GameTime], float] | None`, read once an interval, which a curve or a series passes
    as.

  - **Smaller points of the build** ("OK build it", to these as proposed): many times are a sequence of `GameTime`s or
    a numpy array of steps, as a field's `values_at` takes points or an array of them; a curve reads the time as
    given, and a function is handed it; `__call__`'s docstring says `@public`, without which pdoc leaves a name with a
    leading underscore out of the API reference, where the word then shows only in the source it prints; one test
    probes all three kinds, `test_time_dependent.py`; and `docs/time-dependent-values.md`.

  Two steps:
  1. Done in #261: the protocol and its three kinds, in `sc2nachos.gametime` with `Interpolation`. A bot changes
     `series.at(time)` to `series(time, default=None)`, `start_time` to `start` and `last_time` to `end`, and about
     half its reads of a series between two steps move a step earlier: for the release's notes. Not decided, and built
     the plainest way: a curve refuses a number not finite, or further from the one before it than a float holds; many
     times given as an array with no dimension still give an array; `GameTime` has no public lower step, the series
     flooring its `steps`. With values of any kind: a curve asks its values to add, subtract and multiply in every
     interpolation, `STEP` too, which needs none of it, and works out the value halfway between each two as it is
     made, refusing two no line joins, as a number and a value that is none; a value that is no number is not checked
     for being finite; a numpy boolean counts as a number.
  2. Done on #239, and gone again with the loss rates (the owner, 2026-12-25, planner-plan.md's Open 21): the
     planner's `loss_rates` took a number or a `TimeDependent[float]`, read by one call with every step of the plan;
     [planner-plan.md](planner-plan.md)'s Open 17 holds what a function not in a `TimeFunction` and a series too short
     for the plan raised, and what was measured.
- **Fields** (#18, above), planned with the owner 2026-11-06, a pull request a step:
  1. Done in #238: the `Field` protocol, in `sc2nachos.geometry`, and `Grid` satisfying it. A field reads
     `value_at(point)`, `min` and `max(within=area)`, `argmin` and `argmax(within=area)`, and `gradient_at(point)` (the
     owner: a value at a point, or the max or min within an area, and gradients; `value_at` over `__getitem__`, and
     `argmin` and `argmax` in #238 over later, review of #238). `grid[point]` stays beside `grid.value_at(point)`. A
     grid's max and min within an area read every tile the area overlaps, a tile it only touches at an edge or a corner
     left out, so a tile's own rectangle reads that tile alone; a tile beyond the grid reads `outside`, and raises
     `IndexError` without one (the owner, over clipping to the grid, as `grid[area]` does); an empty area raises
     `ValueError`. A grid's `argmin` and `argmax` answer a `Point`, the center of the extreme tile, the lowest address
     on a tie, which `within` may not hold (the owner, second review of #238, over a point of the area inside the tile,
     which each shape picked by its own rule, and over the middle of the part the area covers), and `argmin_tile` and
     `argmax_tile` answer the `Tile`, with or without an area (the owner, over `Tile` from `argmin` without an area,
     and over the field naming its own reads). This breaks `grid.argmin()`, a `Tile` until now, for the release notes.
     Its gradient is the central difference across the tile's neighbors, per map unit, a `tuple[float, float]` (the
     owner, over `Point`, which is a position, and over `tuple[T, T]`, since an integer grid's slope can be 1.5); a
     neighbor beyond the grid reads `outside`, the difference one-sided where there is none (the owner, over raising);
     a grid of booleans raises `TypeError` (the owner, over reading 0 and 1), at run time only: a self type ruling
     booleans out would make a boolean grid no `Field` at all, or need a second protocol for the gradient (the owner,
     review of #238, over both and over a deprecated overload).
  2. Done in #249: `SourceField`, circles alone (the owner, review of #249, reversing circles and rectangles: no bot
     needs a rectangle yet), each with a value, summed where they overlap (the owner, over the largest), and 0 beyond
     every circle, of floats alone (the owner, review of #249, over booleans or-ed, which a bot writes as circles of
     1.0: whether `max` reads above 0 is as exact, and a read over a unit's circle some 6% slower). A bot builds one by
     `add_circle(center, radius, value, *, edge=Edge.SHARP, edge_width=0.0)`, so it is mutable (the owner, over one
     built whole and frozen from a list of sources; since #254 it can also start from a list, below), and named for its
     shape so that `add_rectangle` can follow (the owner, review of #249, over `add`). It took a `Circle` until #254
     (the owner, review of AvocaDOS #99: the call spelled the circle twice, and the field never kept it; over `value`
     keyword-only, though a radius and a value side by side can be swapped). Since #254, the field holds and hands out
     `CircleSource`s, a public frozen dataclass of a `Circle`, a value, an edge and its width, checked as it is made,
     `dataclasses.replace` included, and holding private copies of what the reads compare, the center's x and y, the
     radius and the squares, worked out as it is made (the owner, review of #254, over two records, a public one built
     on demand and a private one the reads looped over, and over a center and a radius in place of the `Circle`): a
     circle added 1.68 µs against 1.16, iterating over 10 0.19 µs against 6.91, the reads unchanged. `len(field)` counts
     its circles and `bool(field)` raises `TypeError`, as a grid's does, since whether a field holds a circle and
     whether it reads anything differ for circles of 0 or ones that cancel (the owner, 2026-11-16, over truthy when it
     holds one, as `Units` is, and over a `circle_count`); iterating hands out its `CircleSource`s in the order added
     (the owner, over tuples and over waiting for a caller); and `clear()` removes every circle, as `UnitDict.clear`
     does (the owner, though building a new field takes 0.10 µs). Also since #254, the owner's further asks
     (2026-11-16): `SourceField(sources)` holds `CircleSource`s, with no spacing since #255, so `SourceField(other)`
     holds another field's circles, reversing #249's field built by `add_circle` alone (over `sources=` keyword-only);
     `copy()`, a new field of the same circles, which a circle added to either leaves out of the other; `a + b`,
     `a - b`, `-a`, `k * a`, `a * k` and `a / k` each make a new field, a sum holding both fields' circles, a number
     scaling each circle's value, with no in-place `+=`, so a field one reader holds never changes under it (over
     `combined_with` and `scaled`, as `Units` has); `transformed(transformation)` remakes each circle, a `CircleSource`
     from a `CircleSource`, its value, circle or edge (the owner, review of #254, over `with_values`, `with_radii` and
     `with_edges`, and over values alone); and `sources_reaching(area)` lists the circles the reads over an area take,
     in the order added (over a field of them). No helper adds a disc blurred by a Gaussian (the owner: a caller gets as
     much from a smooth circle's parameters, and nothing makes the blur a better choice a priori).
     A circle holds its value out to half its `edge_width` inside its edge, falling to 0 as far beyond, so a constant
     circle, a cone and a threat fading near its range are one code path (the owner, over two kinds of circle). The edge
     lay inside the circle until #254, so the circle was all the ground the field reaches and an edge as wide as the
     radius made a cone, and is named for its width, `falloff` until #253 (the owner, review of #249, over
     `full_within`, `inner_radius` and a ramp beyond the circle, which reaches past the shape given and has no cone).
     Since #254 it is centered on the circle's edge, half the value on it, so the field reaches half the width beyond
     the circle (the owner, 2026-11-16, reversing #249, and over an edge beyond the circle, full throughout it): the
     radius stays the circle's size whatever the width, as antialiasing and signed-distance shapes soften one; no width
     is too wide, one wider than the circle leaving no point with the whole value and lowering its peak, as blurring a
     small disc does; and an edge as wide as the circle makes a cone reaching twice its radius. Since #253 an
     `Edge` says how it falls, set on each circle (the owner, 2026-11-15, over once for the field and over a field's
     default each circle may override): `SHARP`, at once, the default, taking no width, or across the width `LINEAR`,
     evenly, or `SMOOTH`, by the smoothstep `t²(3 − 2t)`, its slope easing to 0 at both ends, each needing a width above
     0, so that no read divides by 0 (the owner, review of #253, over a width of 0 making any edge sharp and over
     `edge=None`), and no other sloping kind (the owner, over smootherstep too, and over a disc blurred by a flat disc,
     the one whose peak drops for a small disc as a Gaussian blur's does, at some 6 times the cost), named `edge` and
     `edge_width` (the owner, over `falloff` and `falloff_width`, and over `decay` and `falloff`). Against AvocaDOS's
     threat grid, a disc blurred by a Gaussian of σ 1, each edge at its best width comes within 0.06 to 0.14 for a
     radius of 2 and up, and neither keeps a small disc's lower peak; a smooth edge costs 10 to 20% more in a read over
     an area, and nothing more at a point (2026-11-15). Its gradient is exact. Its max and min within an area are read
     at points at most `spacing` apart over the area, a keyword of each read over an area, 0.1 by default (the owner,
     2026-11-17, #255, reversing #238's spacing set on the field, 0.25 by default: how finely to read is the read's to
     choose, two readers of one field may want different, and a sum of fields had to pick one; review of #249, over
     `resolution`, which reads both ways, and of #255, over `sampling`, which names the method and not the distance;
     its default one private constant, `_DEFAULT_SPACING`, the owner), and at the area's point nearest each touching
     circle's center: where every circle's value is positive, exact in whether `max` reads above 0 and in the largest
     value of one circle alone, and up to the spacing off for the rest, min included (the owner, building it, kept the
     rule and had the plan's "exact for booleans and for one shape" corrected). Every point read is one the area holds,
     as `in` has it (below), so a circle touching only an edge the area leaves out reads nothing, as a grid leaves out a
     tile touched only at an edge; ties go to the lowest x, then y, as a grid's go to the lowest address. Measured
     2026-11-14: a read over a unit's circle costs some 30 to 55 µs where circles reach it, against a grid's 4 to 8, and
     1.5 to 3 where none does. Since #252, `max` and `min` read 0 at once from a field of no circle, and where one
     circle reaches the area alone, read the area's point nearest its center alone when that holds the answer, as for
     the largest value of a positive circle: an empty field's read over a unit's circle 0.40 µs, from 1.28.
  3. AvocaDOS takes its effect threat, biles, storms and reapers' grenades, as a `SourceField`, each unit reading the
     max within its own circle, and reads its melee grid apart, `melee_effect_threat` gone; it flees to the tile of
     least melee threat plus the field's value at its center. Prototyped on its branch `ccr-614226b3-szxe0s`, to take
     0.5.1. Over its seven recorded games, played through the bot, the step avoiding effects took 290 µs a step with
     #252's return from an empty field and the melee grid read first, against main's 304 in runs interleaved with it,
     where it took 313 against 286 with neither. A storm on 20 marines takes 78 µs to build and read, a grid of the
     map's tiles 29, and several effects overlapping a clump some 0.5 ms more than the grid, since a marine two circles
     reach reads the spaced points: the owner accepted it (2026-11-14), over reading each unit's center alone, which
     misses a unit whose body alone is in an effect, and over a read in NachOS of whether any circle reaches an area.
     The field finds 16 marines in that storm, the grid 13, and a bile on a tile's corner, which covers no tile's
     center. Its splash zone waits: `squad_splash_spacing` is 0, so only the debug overlay reads it. #99, open, takes
     0.7.0, and with it the owner's review of its first version: its smoothed strength grids, melee threat, threat and
     support, become fields of smooth circles, what #253's edges were for (the owner, 2026-11-16, over keeping them
     grids). A disc of radius R blurred by a Gaussian of σ 1 comes within 0.06 of a smooth circle reaching R + 2, its
     edge the lesser of 4.2 and R + 2 wide, centered on a radius of R + 2 less half that width, about R from R 2.2 up,
     and the value times the blurred disc's peak, 1 − exp(−R²/2), for R from 0.5 to 15, and within 0.017 to 0.025
     fitting each R alone (2026-11-16, worked out in #253's terms, an edge inside a circle of radius R + 2). The field
     reaches R + 2, where the smoothed grid reads above 0 out to R + 4, its filter's truncation: 373 tiles for 10
     zerglings, against 31 in their circles.
     That fit is a starting point, not a target: the owner, since the smoothed grids' values were never evaluated as
     best either, so the circles' radius, width and value are AvocaDOS's parameters to tune. The melee threat first, in
     #99, a field read as a field, a unit's check at its position and a flee at its tiles' centers, with no grid drawn
     from it (the owner, 2026-11-17, over drawing it onto the map's grid every 4 steps: its field holds 0 to 3 circles
     on average in the recorded games, so a point read off it costs less than a grid lookup); its reach R + 2 at first
     (the owner, over R + 4, as far as the blur read above 0, and over a threshold), then, in the owner's review of
     a3463ca, a unit's strength out to its attack range and radius, falling smoothly to 0 as far beyond as it moves in
     0.5 s at its speed where it stands (the owner, over 0.25 and 1 s, and over a width as a share of the reach), which
     AvocaDOS works out until NachOS has it (Next); a flee's ties between tiles of equal threat broken down the field's
     slope at the unit (the owner, over the lowest address, farthest, nearest, toward the squad, its support or the main
     base, as measured in #99), and its two threats read as one field (the owner, over that field's `argmin`, which
     breaks ties by address and knows no pathing). Threat and support in a pull request of their own, after #99, since
     paths and grid arithmetic read them, and points in some 20 places.

  Done in #254: `SourceField.to_grid(rectangle)`, the grid over the tiles `Grid.cropped` takes of the rectangle, each
  holding the field's value at its center, for paths and grid arithmetic (the owner, review of AvocaDOS #99, over the
  largest value within each tile, which spaced reads would cost some 30 to 50 µs a tile, and over `to_grid(like=grid)`).
  It came ahead of the public tile rules it was to be planned with (second review of #238), since it returns no
  `TileSet`. Each circle adds its values over the tiles its bounding box overlaps, 17 to 33 µs a circle over a map of
  200 by 176 tiles, 80 circles in 1.4 to 1.5 ms, where smoothing that grid alone takes 0.56 ms; over a 4 by 4 area,
  18 µs with one circle near and 0.7 ms with 40, where a prototype working every tile against every circle at once took
  52 to 74 µs but 26 ms over the map with 40 (2026-11-16): not built, since AvocaDOS reads many circles over a small
  area off a grid drawn once.

  Later, when a bot needs one: rectangles in a `SourceField`, by `add_rectangle` (the owner, review of #249). And public
  tile rules returning `TileSet`s: every tile whose center an area holds, as `tiles()` gives, every tile it overlaps,
  and every tile it holds whole once a use shows; `TileMask` stays private (the owner, second review of #238, over the
  rules now, a public `TileMask` and conversions, and leaving all private).

  Done in #254: `values_at(points)` on the `Field` protocol, a sequence of points or an (n, 2) array in, a numpy array
  out, on `SourceField` and `Grid` alike (the owner, 2026-11-16, over `SourceField` alone and over a list of floats). A
  field's is a numpy pass a circle, `_values_at`, as its reads over an area take, and agrees with `value_at` to the last
  bit. Measured 2026-11-16, best of 9: 16 points and 40 circles 348 µs against 55 looping `value_at`; 100 and 10, 89 to
  161 against 101 to 109; 1,000 and 10, 166 against 1,420; 10,000 and 40, 2.7 ms against 34. A pass working every
  point against every circle at once, its columns summed circle by circle so that it agreed to the last bit, took 94,
  49, 280 and 23,417 µs: quicker for a few points and many circles, as a read over a unit's circle has, slower from
  some hundreds of points, so not built. A grid's from an array 16 µs for 100 points, from a list of points 44, against
  54 looping `value_at`.

  Also later, only if a bot reads scattered tile sets often (the owner, review of #238): a grid reading a `TileSet` by
  its addresses rather than its cached mask. It pays only where the set fills little of its bounding box and that box
  lies on the grid, so it needs a second read path, chosen by fill, and addresses sorted by x, then y. Measured
  2026-11-06 on a 160 x 140 grid, mask against addresses: 16 scattered tiles 7.2 against 2.8 µs, 200 scattered 10.6
  against 5.2, two clumps far apart 7.1 against 2.9; but 134 compact tiles 3.5 against 3.6, 1,000 compact 5.5
  against 7.9, a block of 5,000 7.5 against 26.7. Checking each tile against the grid's bounds, which a set reaching
  past it needs, takes the gain away.
- Two miners of a field may meet head on, both on their moves, as two collectors of a refinery did before #222
  (unmeasured): a sweep of one and two SCVs a field, on plain gathers, speed mined and with the yield, to plan with
  the owner. The yield goes into `mine` only if it is measured to mine more.
- **A unit's speed where it stands** (the owner, 2026-11-18, after AvocaDOS #99 worked out its melee units' speed
  itself): `Unit.speed` counts the creep under the unit and the buffs it wears, and `Unit.base_speed` is what `speed` is
  now, its type's with its owner's upgrades, for planning a path, which creep changes tile by tile (the owner, over
  `speed` kept and a new `current_speed`, and over one `speed`). The owner's reviews of #256 reversed the names (step
  3): `Unit.current_speed` counts them, and `speed_with(buffs=False, on_creep=False)` is the old `speed`, which is gone,
  so that a bot reading it fails rather than reading creep and buffs unawares. It covers creep for every Zerg ground
  type, and stim, concussive shells, time warp, a fungal and the inhibitor zone (the owner, over creep first and over
  only what is measured): the rows hold none of them, and only five types' speeds on creep (above) and time warp's 0.6
  are measured. A step at a time:
  1. Done: `tools/sweep_movement.py` measured each in game (sc2 runs 44272083769, 44273048633 and
     44278966397), and `docs/reference/game-behavior/units.md` holds it, under Moving. Creep makes most Zerg ground
     units 1.3 times as fast, a locust 1.4 and a queen 2.66, a drone, a broodling and a changeling no faster, and
     Muscular Augments and Anabolic Synthesis add less on it, so a type's speed on creep is a measured table, not a
     factor. Stim makes a marine and a marauder 1.5 times as fast; concussive shells, but on a massive unit, make one
     0.5; an inhibitor zone 0.65, a time warp 0.6 and a fungal 0.25, which roots nothing, each flying or not. In #256,
     after the owner asked why a medivac's afterburners went unmeasured, the buffs a unit puts on itself: afterburners
     1.7 and a hydralisk's lunge 2, factors, and a void ray's prismatic alignment and a zealot's charge, which set the
     speed to a share of the type's before upgrades, 0.75 and 3.3 (the owner pointed to Liquipedia's 5.95 and 25%,
     which agree). Not measured: an acceleration zone and a flying inhibitor zone, which the game does not make, and
     these four with anything else.
  2. Decided with the owner (2026-11-18): a unit out of sight reads its speed with the creep where it was last seen,
     and no buffs, which last seconds (over its last buffs and over raising); a type's speed on creep is public,
     `UnitTypeData.creep_speed`, which `with_upgrades` updates as it does `speed`, and on `Unit`, with the owner's
     upgrades, which upgrade inference reads where it holds a private table (over `UnitTypeData` alone and over
     private); and two modifiers at once are measured before `speed` counts them (over multiplying them unmeasured and
     over the strongest slow alone): stim with concussive shells or an inhibitor zone, concussive shells with a zone,
     creep with each slow, and a fungal with a time warp. Measured (sc2 runs 44280840577 and 44280846865): every pair
     multiplies, to within the rounding of a step's distance, so `speed` is the speed on creep or off times each buff's
     factor.
  3. Built: `UnitTypeData.creep_speed`, from the table measured in step 1, which `with_upgrades` updates;
     `Unit.current_speed`, which multiplies the speed on creep or off by each buff's factor, in sight, and reads the
     creep of the turn off the game's state, which decodes it once an observation and only for a type creep speeds up,
     through a point test the tracker is made with (the owner's review of #256, over a setter and a grid that may be
     `None`), and `Unit.speed_with(*, upgrades=True, buffs=True, on_creep=None)`, which leaves any of them out or
     assumes creep or none (the owner's review of #256, over `base_speed` and `base_creep_speed` beside `speed`, over an
     upgraded type on `Unit`, and over one method with no property; the owner's second review named the property
     `current_speed`, over keeping `speed`, and the creep test `on_creep`); `MadeUpUnits.observe(creep=...)` for a bot's
     tests; and upgrade inference reading `creep_speed`, its private table gone. Proposed for 0.8.0 with #255, so that a
     bot changes once. AvocaDOS then reads `unit.current_speed` where its melee threat works it out (AvocaDOS #99).
- **Speed upgrades read off how fast enemy units move** (above), a step at a time, each with the owner:
  1. Done in #212: `tools/sweep_movement.py` measured each type's speed with and without its upgrade,
     the Zerg ground types on and off creep, and a sentry's hallucinations, in `docs/reference/game-behavior/units.md`
     and `upgrades-and-tables.md`. A ground unit runs at its row's speed from the first step, every window to 0.0001
     a second; a flying unit within 0.15% once up to speed, after 10 to 32 steps; along a diagonal up to 0.6% slower.
     Creep makes a Zerg ground unit 1.3 times as fast, but Muscular Augments and Anabolic Synthesis add less on it, so
     the creep table holds both speeds on creep for those two. A hallucination moves at its owner's upgraded speed, so
     the reason it was not to vote is gone. Proposed from it, to settle with the owner at step 3: `x` 0.1 of the gap,
     at least 1.8% of the speed for the closest, 18%, against the 0.6% a diagonal costs; a window of 22 steps, which a
     flying unit's speeding up spoils for one or two windows; and no vote where the gap is under 10% of the speed, as
     for an ultralisk on creep, 3%.
  2. A replay tool, in two pull requests. In the first, #214, `MovementWindows`, private in
     `sc2nachos/extensions/upgrade_inference/_movement_windows.py` until step 3, upgrade inference having become a
     package (the owner, review of #214), measures each visible enemy unit of the 12 types over windows of 11 steps on
     one clock: the distance moved, the two predictions, and the least and the greatest share of the gap a single
     observation's move came to. `tools/replay_movement.py` plays a random sample of every bot's
     games of AI Arena's 2026 Season 1 back as each player (the owner, 2026-11-04, over AvocaDOS's games alone, for a
     wider view), each playback's own upgrades being the truth for the other's, and keeps the windows raw, so the band,
     the window and the least gap come from the data. Its pilot, on two samples of 100 games played as each player,
     the first 100 of the shuffled order of seed 1 and the 100 that `random.sample` picked with seed 1 before, proposes,
     to settle with the owner at step 3:
     - Steady votes: a window votes only if every single observation's move falls in the band too. Over 22 steps
       within 0.1, no window voted fast for an enemy that lacked the upgrade, of 189,498 such windows, but 12,783 of
       the 91,784 slow votes came from an enemy that had it, since an upgraded unit that stops for part of a window
       covers what one without it does. Steady, 5 votes were wrong, all slow: four zerglings with Metabolic Boost under
       a mothership's Time Warp, which slows to 0.6, and an upgraded overlord kept at a slower pace.
     - Within 0.05 of the gap rather than 0.1: steady, none of 63,941 votes was wrong, 90% of the steady votes within
       0.1.
     - 22 steps, as proposed at step 1: over 11 steps, 3 steady slow votes within 0.05 were wrong; over 44, none.
     - No vote while a unit wears a buff that changes its speed, Time Warp among them, as for an acceleration zone: a
       slow can bring an upgraded unit into the slow band, as Time Warp brings an overseer with Pneumatized Carapace to
       0.1 of the gap above its speed without.
     - The Parasitic Bomb's dummy unit, an id the curated unit types left out, stopped 4 playbacks of the second
       sample (#215).
     - The buff a unit a stasis ward traps wears, an id the curated buffs left out, stopped the playback of 4719987 as
       player 2 (#223), and is `STASIS_WARD_TRAPPED` now. The unit stands still for 480 steps, so the buff is one that
       changes its speed (above).

     In the second, `check` fits the beta-binomial on the pilot's 200 games and runs the score over others, as
     upgrade inference is to, timing each upgrade from the first sight of one of its units moving after it finished
     (the owner, over timing from the finish, which measures the enemy's play more than the evidence) to its
     assumption. The owner capped the run at an hour, over the seven hours that 3,000 playbacks in which a wrong
     assumption is possible would take: games 101 to 550 of the shuffled order of seed 1, 900 playbacks in 48 minutes,
     24 at once. Two games failed, one on the stasis ward's buff (#223) and one whose client dropped the connection,
     leaving 896 playbacks. By the rule proposed above, a slice being one window's steps:
     - Votes: 1 of 153,060 was wrong, a slow vote from a zergling with Metabolic Boost on creep at a roach's speed
       with Glial Reconstitution there, in a slice with two fast ones. None of the pilot's 63,477 was. Over 11 steps,
       6 steady fast votes came from an enemy that lacked the upgrade, and 12 slow ones from one that had it; over 44,
       none (tool `replay_movement summarize`, which counts votes under speed-changing buffs and before the earliest
       finish too).
     - The fit: with no wrong vote to learn the spread from, it takes the most clustered tried, 0.99, so a slice counts
       about as one vote, one fast slice taking 1% to 99.8%, and a slice of fast and slow votes counts for little
       either way, as the one wrong vote's did. Each mean then comes to about half a vote over the slices fitted on,
       so how strongly a fast slice counts, about 41,000 to 1, follows from the 20,351 slices of enemies that lacked an
       upgrade, not from an error seen: constants for step 3 fitted so would grow with the games fitted on.
     - No wrong assumption in the 433 playbacks in which one was possible, below 0.7% a playback (95%), and no wrong
       forgetting in the 203 in which a slice followed an assumption, at each setting. Every one of 24,046 readings
       at 0.99 or more was of an enemy that had it.
     - From 1%, assuming at 99%, as from 5% or 14% at 99.9%: their odds between floor and threshold differ, about
       9,800, 19,000 and 6,100 to 1, but one fast slice clears each. 358 of 417 finished upgrades were assumed, a
       median of 3.5 seconds from first sight of one of its units in a window it moved in, 90% within 54. Of the
       other 59, 29 had no unit seen moving after it finished and 30 none moving steadily at full speed. From 1% at
       99.9%, whose 99,000 to 1 takes two slices, 338, a median of 9.0 seconds, 90% within 83.

     Settled when planning step 3 (above): a floor of 1%, assuming at 99% and forgetting below 0.5. Reaching 0.1% a
     playback would take some 2,700 games more, nearly five hours, 24 at once.
  3. Done in #226: the option, `UpgradeInference(api, include_speed_upgrades=True)`, by the rule above and the
     pilot's proposals: windows of 22 steps, steady votes within 0.05 of the gap, none where the gap is under 10% of
     the speed, none under a buff that changes speed (only Time Warp's slow measured), and none before the earliest
     finish, from `api.data`. `MovementWindows` hands over the windows ending at an observation together, once a
     window's steps, each saying whether it covered its whole block; a private `_speed_upgrades.py` turns them into
     votes and the score, and assumes and forgets through `api.enemy`. The corpus now shows Metabolic Boost in its two
     games where the computer's zerglings attacked, within 0.4% of their boosted speed. It observes every 16 steps, so a
     window holds one or two moves, and the docs say a bot observing fewer than every step tells a steady unit less
     well from one that stopped; how often the replays' rule then errs is not measured. `check` now imports the rule
     and scores each slice as upgrade inference does: over #224's 896 playbacks it gives what the fitted model gave at
     1% and 99%, no wrong assumption in 433, no wrong forgetting in 203, and 358 of 417 upgrades assumed, a median of
     3.5 seconds from first sight.
  4. Measured in #226, `tools/time_speed_upgrades.py`, the recordings played back with no bot: over AvocaDOS's seven
     recorded games, 96,552 turns at 250 to 460 µs a turn, the speed code takes 6.9 µs a turn, 4.7 to 12.3 by game,
     99% of turns within 8.5 to 46.6 µs and the slowest 98.5 µs, measuring 11 units; it measured 0.7 units a turn,
     18 at most. Of that, about 4 µs a turn is building `api.units.enemy`, a filter over every unit, even with none in
     sight, and 11 µs decoding the creep map, in an observation in which a Zerg ground unit's window goes on, which
     anything else reading creep then shares. The corpus, 0.1 units a turn: 4.4 µs. The rest of upgrade inference
     takes 80 to 100 µs a turn in three of AvocaDOS's games, decoding the buffs of every visible unit each turn.

  Open, to settle with the owner at the step that needs it (proposed, not decided):
  - Tunneling Claws later, with Blink and Shadow Stride, since a burrowed roach has two upgraded speeds, Tunneling
    Claws alone or with Glial Reconstitution, which would need a second code path.
- Beside the migration, **writing a replay's whole game for salsa**, a pull request at a time, in the order salsa's
  plan holds. salsa, `maxnus/salsa`, holds the `.salsa` format whole and depends on sc2nachos, its writer reading the
  protocol through NachOS's launch and protocol layers alone (maxnus/salsa#3). Next: starting a replay on its own
  build with its map, public, for salsa's writer: `open_replay` and `open_replay_recording` (#176, open since
  2026-10-25).
- Apart from salsa, and not waited on by it: an action's target on a copy the fog-off view never lists reads as not
  reported, as an order's does (the owner, 2026-10-25, over `None`). A player's order on a structure or mineral field
  it remembers in the fog names the tag of the game's copy, which the game lists only with the fog on, while NachOS's
  fog-off view makes copies of its own. Probably settled by #192, since `State.actions` reads tags through
  `get_by_tag`, a tag never reported reading as not reported: confirm with one `run_replay(..., disable_fog=True)` and
  an `OwnActionEvent` handler, which raised `UnknownTagError` before, then drop this item.

## 1. Waiting until something needs them

M5's swap is done, so the items below that waited on it, a narrow context for a unit and shortcuts for common orders,
can be planned with the owner. Keeping the selections still waits on M5's exit gate.

- A launch passes no data version, only the base build: a replay whose data version is not its base build's default
  may be refused on Windows or macOS (unverified; the owner, review of #160, over passing it untested).

- A timed unit's time left where the game reports none: a force field's, a reaper's grenade's, and the enemy's MULEs'
  and broodlings', from a lifetime a sweep measures and the unit's first listing. A force field and a grenade stay
  units, over effects as python-sc2 makes them, since the game times neither and only a unit is followed from one
  observation to the next. The owner put it after the migration (2026-10-25). `tools/sweep_timed_life.py` measured
  those four; the other timed units, how to give the time, and what it reads for a unit first seen already standing,
  are to plan then.

- Keeping the selections a turn's units hand out, rather than building them at every read, about 15 ns a unit: the
  owner chose to decide it once the swap runs and AvocaDOS's exit gate measures what its reads cost (review of
  AvocaDOS #49). The owner's two ideas: one key for a set of selections in any order, so `own.structures` and
  `structures.own` are built once, and lazy views, so a chain filters once. A view must still be a `Sequence`.

- A narrow, read-only context for a unit in place of its tracker, through which it reads the tables, the upgrades,
  units by tag and builders (an agent's review of the codebase, 2026-10-20; the owner chose to wait for M5 to show a
  need). The whole of `_tracking` shares the tracker this way, and tests build one in a line. Since #240 the tracker
  also holds the order book `OwnUnit.issue` orders into, which such a context would carry too.
- Shortcuts for common orders, `issue_move`, `issue_attack` and `issue_gather`, with self types on new groups,
  `CanMove` and `CanAttack`, generated from the abilities the tech tree records each type offered; and methods on
  `Units` for a group. Held until a bot shows a need (the owner, 2026-11-08, building `OwnUnit.issue` alone in #240): a
  shortcut saves an import and a few characters, its self type checks only a unit whose type was narrowed, and the
  game already reports the mistake it catches in `api.action_failures`. Found while planning: `MOVE`, `PATROL` and
  `HOLD_POSITION` are offered to the same 81 types and `ATTACK` to 83, an SCV, a medivac and an overlord among them,
  so `CanAttack` is no army; a group of exactly those types leaves out `Worker` over the burrowed drone, so a burrowed
  form was to count as its unit. Since #237, a loop of `unit.issue` goes out as one command, so methods on `Units`
  save no APM. They would not make one id per action unnecessary, since ids also show in `unit.orders` and
  `unit.abilities`. A callable target per unit is to reconsider with them (review of #125). `train`, `build` and
  `research`, which translate an id, are in (#245).
- An enemy structure's add-on, found by position: the game never names it to the enemy, but lists the add-on itself
  at its host's position plus (2.5, -0.5) (`docs/reference/game-behavior/units.md`). `add_on`, `has_reactor` and
  `has_tech_lab` would then move to `Unit` (the owner, review of #185, over doing it there).
- Self types for energy, cargo and detection, as #185 gave the reads whose types the tables or a definition settle
  (the owner, 2026-10-29, over doing them in #185, and over never). No group holds their types, and the corpus shows
  too few: they need new groups, such as `WithEnergy`, `Transport` and `Detector`, from a sweep that creates every
  type and records its energy, cargo and detection.
- An up-to-date pathing grid.
- The next trial of `tools/sweep_fog.py` (begun with `retag` and `rebuilt`, 2026-10-24) checks that a structure lifted
  off or uprooted, and a viking in either form, is never left as a remembered copy, which the tracker assumes (the
  owner, review of #71). It also measures whether a remembered copy reports its structure's build progress. If it
  does, a copy under a new tag whose build progress went down is another unit: a structure built again on its spot
  starts unfinished (the owner, review of #164).
- The next sweep of the tech tree gets a carrier offered Build Interceptors, which the sweep never saw (#75), so that
  the tech tree records what makes an interceptor and `COST_OVERRIDES` can lose its entry. It also turns a warp gate
  back into a gateway after Warp Gate is researched, reads what that gateway is offered and orders its morph, so that
  the tech tree records a gateway offered `GATEWAY_MORPH_WARP_GATE` and `SELF_MORPHS` can go (#159). Recorded as it
  stands, the turn back would make the warp gate the gateway's source too, a loop that would break the gateway's cost:
  plan with the owner which way a switch both ways gives the source.
- When the corpus is next recorded, `run_ladder` pings the client for its build and warns of one the tech tree was not
  swept on, as `run_local` warns from the installation without asking the game (the owner, #75).
- Autocast switches sent by NachOS, which it only reads now (`AutocastToggle`). `allows_autocast` is a bool, though
  an unburrow's autocast is the performer's: a burrowed roach comes up by autocast, a drone does not. A family id
  would then have to go out as a performer's own id, which needs a link the game's rows do not give (raised with the
  owner in #104, not decided).

## 2. Around a release

Before it, run AvocaDOS's tests against the commit to release, `uv run --extra dev --with-editable <this checkout>
python -m pytest` in AvocaDOS, so that its notes say what a bot has to change. After it, AvocaDOS takes it in a pull
request of its own, which bumps its pin and `.github/sc2-games.yml`'s NachOS ref, as its `AGENTS.md` says, and runs
its tests on it; a nachOS pull request is recorded there no more.
