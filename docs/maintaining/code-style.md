# Code style

How code and docstrings here are named and written. Much of it is carried over from AvocaDOS, so that the two
codebases read alike. A new rule of style goes here, with an example from the code.

## Names

- **Name a class for what it is responsible for**, so the name says what it does. Every name is descriptive and
  accurate: a plain name a reader can predict beats a clever synonym.
- **A constant, a function or a variable is named for what it holds or returns**, so its name needs no comment:
  `_MIN_MINERAL_FIELDS_PER_EXPANSION`, never `_FEWEST`, and `ground_offset`, never `shift`. A comment that explains a
  name means the name is wrong. A lambda's parameter, which lives for one line beside what it iterates, may be short:
  `lambda exp: exp.center`.
- **Never a one-word name for a constant or a helper function**, in `tools/` too. A predicate reads as a clause
  where it is called: `_holds_a_tag_of(dead, unit)`, `_new_tag_is_same_unit(unit, display)`. A pull request renames a
  one-word name in the code it touches, not only in the code it adds. An enum's member may be one word, its enum
  naming the rest: `EventPriority.BEFORE`, `Race.TERRAN` (the owner, #232).
- **A name that holds an instance of a NachOS class follows the class**: `command_book: CommandBook`, never `orders`. A
  constructor's parameter is named for what it takes: `static_placement_grid`, `present_units`.
- **A classmethod that turns a value of another kind into an instance of its class is named `from_` that value**:
  `Footprint.from_rows`, `GamePorts.from_start_port`, `Player._from_game`. One that builds a shape or a state names
  what it builds: `Footprint.square`, `Grid.zeros`. One that finds the instance at a position is named `at`:
  `Tile.at(point)`, the tile a point falls in. `of` names what selects part of a whole, `Units.of_type` and
  `AnyAreaEvent.of(area)`, or what reads something of a value, `_key_of`.
- **A function names the kind of value it takes, where its name can**: `_expansion_is_free_to_take(expansion)` and
  `Budget.start_plan_item(item)` in the planner demo bot, never `_is_free_to_take(expansion)` or `start(item)` (the
  owner, review of #264).
- **A function that turns one kind of value into another names both**: `_highs_lp_to_matrix_form`, never
  `_matrix_form_of`, and a method `to_` what it makes, `LinearProgram.to_matrix_form` as `BuildPlan.to_string`; a
  classmethod of the kind it makes is `from_` the other, `PresolveOutcome.from_highs_status` (the owner, review of
  #262).
- **A leading underscore marks what a bot must not use**, not what another NachOS module must not call.

## Signatures

- **Keyword-only args**: use `*` in signatures liberally.
- **Type hints** on all parameters and return types.
- **A filter takes one value or a collection** (`UnitTypeId | Collection[UnitTypeId]`) and normalizes inside.
- **Several units handed to a bot are a `Units`**, the established public interface, unless there is a good reason
  for another type (the owner, review of #229): `SpeedMining.workers_at` and its releases return one, and `Command`
  and the actions read off an observation hold one, where they had tuples. A `Units` equals another of the same units
  in the same order, so a frozen dataclass holding one compares by value. Inside, a list built up or sorted is wrapped
  where it is handed out.
- **A parameter a function never reads is named `_`**, and `*_` takes any number of them: `def spend_money(_: TurnEvent)`
  in the demo bot, and `MovementWindows._measure(self, *_: object)`. A handler of several events takes `*_`, over a
  second method that only forwards to it.

## Structure

- **One class per file** (except small data classes). File named after the class, snake-cased.
- **No circular imports.** Where two modules would import each other, move what both need into a module of its own.
  A `TYPE_CHECKING` guard around an import that would be circular is the last resort.
- **A value derived from a data object is a property on that object**, not a lookup its callers repeat.
- **A function that takes an instance of a NachOS class with plain values is a method of that class**, in whatever
  module it is needed: `state.without_expected_losses(losses, model=model)`, not
  `state_without_expected_losses(state, losses, model)`. Functions that all take the same two objects are the methods
  of a class that holds both, as `PlannerStateReader` holds the api and the model (the owner, three times on #239).
- **Short functions**: extract a named helper rather than growing the caller. A function in `src` holds at most 30
  statements, as ruff's `PLR0915` counts them, which `ruff check` enforces; `tests` and `tools` are exempt. In the hot
  loop, extract the rare path, so that the common one makes no extra call: `Unit._update` calls `_update_alliance`
  only for a report whose alliance changed.
- **A dataclass checks its fields in a `_validate` method, which `__post_init__` calls**, so that `__post_init__`
  reads as the steps that set the object up, the check being one of them (the owner, review of #239).
- **Values that do not belong together are assigned on lines of their own**: `units = ...` and `reader = ...`, never
  `units, reader = ..., ...`. Several are assigned at once only as the parts of one thing: a value taken apart
  (`x, y = point`), a corner's two coordinates (`left, bottom = int(within.x), int(within.y)`), or a swap.
- **A blank line follows an `if` that returns early**, where more code follows, so that the guard stands apart from
  what it guards: `BuildPlan.units_at_horizon` returns `{}` for a plan of no intervals, then a blank line, then reads
  the last interval. Code from before the rule gets it as it is touched (the owner, review of #239).
- **An enum's member is compared with `is`**, `circle.edge is Edge.SMOOTH`, never `==`, as everywhere in NachOS (the
  owner, review of #253).
- **`__all__`** only where it earns its place — package `__init__.py` files that curate a public surface.
- **loguru**, not stdlib `logging`.
- **Errors**: a failure of the library's own raises a subclass of `NachOSError`, which also subclasses the
  built-in it is a case of, where one fits: `ConnectionClosedError` is a `ConnectionError`. Misuse, such as a bad
  argument, raises the built-in (`ValueError`, `TypeError`, `IndexError`). A dependency's exception is translated
  where it enters, with `raise ... from`, and never reaches the caller.

## Docstrings

- **Docstrings** on all public functions and classes, but without parameter/return sections.
- **A docstring in `src` is Markdown**: the API reference renders it with pdoc (`tools/build_api_reference.py`),
  which links a public name in backticks to its entry, such as `Api.on` or `UnitTypeId`. Write no reStructuredText
  there.
- **A docstring states the contract and never argues for the design.** Delete any sentence that explains why the
  code is shaped this way (a name, a method rather than a property, where something lives); keep what a caller
  cannot infer (an edge case, a rounding rule, what it raises). An answer given in chat does not also go into the
  file; if it is worth keeping, it goes in the commit message. After a round of doc edits, list the multi-line
  docstrings with `uv run python tools/list_multiline_docstrings.py` and check each.

## Words

- **US spelling** everywhere in code, comments, docstrings and docs — `behavior`, `initialize`, `summarize`,
  `color`, `center`. Two exceptions: generated identifiers, where `ids/raw/` mirrors Blizzard's own names verbatim
  (`BuildinProgressNonCancellable`); those are data, never to be "corrected". And **"cancelled"**, which the code,
  the tests and the docs spell with two l's throughout.
- **A replay is the game's `.SC2Replay` file, and a recording NachOS's `.sc2rec`**, the whole conversation with the
  game. `run_replay` plays a replay back and `run_recording` a recording, and neither is named for the other: a test
  that plays a recording is `TestPlayback`, never `TestReplay`.
- **One game loop is a step.** Above the protocol layer, time is counted in steps, and the bot's own cycle is a turn,
  which nothing counts. The protocol layer keeps Blizzard's `game_loop`, since the messages it hands back carry that
  field, and `Api.play` is the one place the two meet. Never write "frame" for either.
- **A moment or a length of game time is a `GameTime`, named for what it times**: `api.time`, `event.time`,
  `build_time`, `weapon_cooldown`, `min_interval`, never a name ending in `_steps`. A name ending in `_steps` holds a
  plain count of steps, as `steps_per_turn` does, and `api.step` is the one counter of them.
- **The races go Terran, Zerg, Protoss**, wherever they are listed: the members of an enum, a table's rows, a
  docstring's examples, a tool's modes. `Tech` lists the Terran structures, then the Zerg, then the Protoss.
