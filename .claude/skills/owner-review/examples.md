# The owner's comments

A sample of the owner's inline review comments, word for word, each with the pull request and what it was left on.
They show where the bar is and how a comment is put. The sections follow `SKILL.md`.

## 1. Names

| On | Comment |
|---|---|
| `_FEWEST`, `_REFUSAL_REACH` (#122) | Can we please start using descriptive names? [...] A name like `_FEWEST` tells you absolutely nothing about what the value means. If the names become meaningful, some of the comments may not even be needed anymore. |
| `def _positions(` (#122) | Again, this is a really bad, non-descriptive name. Other functions in this PR have similarly bad names |
| `_expansions_among(neutral_units)` (#122) | This name is not very good: "among" suggests that the input and output are both having the same types! How about `_find_expansions` or `_identify_expansions`? |
| `lambda expansion: (...)` (#122) | we don't need to write out `expansion` in a lambda expression. `exp` would do. |
| `walking_distance_from_start` (#122) | Instead of walking distance, can we use `pathing_distance` (throughout the code and this PR) |
| `orders: OrderBook` (#123) | remember that we want to match the names with the types? E.g. it should be `order_book`. |
| `class OnCreep` (#123) | `OnCreep` is a weird name. How about `CreepRequirement` or something similar? |
| `until_shown: bool` (#123) | Why the name `until_shown`? Why not, e.g. `include_sent`? |
| `snapped_center(self, near)` (#123) | why do we call this argument `near` and not the usual `at` ? |
| `is_nachos_only` (#101) | can we brand them as "custom IDs" everywhere, instead of "NachOS IDs" ? |
| `CARRIED_OUT_BY_ONE_ABILITIES` (#126) | Maybe name it `SINGLE_PERFORMER_ABILITIES`? |
| `def _check(color, offset)` (#127) | maybe `_check_color_and_offset`? |
| public `class Line` (#127) | Are the users seeing these classes? If so, then the names are too generic. Maybe `DebugDrawnLine` and `DebugDrawnGroup` or something like this? |
| `EnemyChatEvent` (#131) | Should we call this `OpponentChatEvent`? I think we usually use "Enemy" with regards to units, but "Opponent" seems more polite for the player/bot. |
| abstract `UpgradeEvent` (#131) | Does this event get emitted as well, or is it just abstract? [...] If it's abstract, should this be represented in the name? |
| `update: int = -1` (#131) | is `update` the step? Should we call it `step`? |
| `otherwise: D` (#131) | I think usually `otherwise` would be called `default` in Python? Which name do you think is better? |
| one-word predicate names (#134) | like always, these need better names. I keep saying this in every review, but you always fall back to using bad, single word function names that don't mean anything? |
| `_hallucination: bool` (#134) | Should we call this `_hallucination_confirmed`? Otherwise `_hallucination = False` reads like "definitely not a hallucination" |
| `_NEIGHBORS_ACROSS_EDGES_AND_CORNERS` (#135) | it could just be `_NEIGHBORS8`? |
| `_of_addresses` (#137) | do you think using "of" in the name is better than "from"? I.e. `_from_addresses` and `_from_mask`? |
| `MAKERS_NEVER_SWEPT` (#138) | I don't think I like the name. I don't think we should make reference to the sweep here, maybe we will replace the data sources in the future |
| `_warn_unless_the_tech_tree_was_swept_on` (#138) | This could just be called `_check_tech_tree_version` (or similar) |
| `attack_speed: float = 1.0` (#153) | Compared to the speed above, this is a multiplier. Should we name it `attack_speed_multiplier`? Additionally, should this not go into the `WeaponUpgrade` class? |
| `_measured.py` (#153) | I'm not sure I like the word "measured" here. Maybe `_attack_overrides` or `_attack_corrections`? |
| `REPAIR_COST_SHARE` (#159) | How about `REPAIR_COST_FRACTION`? |
| `_remembered: dict[int, raw_pb2.Unit]` (#163) | this name doesn't follow the code conventions |
| `_charges_of_last_steps` (#187) | I don't know why you started using the term `charge` - we called it cost before |
| `_field_of_worker` (#201) | Usually we call this `_field_by_worker` I think? |
| `def _strikes(` (#201) | why a fancy name as `_strikes` and not just `_attacks`? |
| `_slope_across` (#238) | Maybe _finite_difference? |
| `_DEFAULT_COMMAND_CENTER_WALK` (#239) | This isn't specific to Terran. We should use worker instead of SCV and townhall instead of command center |
| `segments: Sequence[CurveSegment]` (#239) | I think we should name things after the concept that they hold, now how it's implemented. E.g. this would be better as something like `weights`. |
| `requires: frozenset[UpgradeId]` (#239) | prefer nouns as names: `requirements` |
| `_terms` behind `coefficients` (#239) | Why do we call it terms internally and coefficients externally? Should we not keep the name consistent? |
| `class Solution` (#239) | `Solution` is too general a name |
| `_outcome_of`, `_form_of` (#262) | I don't like these names that you use, even for helper function. They only name the output, but not the input. E.g. [...] `_outcome_of` should be something like `_highs_status_to_outcome` (should it be a classmethod of PresolveOutcome?) |
| `def _is_free_to_take(expansion)` (#264) | Functions should also refer to their inut types, if possible. I think this is in the coding standard now? |
| `is_on_creep: Callable[[Point], bool]` (#256) | let's call it just `on_creep` |

## 2. Where code lives

| On | Comment |
|---|---|
| `find_expansions(game_map, neutral)` (#122) | should this be a method on `GameMap` ? |
| `_read_only(grid)` (#123) | I think this should be a method on Grid |
| `Footprint.fits(grid, at=...)` (#123) | This could also be a method on Grid. What do you think is better? |
| `-> Iterator[tuple[AbilityData, Point \| Unit \| None]]` (#123) | Should we create a dataclass for the returned tuple instead? |
| a new module in `state/` (#123) | It feels as if the `state` package is becoming relatively large. Are all the modules in it really connected? Should it be broken down, or have subpackages? |
| the demo bot's `_unpaid()` (#125) | Should this be added to the library? Or at least to the `Budget` class? |
| `of_type(UnitType.SupplyDepot, UnitType.SupplyDepotLowered)` (#125) | We should have a group for these two |
| `from sc2nachos.gamemap import Expansion` in the demo bot (#125) | I wonder if we should make all (or at least the most important) user level imports available right on the sc2nachos level. |
| `from sc2nachos.geometry._footprint import _is_count` in `debug/` (#127) | This is a weird import to have here. Maybe we should move it somewhere else? |
| `_draw(self, ..., at: _Vector, rgb: _Rgb)` (#127) | Is this a public class? If so, doesn't `_Vector` and `_Rgb` also need to be public? |
| color helpers in `_shapes.py` (#127) | should the color related helpers not go into `_color.py`? |
| `_Game`'s fields (#131) | I'm surprised none of these attributes are private (i.e., leadering underscore name). Additionally, can we group any of them? |
| the same numpy lines in three files (#137) | I think this is the same logic as in `_ramp.py`? So seriously, why not a classmethod? |
| `from sc2nachos.gamedata._techtree import TECH_TREE` in `run.py` (#138) | Is it a problem that we import from a private module here? Is the TECH_TREE something a library user is supposed to see? |
| `_tech_tree.py` (#138) | The tech tree class starts having a lot of attributes. This might be fine for a data holder class, but maybe have a think if we should create some utility subclasses or record types to simplify or achieve a better structure. |
| `check_game_time(value, name)` (#165) | Should this be a static method of Game time? |
| `GameTime(steps=round(seconds * STEPS_PER_NORMAL_SECOND))` (#165) | I think we should add a classmethod `from_normal_seconds` ? |
| a mapping per field, all by `UpgradeId` (#187) | Everything in this tree is a map from `UpgradeId` to something. Would it not be better to create a dataclass for a record to store all these values and then have a single mapping? |
| `speed_mining.py` (#201) | I'm surprised this file became so large. Are there any general utility or helpers that would make this shorter? Only worth it if it would be generally useful of course. |
| `UnitType.AnyMineralField.includes(field)` (#202) | Do you think we should add `Unit.is_type(type: UnitType)` to NachOS? I feel like it would read more naturally. |
| an import inside a function, to dodge a cycle (#209) | does this not mean that these errors should move to a different location? |
| a second file for one extension (#214) | If the extension requires multiple files, it should become a folder in my opinion |
| `def _measure(` (#214) | this function is way too long. Do we not have any ruff guards to prevent this? |
| a core docstring naming `UpgradeInference` (#233) | Nothing in the main library should ever reference a specific extension |
| `segments -> tuple[tuple[GameTime, GameTime], ...]` (#239) | I think it would be good to have a small dataclass for this, so that one does not confuse the two times |
| `GameTime(seconds=600)` (#239) | We should allow `GameTime` to take minutes |
| `edge_seconds_of(grid, horizon)` (#239) | why is this a free function rather than a method of `TimeGrid`? |
| `tests/test_planner.py` (#239) | This file is quite large, should it be broken down into multiple within a separate subfolder? |
| deep imports from `_milp/` (#262) | I think we should instead list exports in `_milp/__init__.py` and then import from there |
| the planner bot's `_is_free(unit)` (#264) | should this become a property on OwnUnit? |

## 3. Whether it needs to exist

| On | Comment |
|---|---|
| two comments above one line (#35) | Both these comments are not necessary |
| `clear_queue` (#77) | Why do we actually need the `clear_queue` functionality? It seems unnecessary to me |
| `behaviors` and `behaviors_by_performer` (#77) | Do we need both `behaviors` and `behaviors_by_performer` ? |
| a second limit on the games in total (#99) | I think we don't need this total limit. The limit of 30 via r clause above is enough |
| `DIFFICULTIES += [...]` (#99) | Why the list addition? |
| `static_placement` on `_Game` and in `PlacementGrids` (#123) | Why do we store the static placement directly here and also in the PlacementGrids object? Is that not duplicated? |
| a long `__repr__` (#123) | This is too much code just for the __repr__. Just report the width, height, and number of tiles. |
| a cache by unit type (#123) | I think there are only four or so different ground Grid[bool] we need (townhalls, creep, no creep, any creep), so it seems wasteful to cache these per unit type? |
| `class Aim(Enum)` (#126) | Do we still need the `Aim` enum? Or could this be a `bool` now? |
| `cost.minerals or ability in CARRIED_OUT_BY_ONE_ABILITIES` (#126) | Instead of checking the cost, should we just add all abilities with costs to the set? |
| `return _NEUTRAL_PLAYER` (#127) | I think we don't need a constant for this, we can just return 0 |
| `_game` and `_current_game` (#127) | why do we need both `_game` and `_current_game`? |
| `_enemy_race_known_at: int \| None` (#143) | Do we really need to keep track of the step? We only need to make sure that the even is only emitted once, wouldn't a bool be enough for that? |
| `def _name_of(entry)`, one line (#143) | Is this really worth it creating a function for? |
| `_PLAYED_RACES` at module level (#143) | this can just move into the `_enemy_of` function |
| `-> Enemy \| None` (#143) | Should we actually type hint the `None`? I am worried that it will cause a lot of `if` checks, even though we would usually always expect the `enemy` to be not `None`... |
| `Race.RANDOM if args.x is None else Race[args.x]` (#146) | Should we not just put the defaults into the argparse arguments? |
| `realtime=bool(args.RealTime)` (#146) | Isn't realtime already a bool? |
| `REPAIR_STEPS`, a row for every type (#159) | Should we only save the outliers (e.g. autoturret), rather than even the data for normal cases (where it equals the build time)? |
| `_ONE_STEP = GameTime(steps=1)` (#165) | Do we really need this? |
| `_NO_DELAY = GameTime(steps=0)` (#165) | Should we just define one `GameTime.zero` constant and reuse that? |
| `at_steps` and `at_time` (#165) | Why do we need both at_steps and at_time? Same question with min_interval and min_interval_steps |
| a call written out to save one (#175) | I don't think we need to chase 20 ns |
| `.get(unit_type) or frozenset((unit_type,))` (#187) | Can the frozenset not be the default value of the `get` call? |
| `_TECH_BY_BASE_TYPE` (#187) | Do we really need this? Is it not just `Tech(base_type)` to convert? |
| `unit_by_tag` and `unit_or_none_by_tag` (#192) | I think we only need the `unit_or_none_by_tag` argument, we can use it to build `units`, too, no? |
| `Api(extensions=SpeedMining)` beside the usual form (#201) | Do we really want to support this mode? I think that's more confusing than anything |
| `with contextlib.suppress(ValueError): speed_mining.mine(scv)` (#202) | When does the value error happen - if there is no free field? I don't think we should raise in that case, but maybe just return a bool if the assignment was successful? |
| a handler that only forwards (#206) | if an argument is never used, it should be named `_`. In this case, it only calls the function below, so we could also just give that one an `*_` argument and remove this one. |
| `collect`, a mirror of `mine` (#208) | This looks very symmetric with `mine` above. Should we abstract it somehow? |
| a dict by start tile, filled by hand (#209) | should we just use an `lru_cache` on `_walking_distances_from` instead? |
| `if not any(x is possible for possible in xs)` (#209) | Can this not just be `if not start_location in self._start_locations`? |
| `NoNaturalError`, `NoThirdError` (#209) | I'm not sure these exceptions need to be so fine grained. Natural and third could definitely be combined, not sure about the Ramp |
| `.copy().as_readonly()` (#227) | why do we take a copy, if we return a readonly grid anyway? |
| a method that empties the order book for made-up units (#240) | Do we really need this? In general I don't like code adapting to its tests. Can we not just override these in the tests when needed? |
| `_VOTE_BAND_AS_SHARE_OF_GAP: Final = 0.05` (#234) | this should also become an input parameter, maybe speed_tolerance? |
| `def _start_of(interval)` for a `key=` (#239) | Why define `_start_of` instead of using a `lambda`? |
| `self._creep = _no_creep_known`, set later by a method (#256) | Why can we not pass in the reader as an argument of `__init__`? |
| `for creep_reader in (tracker, game.whole_game_tracker):` (#256) | should this be an `if`-`else if`, instead of a loop? |
| the same product in two arguments of one call (#256) | The multiplication is the same as above for `speed`, so we should only do it once and introduce a local variable |
| the defaults of a class repeated in its classmethod (#239) | Since the default values are repeated in the class and this classmethod, they should be defined as module variables. |
| `planned_from = self.state() if state is None else state` (#239) | why not just reuse `state`, i.e. `state = state or self.state()`? |
| `object.__setattr__(self, "segments", tuple(self.segments))` (#239) | Why do we not just change the type hint to `tuple`? |
| `return self` from a method that changes `self` (#239) | Why do we return `self` if these methods mutate in place? |
| `_MOST_PAIRS_A_REPR_SHOWS = 6` (#261) | This can just be hardcoded in the function |
| `ADD_ON_OFFSET = Point((2.5, -0.5))` in a demo bot (#264) | I don't think we need module variables for these "game facts" (they are not strategy). They can be hard coded. |

## 4. The public API

| On | Comment |
|---|---|
| `self._game.cheat("fast_build")` (#87) | Should we have a StrEnum for the cheat messages? |
| `Difficulty(sc2api_pb2.Difficulty.Value(args.x))` (#99) | Would it be worth it to have factory methods for these cases on Race, Difficulty and AIBuild (or their base class) ? |
| a call with many positional arguments (#122) | with these many arguments, we should use keywords |
| `Expansion.location` (#122) | should we name this `center` ? |
| the migration table's line for `can_place` (#123) | We definitely want a more elegant API for these two cases. E.g. `api.placement.is_free(UnitTypeId, PointLike)` and `api.placement.find_free(UnitTypeId, PointLike, max_distance: float)` (or better names?) |
| `Footprint.from_rows()` as the repr of an empty one (#123) | this is a weird string - what is this case, an empty footprint? Should we allow that? |
| `if idle: api.orders.issue(idle, ...)` (#125) | Should we support `issue` with an empty Units argument (doing nothing), such that we don't need to have such an if clause? |
| `field.position.distance_to(townhall.position)` (#125) | Should we offer directly `unit.distance_to(other_unit)`? |
| `type _Shape = Literal["text", "line", ...]` (#127) | Should we create an enum for this? |
| one `_Drawing` with a field for every shape (#127) | Would it be better to have subclasses, such that (e.g.) `_DebugText` has a `text` attribute, but `_DebugSphere` does not? |
| `size: int = 8, steps: int = 1` (#127) | Maybe the default size and the default steps should be instance variables that can be changed? |
| `Research.progress`, with the total a property (#131) | would it be better to store `research_steps` (should we call it `total_steps`?) and `steps_left` and let progress be the property calculated as the ratio? |
| `structure_at(self, point: PointLike)` (#151) | We should also accept a `Tile` here - or does that count as `PointLike`? |
| a mean delay added into `cooldown_steps` (#153) | I don't think we should change `cooldown_steps`. Instead we could rename it to `base_cooldown_steps` and create a new property, `expected_cooldown_steps` (or `average_cooldown_steps`). What do you think? |
| `_damage_of_one_attack(weapon, armor=..., shield=...)` (#153) | Why do we not just let `Weapon.damage_against` take the `Unit`? |
| `_damage_taken` reading 0 when unknown (#158) | I think there is a difference between 0 damage taken (known) and not known, so we report 0. Maybe in the latter case we should return None? |
| `time_to_face`, with a module constant for the tolerance (#162) | Maybe facing tolerance should be a (defaulted) kw argument? |
| `TimeSeries.derivative_at(step: int, ...)` (#165) | Again this should take a GameTime. I think the public interface of `TimeSeries` should use `GameTime` everywhere, what do you think? |
| `has_buff` (#173) | We should add current order AbilityId and current buffs BuffId filter, e.g. to quickly get a subset of units that has a certain buff or is doing a certain ability |
| `add_on: UnitTypeId \| None` in a requirement (#187) | do we really need the type of tech lab (i.e. a boolean would not be enough)? |
| `to_string` raising for an infinite time (#190) | why do we not just return `"inf"` or `"infinite"` or similar? |
| `worker: OwnUnit[Any]` (#202) | Why do we not type hint this as `OwnUnit[UnitType.Worker]` (and the other functions too)? |
| a worker handed over while it cannot take a command (#203) | If any of these are true, the worker is still added to the `_field_by_worker` map, but never gets the order to start working? E.g. when it becomes orderable? |
| `enemies: list[Unit[Any]]` (#201) | Why do we use a `list[Unit]` and not `Units`? |
| `release(worker)` (#208) | Can we either support `Units` in this function or add a `release_all` function that does? |
| `time_unseen -> GameTime \| None` (#227) | Should we not return `GameTime.INFINITE` if a point was never seen? |
| `gradient_at(...) -> Point` (#238) | I don't think gradient should return a Point - how about `tuple[T, T]`? |
| one `walk_time` for every structure (#239) | So `walk_time` is the same for all units? I think we want to allow a `Callable[UnitTypeId, GameTime]` again. [...] It also needs a better name - maybe `construction_delay` |
| `self._model = TerranModel(api.data)` (#239) | Why do we hardcode to Terran? We also want this planner to work for other races, at least eventually. |
| `minerals: float`, `vespene: float` (#239) | Should we use a `Resources` or `Cost` class instead? |
| `PlanProgram(PlanConstraints)` (#239) | So if I understand correctly, there is an inheritance hierarchy, `PlanVariables` -> `PlanConstraints` -> `PlanProgram` here? Can you elaborate on this design? Is inheritance a good fit here? |
| `__post_init__` full of checks (#239) | Can we put everything that is an input check into a separate `_validate` method and call this from __post_init__? |
| `edge_width` as a divisor (#253) | what if `edge_width` is 0? |
| `class TimeCurve`, of floats (#261) | Do we really want to restrict this class to floats? In principle anything that supports addition (and subtraction?) should work, such as `Resources` right? |
| `speed`, `base_speed` and `base_creep_speed` (#256) | There are quite a few different speed attributes, but it still doesn't cover anything (e.g. base speed without upgrades). Would it be better suited for a method, e.g. `get_speed(upgrades: bool = True, creep: bool = True, buffs: bool = True)`? |
| `creep_speed = measured_on_creep[0]` (#256) | what if `measured_on_creep` has multiple entries? |
| `Budget.covers(cost: Cost)` (#271) | This should also work for Resources or another Budget, I think? |
| `Budget.__sub__` alone (#271) | We also want `__add__` and multiplication, as usual - this need to support Vector arithmetic. |
| a new extension (#206) | Let's add this Extension to the demo bot |

## 5. Docstrings and comments

| On | Comment |
|---|---|
| a paragraph on what python-sc2 does (#35) | You don't need to spend so much time explaing `python-sc2` here - just say it's spelled `a \| b` and `a + b` there |
| a docstring in a sweep (#87) | This comment is very hard to read. Also I don't think the fact that it's close to home is relevant? The game should have the same rules, no matter where something is built. |
| a note on GitHub's minutes in a guide (#99) | Do statements like this really belong here? |
| a finding in the game-behavior page (#122) | I read this sentence three times and have still no idea what it means |
| "nearest first in a line" (#122) | "nearest first in a line" sounds awkward - how about "sorted by increasing straight line distance" ? |
| `_footprint_slices`'s docstring (#123) | I think this needs a better explanation and maybe an example. |
| a comment above an attribute (#125) | This comment is incomprehensible to me |
| a comment telling how a set was measured (#126) | We should not spell out how this was measured! |
| a paragraph on when chat arrives (#127) | I think this paragraph is uneccessary |
| `logger.info("Leaving the game, which concedes it")` (#127) | Just "Leaving the game" is enough |
| the `@overload`s of `__call__` (#128) | can you add comments which cases these overload cover? |
| `_tile_mask`'s docstring (#136) | I don't understand this docstring. Are the first two ints offsets? Should they be in a `tuple[int, int]`? |
| "though the units carry them out side by side" (#159) | We don't really know if they are carried out side by side, this depends on the orders. So we should use a formulataion such as "may be carried out side by side". |
| a sentence the other start-location properties lack (#156) | I think this sentence is not needed? The other start location properties doesn't have it |
| a `Raises` for a state no game reaches (#247) | Let's not document any irrelevant behaviour in public docstrings, same for `researches` |
| a docstring listing every morph (#248) | We should turn this into a table, instead of a long list |
| `PlanMoment.units`'s docstring (#239) | So this counts units in production? Your docstrings are completely incomprehensible! |
| `EconomyModel` (#239) | I think some of the docstrings in this class are too long and verbose. |
| "A `TimeDependent` passes as one, a `TimeCurve` for one." (#239) | What does the last sentence mean? It reads very weirdly |
| "How long each of its intervals is." on `GridSegment` (#239) | [...] the docstring is confusing, because "its" should refer to the class (GridSegment), not `TimeGrid` |
| a warning that says what the caller does next (#239) | This part "so HiGHS solves it", isn't part of this function's logic, so it doesn't belong here (e.g., in the future the caller may fallback to some other behavior). |
| `pip install ...` in an enum member's docstring (#239) | Should the installation instruction really go into the docstring? |

## 6. What is claimed of the game

| On | Comment |
|---|---|
| a finding on burrowed roaches (#77) | For roaches, is this only with tunneling claws researched? |
| `_LOADING = {COMMAND_CENTER, PLANETARY_FORTRESS}` (#77) | can we give better names? Maybe `_PRODUCTION_STRUCTURES` and `_LOADING_STRUCTURES` ? Does the bunker not belong in the second set? |
| "refuses the townhall while both gaps are under 3 tiles, unless both are 2" (#122) | "Unless both are 2" sounds weird to me. What does this mean exactly? I feel like we haven't found the true rule |
| the thresholds that group resources (#122) | I think these thresholds may be a bit on the loose end. I doubt any expansion location on any map has ever more than 10 minerals fields? Or does this include geysers (the name resources is ambiguous). [...] A townhall geyser max distance of 10 seems large, I expect them to be less than 9? |
| a square blocked under rocks, where the game blocks less (#122) | should we fix this? I think those rocks and debris should block by their footprint, not via their unit radius |
| the structures allowed on creep or off it (#123) | what about an auto turret? |
| `snapped_center` (#123) | Has this behaviour been tested ingame? |
| `.complete.idle` (#125) | Does idle imply complete? |
| an override for a type the sweep missed (#138) | Can we not instead add the liberator to the sweep? |
| "begins its turn in the step after the order (in game)" (#162) | Isn't this just true for playing locally? I think on the ladder it takes another step for the order to start, but I am not sure if we should count that here or not. |
| a table of turn rates in degrees (#162) | A lot of these values are reused, should we declare constants for them? Also can we reverse engineer where they came from? The true value may be stored either as degrees or radians, and I think they used units of 1/4096 in other places for the game. |
| the types never in a miner's way (#201) | `Larva` is never in the way, no matter the owner. Own workers are only not in the way, if they are also speedminers [...] I *think* (but not sure), that with 3 miners on a field, speed mining doesn't get any benefit |
| the direction of a morph in a table (#248) | I'm unsure about the direction here. I thought a flying locust morphs into a ground locust and a queen tumor into a tumor (or a burrowed tumor?). Can you double check? |
| `geysers_per_new_base: int = 2` (#239) | This is not always true. I think we should let the user specify a series of next expansions, for each they have to specify how many fields and geysers there are (defaulted to 8 and 2). |
| one rate for every worker at a refinery (#239) | I thinnk we need better number for this, the first to workers collect much faster than the third |

## Following up

| On | Comment |
|---|---|
| a line the last round agreed to drop (#99) | Did you not say you would remove this? |
| `_find_expansions`, still a free function (#122) | Didn't you want to make this a private method of GameMap? Maybe I misremember. |
| the second and third copy of the same lines (#137) | again... |
| hand-written cleanup of dead units (#208) | I have asked before if a `UnitDict` that would accept a custom clean up check (e.g. not just checking `unit.is_dead`) would help. |
