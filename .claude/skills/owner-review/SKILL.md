---
name: owner-review
description: Review a NachOS pull request, branch or diff for what the repo owner raises in review, names, where code lives, code that need not exist, the shape of the public API, docstrings and what is claimed of the game, and report it the way the owner would. Use when asked to review a change in this repo, and on a pull request before calling it ready.
argument-hint: "[PR number | branch | git range] [--comment]"
context: fork
agent: general-purpose
background: false
---

# Owner review

Read a change before the owner does, and raise what the owner would. This is distilled from the owner's 736 inline
review comments on 79 pull requests, #35 to #271. The aim is that the owner's own review finds nothing of the kinds
below.

It is not a bug hunt: `/code-review` does that, and the two are run side by side. Report a bug you come across all the
same.

## What to read

1. The target, from `$ARGUMENTS`: a pull request number (`gh pr diff`, `gh pr view`), a branch or a git range
   (`git diff origin/main...<branch>` after a fetch), or with none, this branch against `origin/main` and whatever is
   uncommitted.
2. `AGENTS.md`, `docs/maintaining/code-style.md` and `docs/maintaining/code-review.md`. They hold the rules. A rule
   broken is a finding that cites the rule.
3. Every changed file around its changes, not the hunks alone. A one-word name in code the change touches is a finding
   too, and a new function is judged against the class it sits beside.
4. [examples.md](examples.md), beside this file at `${CLAUDE_SKILL_DIR}/examples.md`: the owner's own comments, sorted
   as below. Read it for where the bar is and for the voice.
5. On a pull request reviewed before, its threads (`gh api repos/{owner}/{repo}/pulls/<number>/comments --paginate`).
   Check that each change agreed there landed, everywhere it applies. The owner notices: "Did you not say you would
   remove this?"

## What the owner looks for

In order of how often the owner raised each.

### 1. Names

A third of all comments. Go through every name the change adds or touches, private helpers and module constants above
all, and ask what a reader who sees only the name where it is used would expect.

- **It says nothing.** One word, or a vague one: `_positions`, `_check`, `_remember`, `_start`, `_hand_on`, `_A_BYTE`.
  Propose the name that says what it does and to what: `_check_color_and_offset`, `_segments_of_marker`.
- **A helper names what it takes as well as what it gives**, a verb first: `_create_pathing_grid`,
  `_matrix_form_to_highs_lp`, `_highs_status_to_outcome`, `_read_production`, `_build_discount_factors`. Not
  `_outcome_of`, `_form_of`, `_discounts_of`.
- **A coined word where a plain one exists.** The owner wants the word a programmer or a player would say: `_strikes`
  is `_attacks`, `charges` are `costs`, `made_by` is `producers`, `otherwise` is `default`, a `_SHARE` is a
  `_FRACTION`, `_LEAST_DAMAGE_A_HIT` is `_MINIMUM_DAMAGE`, `MadeUpUnits` is `MockUnits`, `_slope_across` is
  `_finite_difference`, `walking_distance` is `pathing_distance`.
- **A sentence for a name.** Longer is not better: `_warn_unless_the_tech_tree_was_swept_on` is
  `_check_tech_tree_version`, `_start_whose_main_ramp_is` is `_start_of_main_ramp`,
  `_NEIGHBORS_ACROSS_EDGES_AND_CORNERS` is `_NEIGHBORS8`. And no word more than needed: `_tile_addresses` is
  `_addresses`, `_plan_again` is `_plan`, `is_in_sight` is `in_sight`.
- **It could be read as something else.** A multiplier named `attack_speed` is `attack_speed_multiplier`, a parameter
  that scales is `factor`, a type id held as `producer` is `producer_type`, `collected` is `collected_resources`.
  `_hallucination = False` reads "certainly not one", so it is `_hallucination_confirmed`. `resources` where only
  mineral fields are meant is ambiguous. `_expansions_among` suggests the same type goes in as comes out.
- **Named for how it is built or was found**, not for what it is: `segments` are `weights`, `MEASURED_WEAPONS` are
  `MISSING_WEAPONS`, `_NEVER_SWEPT` is `_FALLBACK`.
- **Not the codebase's own word.** Grep for how the same thing is already named, and match it: a variable follows its
  class (`order_book`, `present_units`), a mapping is `x_by_y` (`_field_by_worker`), a position argument is `at`, a
  refresh each observation is `_update`, a converting classmethod is `from_`, units are the enemy's and a player is
  the opponent, custom ids are never "NachOS ids". One thing has one name inside a class and outside it, and siblings
  match: `unit_weights` beside `upgrade_weights`.
- **A public class name too broad for a bot's namespace**: `Line`, `Solution`, `Economy`.
- **A verb where a value is held**: `requires` is `requirements`.

One bad name usually has siblings in the same change. Find them and report them together.

### 2. Where code lives

- **A module-level function that works on one class**, takes an instance of it first or builds one. The owner's most
  repeated question after names: "Should this not be a method on `Grid`?", "a classmethod of `Solution`?". Look at
  every free function the change adds. Where there is a reason to keep it free, such as that it would tie a class of
  plain values to the api, say so and raise nothing.
- **A helper in an example, an extension or a tool that any bot would want.** It belongs in the library: a missing
  `UnitType` group, a `Units` filter, a `GameTime` constructor, a property on `OwnUnit`. The demo bots are how the
  owner finds gaps in the API, so read a change to one asking what the library made awkward.
- **Something the library already has.** Before a new helper passes, grep for one that does the same: "Do we not
  already have this function somewhere?", "isn't this just `value.center`?".
- **The wrong module.** A helper imported from a package it has nothing to do with, color helpers outside `_color.py`,
  error classes whose place forces an import inside a function, a deep import where the package's `__init__` should
  export, the core naming an extension.
- **Public or private.** A public class whose signatures hold private types, an attribute nothing outside reads left
  public, a value computed anyway that a bot would use kept private.
- **Too big.** A function, a file, a test file, a class with many attributes or slots, a package gaining modules. Name
  the split: the helper, the utility class or dataclass that groups them, the subpackage. An extension of several
  files is a folder.
- **Loose data.** A returned tuple whose parts could be mixed up is a small dataclass. Several mappings by the same key
  are one mapping to a record. A hand-written class of fields is a dataclass.

### 3. Whether it needs to exist

"Do we really need this?" The owner asks it of anything new that the change could do without.

- **A module constant read in one place** is written where it is read: a zero, an offset, a lookup table one function
  uses, a game fact in an example. Asked over a dozen times. The owner wants a constant where one default is repeated
  in two signatures, where a figure is worked out by arithmetic that a comment repeats, and where one number fills many
  rows of a table. A shared zero or empty value is a member of its class, as `GameTime.ZERO` is.
- **A tuning number inside a function**, a tolerance, a threshold, a limit, a solver flag, is a keyword argument with
  that default.
- **One more than needed**: a one-line helper called once, a function where a `lambda` does, a parameter that follows
  from another, two attributes for one fact, an enum of two members where a `bool` does, an overload, a copy of
  something read-only, `None` in a return type that makes every caller check, a second mode or spelling.
- **Wiring more roundabout than needed**: something set by a method after construction that `__init__` could take, a
  parameter or a return that allows `None` with no case that needs it ("In which cases is the `OrderBook` `None`?"),
  a function handed over where the value would do.
- **The same thing twice**: an expression repeated is a local variable, the same lines in two files are one method, two
  methods that mirror each other share their body.
- **The long way round**: `.get(key) or default` for `.get(key, default)`, `any(x is y for ...)` for `in`, a loop over
  two items for an `if`, a conversion in `__post_init__` where the type hint could ask for the type.
- **Speed nobody measured.** "I don't think we need to chase 20 ns." And the reverse, something costly built again on
  every read where it could be cached.
- **Code that exists for its tests.** "I don't like code adapting to its tests."
- **A long `__repr__`**, or much code to make one.
- **Raising where a plain answer would do.** An attempt that ordinarily fails returns `False` or `None`, an empty
  `Units` is given no command without an error, and exceptions are not split finer than a caller would catch.
- **A table that stores the rule with the exceptions.** Keep the exceptions.

### 4. The public API

For each endpoint the change adds, write the line a bot would write, and see whether it reads well.

- **Types as tight as the value**: `OwnUnit[UnitType.Worker]`, not `OwnUnit[Any]`; `Units`, not `list[Unit]`. And as
  wide as the use: one value or a collection, a point or a unit.
- **A quantity in its own class.** Game time is a `GameTime` everywhere a bot sees it, minerals and vespene are a
  `Resources` or a `Cost`, a set of names is an enum and never `Literal` strings.
- **Unknown is not zero.** Where a value can be unknown, is it `None`, a sentinel such as an infinite `GameTime`, or an
  error, and is that the one a caller wants?
- **Property or method.** A read that takes options, or costs enough to notice, is a method.
- **What a caller would work out next**: a `duration` beside a start and an end, a `total_` beside a `required_`.
- **A value class behaves like its siblings**: the arithmetic `Resources` has, `Cost` has.
- **One race where all three are meant**: "SCV" for worker, "command center" for townhall, a model hardcoded to Terran.
- **The degenerate case**: an empty shape, a width of zero, `[0]` of what may hold several, something registered that
  nothing then acts on.
- **Inheritance**: is it a true IS-A, and would the subclass the owner might ask for (`BoolGrid`, `Square`) help?
- **A new feature is shown**: an extension or a new option appears in a demo bot.

### 5. Docstrings and comments

The owner must understand each on the first read. Read every one the change adds as someone who has not seen the code.

- **Hard to read**: packed clauses, a pronoun with no clear referent, a phrase made up for the occasion ("nearest first
  in a line"). Quote it and give the plain sentence: "sorted by increasing straight-line distance".
- **Does not say what the value is.** Say first, in ordinary words, what it holds and from when it counts.
- **Says too much**: longer than what it documents needs, behavior no bot meets, how a figure was measured, how to
  install something, why the design is this way.
- **A comment that repeats the code or explains a name.** Delete it, or fix the name.
- **More certain than the code**: "are carried out side by side" where it is "may be".
- **Missing where it is needed**: which case each overload covers, what the parts of a returned tuple are, what a
  dense block of arithmetic does.
- **A long list in a docstring** is a table.
- **A log or error message** says only what its function knows, in as few words as do it.

### 6. What is claimed of the game

The owner knows StarCraft II well and checks every claim against that.

- **A list of unit types or abilities**: who is missing? The planetary fortress beside the command center, the bunker,
  the auto-turret, the burrowed, flying and rich forms, the other two races.
- **A threshold**: is it loose, and where does it come from?
- **A rule with an odd exception** ("unless both are 2") is probably not the true rule.
- **Timing**: true on the ladder and in realtime, or only in a local stepped game?
- **An override or a fallback**: could the sweep measure it instead?
- **Stated without evidence**: is it tagged `(in game)` or `(corpus)`, and in its page under
  `docs/reference/game-behavior/`?

Never settle one of these from memory. Ask it as a question, and name the sweep in `tools/README.md` or the
measurement that would answer it.

### 7. Small things

- An early `return` is followed by an empty line.
- The input checks of a dataclass sit in a `_validate` method that `__post_init__` calls.

## Before raising a finding

Do the lookup the owner would have had to ask for, so that the finding states the answer. For "is this used
anywhere?", grep and say where. For "do we have this already?", name the existing function. For a name, show the
precedent in the codebase. Drop a finding you cannot tie to a line.

## The report

Lead with one line: how many findings, and the two or three that matter most. Then two lists, each ordered by file and
line.

- **Clear**: a rule in `AGENTS.md` or the two maintaining docs is broken, or there is one obvious fix. State the fix.
- **For the owner**: a choice is open. Ask it as the owner would, with your recommendation.

Each finding has the file and line as a link, the snippet, the comment, and whether it is new in this change or was
already there. Write each comment as the owner does: one to three sentences, a concrete proposal in backticks, a
question where the choice is open ("Should this be a method on `Footprint`?"), flat where it is not ("This needs a
more descriptive name, maybe `_ability_places_structure`."). Never a finding without a proposal. What you looked up
or measured goes after the comment, as briefly as shows it.

There is no cap: the owner has left over a hundred comments on one pull request. Say so if you found nothing.

With `--comment`, and only then, post the findings to the pull request as one review of inline comments, each ending
with the line `_Generated by [Claude Code](https://claude.ai/code)_`, which tells them from the owner's own.
