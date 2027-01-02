# python-sc2 and NachOS

Every python-sc2 name a bot is likely to use, its NachOS counterpart, and every place where the obvious translation
goes wrong, for looking one up. [Migrating from python-sc2](../migrating-from-python-sc2.md) is the place to start.
What the game itself does, whichever library reads it, is in [game behavior](game-behavior/README.md), and a
difference that rests on what the game does links there for its evidence.

## Running a game

- **Nothing is subclassed, and nothing is `async`.** Construct an `Api`, at import time if you like, and hand it
  to a runner with the race it plays: `run_local("PylonAIE_v4", api, Computer(Race.ZERG), race=Race.TERRAN)`.
- **A turn is one step unless you say otherwise.** `run_local(..., steps_per_turn=4)` matches python-sc2, whose
  `client.game_step` defaults to 4. It is set for a game and cannot be changed during one.
- **`Computer()` defaults to very hard, with a random race and build.** python-sc2's `Computer` requires a race
  and defaults to easy.
- **A game holds one bot, and a computer or another bot at most.** Every current map has two slots, and the game
  silently drops extra players. python-sc2's `run_game(map, [Bot(...), Bot(...)])` is
  `run_local(map, api, ApiOpponent(enemy_api, race=Race.PROTOSS), race=Race.TERRAN)`, each bot with an api of its own
  ([playing against another api](../testing.md#playing-against-another-api)).
- **`run_local`'s `time_limit` calls the game a tie at the first turn at or past the limit.** python-sc2's
  `game_time_limit` waits for the first turn strictly past it. `run_ladder` takes no limit: a bot ends a ladder
  game early only by leaving it, with `api.leave_game()`, which concedes it.
- **A map name can resolve to a different file.** NachOS searches every folder under `Maps`. When several copies
  match, it takes the shallowest, and the first alphabetically among copies at the same depth. python-sc2 searches
  two levels deep and takes whichever match the filesystem lists first.
- **`run_from_command_line` reads the ladder's command line**, `--LadderServer`, `--GamePort`, `--StartPort`,
  `--OpponentId` and `--RealTime`, and joins the ladder's game; without `--GamePort` it plays a local game. A
  python-sc2 bot reads them in a `run.py` of its own. `run_ladder` takes the same as arguments
  ([playing on the ladder](../ladder.md)).
- **`save_replay_as` is `save_replay_to`**, on `run_local`, `run_ladder` and `Api.play`, and `--ReplayFile` on the
  command line. The replay is saved however the game ends, after a handler raises too, and before leaving a game the bot
  leaves, since the game gives none to a client that has left ([game behavior](game-behavior/protocol.md)). A save
  that fails is logged, not raised.
- **An api plays one game.** A second, through `Api.play` or any runner, raises `RuntimeError` before anything starts,
  so a program that plays several games in one process makes an api for each, and a bot whose api is made at import
  plays a game per process ([testing a bot](../testing.md#playing-any-bot-through-a-recording)). Before the game,
  everything that belongs to it, such as `api.step` or `api.map`, raises `NotPlayingError`, and after it ends the api
  keeps answering from it.
- **New: recordings.** Both runners accept `record_to=path`, which writes the whole conversation with the game to
  `path`, and `--RecordFile` on the command line. `run_recording(path, api)` then plays the bot through it again
  exactly with no game running, and with `permissive=True` plays any bot through it, answering what the bot asks of
  its own accord ([testing](../testing.md)). A run killed before it finishes leaves only part of the file.
- **A replay plays back through an ordinary api, as a player you name.** python-sc2's `run_replay(ai, replay_path,
  realtime=False, observed_id=0)` plays an `ObserverAI` through it, as player 0 unless told otherwise. NachOS's
  `run_replay(path, api, player_id=1)` takes any `Api`, and `player_id` has no default and refuses 0, which shows
  every unit as nobody's ([game behavior](game-behavior/protocol.md#playing-a-replay-back)). python-sc2 reads the
  replay's build with `mpyq` and on Linux needs the replay in `~/Documents/StarCraft II/Replays`; NachOS asks the
  game, and the replay can be anywhere. A replay left or stopped at its `time_limit` ends `UNDECIDED`
  ([playing back a replay](../replays.md)).

## Events

[events.md](../events.md) lists every event, what selects it, and when it comes.

- **A bot's code runs in handlers, not overridden methods.** `on_start`, `on_step` and `on_end` are handlers of
  `GameStartEvent`, `TurnEvent` and `GameEndEvent`, subscribed with `@api.on(TurnEvent)`. A module-level
  function is subscribed as it is defined. A method is marked, and subscribed when an instance is passed to
  `api.subscribe(instance)`, usually by its own `__init__`.
- **Keep `on_step` as one `TurnEvent` handler** that calls the bot's parts in the order it wants. Handlers run by
  priority, highest first, then in the order they subscribed, which is hard to follow across many modules.
- **There is no `iteration`.** `event.time` is when the event came, and `min_interval` and `at_time` count game
  time, so a handler runs as often in game time at any `steps_per_turn`.
- **The last observation gets no turn, as in python-sc2, but it is taken in.** A `GameEndEvent` handler reads the
  game as it ended; python-sc2's `on_end` sees the observation before it.
- **A handler cannot be `async`.** One that is is refused when it subscribes.
- **A subscription lasts until it is passed to `api.unsubscribe`**, a function's and an instance's alike, held
  strongly: an object a bot drops goes on handling events until it is unsubscribed.
- **The `on_unit_*` hooks are events too**, handed out each turn between `TurnStartEvent` and `TurnEvent`, in the
  order [events.md](../events.md) gives, and made only for the types something subscribes to:

  | python-sc2 | NachOS |
  |---|---|
  | `on_unit_created(unit)` | `OwnUnitCreatedEvent`, structures included |
  | `on_building_construction_started`, `_complete` | `OwnConstructionStartedEvent`, `OwnConstructionFinishedEvent` |
  | `on_unit_destroyed(tag)` | `AnyUnitDiedEvent`, with the unit, or one side's `OwnUnitDiedEvent`, `EnemyUnitDiedEvent` or `NeutralUnitDiedEvent`; and `UnitFoundDeadEvent` for a structure found gone from its spot |
  | `on_unit_type_changed` | `AnyUnitTypeChangedEvent`, for this player's units and the enemy's, or one side's `OwnUnitTypeChangedEvent` or `EnemyUnitTypeChangedEvent` |
  | `on_upgrade_complete` | `OwnUpgradeFinishedEvent` |
  | `on_unit_took_damage` | `OwnUnitDamagedEvent`, and `EnemyUnitDamagedEvent` for the enemy's visible units; or `unit.damage_taken`, read off any unit |
  | `on_enemy_unit_entered_vision`, `_left_vision(tag)` | `EnemyUnitEnteredSightEvent`, `EnemyUnitLeftSightEvent(unit)` |
  | nothing | `EnemyUnitFirstSeenEvent`, `UnitAllianceChangedEvent`, `OwnWarpInStartedEvent`, `OwnWarpInFinishedEvent` |
  | nothing | `OwnUnitBecameIdleEvent`, `OwnUpgradeStartedEvent`, `OwnUpgradeStoppedEvent` |
  | nothing | `OwnUnitEnergyLostEvent`, `EnemyUnitEnergyLostEvent`, `OwnUnitCloakChangedEvent`, `EnemyUnitCloakChangedEvent` |
  | nothing | `OwnUnitGainedBuffEvent`, `EnemyUnitGainedBuffEvent`, `OwnUnitLostBuffEvent`, `EnemyUnitLostBuffEvent` |
  | nothing | a unit's health, shields or energy reaching a value or dropping below it, and a unit crossing the edge of an area, each through `of` |
  | `state.chat`, `state.actions`, `bot.alert(Alert.X)` | `AnyChatEvent`, or `OwnChatEvent` or `OpponentChatEvent`, `OwnActionEvent`, and `AlertEvent.only(Alert.X)` |

- **A handler selects the events it wants instead of testing each one.** `AlertEvent.only(Alert.X)`,
  `AnyUnitDiedEvent.only(UnitType.Structure)` and `on(OwnUnitDamagedEvent).where(predicate)` replace the `if` at the
  top of a python-sc2 hook. `once` and `min_interval` then count only the selected events, and with `only` NachOS
  does not make the rest. What python-sc2 leaves the bot to compare every step, such as a caster's energy, is an
  event through `of`: `OwnUnitVitalReachedEvent.of(VitalType.ENERGY, 75, UnitType.HighTemplar)`.
- **Priority orders a whole turn, not one event** ([events](../events.md#when-events-come)). In python-sc2 the hooks run
  in a fixed order before `on_step`; a bot keeps that by leaving its handlers at one priority.
- **An event takes its time by keyword.** One a bot emits without it gets the game's.
- **A handler of a class receives the events of its subclasses**, and one of `Event` every event, which makes NachOS
  produce every type ([events](../events.md#handlers-of-a-class-and-its-subclasses)).
- **A bot can define its own events** by subclassing `Event`, and send them with `api.emit`. python-sc2
  has no events to extend.
- **A starting townhall is never reported finished**, since it was never seen unfinished. The starting units are
  reported created on the first turn.
- **An event's step is when NachOS learned of it.** A morph in the fog is reported when the unit is next seen, and a
  structure that died there when its spot is.
- **A unit that dies does not also leave sight, and one that cloaks where it stands stays in sight.**
- **Damage is what a unit lost since the previous observation**, less what it regained in between, and a unit that
  changed type took none. The energy lost events report energy the same way: a spell cast, a feedback or an EMP,
  never what regenerates.
- **No event says a cloaked unit of yours was detected**, since nothing the game reports shows it: the unit reads
  `CLOAKED_ALLIED` either way. A burrowed enemy nothing detects is not in the observation at all
  ([game behavior](game-behavior/units.md#vision-fog-cloak-and-detection)).
- **An under-attack alert comes only for what the camera does not show**, and not again for a unit attacked lately, as
  in python-sc2. The camera starts on the main base, so an attack there raises none until something moves it;
  `OwnUnitDamagedEvent` reports every turn a unit of yours loses health or shields, whatever the camera shows. `Alert`
  has no `AlertError` or `TrainError`, which the game was never seen to raise
  ([game behavior](game-behavior/alerts-and-chat.md#alerts-and-the-camera)).

## Commands

[commands.md](../commands.md) says how a command is given, what it competes with, and how to learn what the game did
with it.

| python-sc2 | NachOS |
|---|---|
| `unit.move(p)`, `unit.attack(t)`, `unit(AbilityId.X, target)` | `unit.command(AbilityId.MOVE, target=p)`, or `units.command(...)` for several at once |
| `unit.train(t)`, `unit.warp_in(t, p)`, `unit.build(t, p)`, `unit.research(u)` | `unit.train(t)`, `unit.train(t, target=p)` for a warp gate, `unit.build(t, target=p)`, `unit.research(u)`, or `units.train(t)` and so on for several at once ([commands](../commands.md#training-building-and-researching)) |
| `bot.do(action)`, `await bot._do_actions(...)` | `unit.command(...)` or `units.command(...)`, sent once the turn's handlers have run |
| nothing | `unit.command(..., force=True)`, `unit.staged_commands`, `unit.pending_commands`, `unit.commands(since=t)` |
| `bot.do(action, queue=True)` | `unit.command(..., queued=True)` |
| `unit.orders`, `unit.is_idle` | the same, each order an `Order`, which python-sc2 calls a `UnitOrder` |
| `unit.orders[0]`, `unit.order_target` | `unit.current_order`, `None` for an idle unit, and its `target`, or `known_target` |
| `unit.is_moving`, `is_attacking`, `is_gathering`, `is_returning`, `is_repairing` | the same, on your own units, each the current order alone; NachOS has no id for `ATTACK_ATTACKTOWARDS` or `ATTACK_ATTACKBARRAGE`, which python-sc2's `is_attacking` counts too |
| `unit.is_using_ability(a)`, `is_collecting` | `unit.is_doing(a)`, one ability or several: `is_doing({AbilityId.GATHER, AbilityId.RETURN})`, each one id whatever the unit's type |
| `order.target`, a tag or a point | `order.target`, the unit or the point, raising `NotReportedError` for a unit the game names by a tag it never reports, and `order.known_target`, `None` there |
| nothing | `command.withdraw()` |
| the results `client.actions(...)` returns | `api.action_failures`, a refused command listed for each unit it named |

- **A command is something you hold on to until it is sent.** `command` returns a `Command` that can be withdrawn
  while the turn's handlers run; python-sc2 returns nothing. What the game refused shows in `api.action_failures` on the
  next turn, and what a unit then did, in its orders and in events.
- **A unit takes one command a turn, the last it was given**, apart from the abilities it carries out at once. There
  is no `bot.do` to call twice for two commands to one unit; the second replaces the first, as it would in game. A
  structure is no exception: of two trains given in a turn only the last goes out, and a reactor's second marine
  needs `queued=True` ([commands](../commands.md#one-command-a-unit-a-turn)). python-sc2 sends both, and the game
  queues and charges both.
- **A drone's morph is given to a larva, and a barracks's research to its tech lab.** python-sc2's `train` and
  `research` pick the unit themselves. In NachOS, as in the game, a larva's morph given to a hatchery is refused
  `NotSupported` (in game), so pick a larva from `api.units.own.of_type(UnitType.Larva)` and call
  `larva.train(UnitTypeId.DRONE)`. `hatchery.train(UnitTypeId.DRONE)` and `barracks.research(UpgradeId.STIMPACK)`
  raise `ValueError`, naming what does.
- **Each unit given a command carries it out.** What every unit of a command carries out, a move, an attack, a stim,
  goes out as one action naming them all, and so do commands of it given apart to one target in a turn, where
  python-sc2's `combine_actions` joins only neighboring ones ([commands](../commands.md#commands-sent-together));
  anything else, a train, an add-on, a morph or a spell, as an action to each, so three barracks given a marine train
  three (`AbilityData.multi_unit`). A research given to several units raises `ValueError`, and so does a build, a
  landing, a rooting or a warp-in given to several at one point, which only one of them could carry out: pick the unit.
- **An add-on given no target is sent aimed at the structure's own position.** python-sc2 sends it with no point,
  which the game drops in silence while a unit holds the add-on's site, and goes on dropping once the site is clear.
  NachOS's is built in the same place, and a held site shows in `api.action_failures`
  ([commands](../commands.md#one-command-a-unit-a-turn)).
- **Nothing is subtracted as you command, and nothing is checked.** python-sc2's `subtract_cost` keeps its own
  tally; NachOS reads what the game reports, which already counts a build's cost from the step it was given
  ([game behavior](game-behavior/abilities-and-orders.md#builds-and-work-lost)). It sends every command as given,
  whatever it costs, and `api.action_failures` lists what the game refused. Within a turn, `api.staged_cost`
  is what the turn's commands will cost, and `api.budget` what is left once they are paid
  ([commands](../commands.md#what-a-command-needs)).
- **A command a unit is already carrying out is left out for it**, as python-sc2's `prevent_double_actions` does for
  its first order, and NachOS keeps what is queued behind it too, since re-sending the order drops that queue in game
  ([commands](../commands.md#one-command-a-unit-a-turn)). To drop a queue on purpose, give the unit its current order
  with `force=True`.
- **A wrong target is a `TypeError`, not a verdict.** python-sc2 sends whatever you pass and the game answers
  `ERROR` a turn later. NachOS reads `target_type` off the ability and raises at the call site.
- **Unloading in place is `UNLOAD`, for every transport.** python-sc2 bots write `medivac(AbilityId.UNLOADALLAT_MEDIVAC,
  medivac)` and `bunker(AbilityId.UNLOADALL_BUNKER)`; NachOS sends `UNLOAD` to each as the game takes it, and raises
  `TypeError` for an `UNLOAD_AT` aimed at the transport itself. Likewise `SIEGE` stands for `SIEGEMODE_SIEGEMODE`,
  `MORPH_SURVEILLANCEMODE` and `MORPH_OVERSIGHTMODE`, and `UNSIEGE` for their ways back and the liberator's, whose siege
  at a point is `LIBERATOR_SIEGE_AT`, python-sc2's `MORPH_LIBERATORAGMODE`
  ([commands](../commands.md#one-command-a-unit-a-turn)).
- **Only a structure's last item can be cancelled, in either library.** An item in the middle of a queue takes a UI
  action that needs the structure selected and a feature layer, and both libraries ask for the raw interface alone
  ([game behavior](game-behavior/abilities-and-orders.md#cancels-and-refunds)).

## Debug, chat, the camera and leaving

[debugging.md](../debugging.md) says how a bot draws, cheats and creates units.

| python-sc2 | NachOS |
|---|---|
| `client.debug_text_world(text, p)`, `debug_line_out(p, q)`, `debug_box2_out(p)`, `debug_sphere_out(p, r)` | `api.debug.draw(p, DebugText(text))`, `draw(p, DebugLine(to=q))`, `draw(p, DebugBox(1, 1))`, `draw(p, DebugSphere(r))`, each shown for `shown_for=` and returning a `Drawing`; shapes compose in a `DebugGroup` |
| `client.debug_text_screen(text, pos)` | `api.debug.draw_text_on_screen(text, at=pos)` |
| a `color` of red, green and blue, as a tuple, a list or a `Point3` | `Color.RED`, or a tuple of the three |
| `await client._send_debug()`, after every step | nothing: sent after the turn's commands, at most every `api.debug.refresh_interval` |
| `client.debug_show_map()`, `debug_god()`, `debug_fast_build()` and the other switches | `api.debug.turn_on(Cheat.SHOW_MAP)`, `turn_off`, and `api.debug.cheats` |
| `client.debug_minerals()`, `debug_all_resources()`, `debug_upgrade()` | `api.debug.give_minerals()`, `give_resources()`, `give_upgrades()` |
| `client.debug_gas()` | nothing: it gives no vespene (in game) |
| `client.debug_create_unit([[t, n, p, 2]])` | `api.debug.create_units(t, at=p, count=n, owner=Alliance.ENEMY)` |
| `client.debug_kill_unit(units)`, `debug_set_unit_value(units, 2, v)` | `api.debug.kill(units)`, `api.debug.set_vitals(units, life=v)` |
| `client.debug_leave()` | `api.debug.surrender()`, and `declare_victory()` |
| `client.debug_hang(s)`, `debug_set_score(s)` | `api.client.debug([...])`, raw protocol messages |
| `bot.chat_send(text, team_only)` | `api.chat(text, team_only=...)`, sent with the turn's commands |
| `client.move_camera(p)`, `state.observation_raw.player.camera` | `api.camera.move_to(p)`, `api.camera.center` |
| `client.leave()` | `api.leave_game()`, at the end of the turn |

- **A drawing lasts the steps you give it, and goes out only when it changes.** python-sc2 forgets every drawing after a
  step, so a bot draws it again each step. NachOS keeps it `steps` steps, or until `drawing.remove()`, follows a unit it
  is drawn at until it dies, and sends it at most every `refresh_interval` ([debugging](../debugging.md#drawing)).
- **A cheat is turned on or off.** python-sc2's `debug_show_map()` switches the map, so a bot keeps its own flag; NachOS
  keeps `api.debug.cheats` and sends only a change.
- **A chat message of 1040 bytes or more raises `ValueError`.** It kills the game client (in game); python-sc2 sends
  it. Chat sent too fast is dropped by the game without a word, in either library.
- **Leaving reports a defeat.** python-sc2's `leave()` records one for itself, and NachOS's `play` returns
  `Result.DEFEAT`. A goodbye sent in the turn that leaves never arrives: send it two steps or more before.

## Errors

- **Everything NachOS raises for a failure of its own is a `NachOSError`.** python-sc2's `ProtocolError` with
  `is_game_over_error` true is `GameEndedError` here, and its `ConnectionAlreadyClosedError` is
  `ConnectionClosedError`. Where a built-in fits, the error is one too: `ConnectionClosedError` is a
  `ConnectionError`, and `ConnectionTimeoutError` a `TimeoutError`.

## Time

- **One game loop is one step, and every moment and length of game time is a `GameTime`.** `api.step` is
  python-sc2's `state.game_loop`, an int, and `api.time.seconds` its `time`. A `GameTime` adds to and compares with
  another alone, so `api.time > 120` raises `TypeError`: `api.time > GameTime(seconds=120)` says which unit.
  Where python-sc2 gives a length in seconds or in steps, as a float or an int, NachOS gives a `GameTime`: a cost's
  time, a cooldown, a score's idle time.
- **`api.time.to_string()` is python-sc2's `time_formatted` to the millisecond**, `"3:20.000"` where python-sc2 reads
  `"03:20"`, which tells every step from the next. `to_string(0)` reads whole seconds, `"3:20"`.
- **`api.time.seconds` differs from python-sc2's `time` in the last bit on about a quarter of steps.** Neither 22.4 nor
  1 / 22.4 is exact in binary. python-sc2 divides by 22.4 and NachOS multiplies by 1 / 22.4, and the two round
  differently. NachOS lands exactly on every whole second. python-sc2 overshoots the whole seconds in the top
  quarter of each power of two, so 15 seconds comes out as `15.000000000000002` and 60 as `60.00000000000001`. A
  test that compares the two needs a tolerance.

## Ids

- **The numbers are the same, but the names often are not.** The curated enums use the names players use:
  `PUNISHERGRENADES` is `CONCUSSIVE_SHELLS`, `TERRANBUILD_BARRACKS` is `BUILD_BARRACKS`, and `ADEPTPHASESHIFT` is
  `ADEPT_SHADE`. `UnitTypeId(old.value)` translates one to the other.
- **Two buffs are not the ids python-sc2's names suggest.** Concussive shells put `SLOW` on their target, never
  `DUTCHMARAUDERSLOW`, and an immortal's Barrier is `TAKENDAMAGE`, never `IMMORTALOVERLOAD`. NachOS calls them
  `BuffId.MARAUDER_CONCUSSIVE_SHELLS_SLOW` and `BuffId.IMMORTAL_BARRIER`, and leaves the other two out. A buff is
  named after the unit that causes it, so `STIMPACK` is `MARINE_STIMMED`.
- **The curated enums hold only what a melee game needs.** Calling an enum on an id it leaves out raises
  `ValueError`, as with any enum; NachOS reads ids with `read`, which raises `UncuratedIdError`, naming the id and
  what the raw catalog calls it. `sc2nachos.ids.raw` holds every id, under Blizzard's own names.
- **An uncurated id stops the game as the observation comes in** when it is a unit's type or an upgrade this
  player holds: both belong among the curated ids, so a game that reports one is a gap to fill. A buff, an effect or
  an ability read off a unit raises when it is read, and a handler of a buff event has every unit's buffs read each
  turn. python-sc2 has no curation to be missing from.
- **An ability is named after the unit that performs it, then what it does**: `BARRACKS_TRAIN_MARINE`,
  `SCV_BUILD_BARRACKS`, `LARVA_TRAIN_ZERGLING`, `HATCHERY_MORPH_LAIR`, `BURROW`,
  `ENGINEERING_BAY_RESEARCH_INFANTRY_ARMOR_1`. The performer carries the race, so the name drops it where
  `UpgradeId` has to keep it. python-sc2 keeps Blizzard's catalog spelling: `BARRACKSTRAIN_MARINE`,
  `TERRANBUILD_BARRACKS`, `RESEARCH_TERRANINFANTRYARMORLEVEL1`. An ability several units perform is named
  by what it does alone -- `BURROW`, `LIFT`, `ATTACK`.
- **An id is not the game's number, and no two ids of different kinds are equal.** `UnitTypeId.MARINE.game_id` is
  48, the `value` of python-sc2's, and `UnitTypeId.MARINE == 48` is false, as it is there. The game numbers each kind
  from zero, a supply depot and Infernal Pre-Igniter both 19, so python-sc2's `value`s of two kinds cannot be keys of
  one mapping; here a unit type and an upgrade can. `UnitTypeId(48)` and `UnitTypeId.read(48)` give the member. An id
  is never false, `AbilityId.NULL` neither.
- **The match enums are upper case**: `Race.TERRAN`, `Difficulty.VERY_HARD`, `Result.VICTORY`, and
  `AIBuild.RANDOM` for python-sc2's `AIBuild.RandomBuild`. They are `IntEnum`s of the game's numbers.

## Points, areas and grids

| python-sc2 | NachOS |
|---|---|
| `Point2`, `Point3` | `Point`, `Point3D` |
| `Rect` | `Rectangle`, which is neither a point nor a tuple |
| `PixelMap` | `Grid` |
| `p.to2`, `p.to3` | `p.ground`, `p.with_height(z)` |
| `p.offset(q)` | `p + q` |
| `p.rotate(angle)` | `p.rotated(angle)`, optionally `around=` another point |
| `p.rounded`, which floors | `Tile.at(p)`, the tile the point is on |
| `p.snap()` | `Tile.at(p).center` |

- **Equality is exact.** python-sc2 treats points as equal if every coordinate is within 1e-8, and counts a
  missing coordinate as zero, so `Point3((1, 2, 0)) == Point2((1, 2))`. NachOS points compare as the tuples they
  are.
- **The origin is truthy.** python-sc2 makes `Point2((0, 0))` falsy, so there `if point:` means "not the origin".
- **`direction_vector` returns a unit vector.** python-sc2's returns the sign of each axis, such as `(1, -1)`.
- **2D and 3D points do not mix.** python-sc2 silently pads with zeros or drops the height: `Point2 + Point3`
  loses the height, and `Point3.towards(Point2)` pulls the height toward zero. NachOS raises instead. Convert with
  `.ground` or `.with_height(z)`.
- **An array does not combine with a point.** `positions - point`, with `positions` an array of shape (N, 2),
  broadcasts in python-sc2, whose `Point2` is also a tuple, and raises `TypeError` here. Write
  `positions - numpy.asarray(point)`.
- **Methods that take a point take only a point.** python-sc2's also accept anything with a `.position`. In
  NachOS, pass the position itself.
- **A tile is no tuple.** python-sc2 names a grid cell by a `Point2` of its lower left corner, which unpacks and
  indexes; a `Tile` reads `tile.x` and `tile.y`, never equals a point, and is no array index. Hand python-sc2 or
  numpy `(tile.x, tile.y)`.
- **Grids are indexed `[x, y]`.** python-sc2's `PixelMap.data_numpy` is indexed `[y, x]`. `grid[point]` reads the
  tile any point falls in, where a `PixelMap` needs whole-number coordinates. Reading past the edge raises
  `IndexError`, or returns the grid's `outside` value if it has one, instead of failing an assert.

## Units

| python-sc2 | NachOS |
|---|---|
| `bot.all_units` | `api.units`, and `api.known_units` with the units out of sight |
| `bot.units`, `structures`, this player's | `api.units.own.non_structures`, `api.units.own.structures`; `api.units` is every unit |
| `bot.workers`, `townhalls`, `gas_buildings` | `api.units.own.workers`, `townhalls`, `gas_buildings` |
| `bot.mineral_field`, `vespene_geyser` | `api.units.mineral_fields`, `geysers` |
| `bot.enemy_units`, `enemy_structures` | `api.units.enemy.non_structures`, `api.units.enemy.structures` |
| `unit.tag`, to tell units apart | `unit.id` |
| `unit.is_mine`, `is_enemy` | `unit.is_own`, `unit.is_enemy`; `isinstance(unit, OwnUnit)` narrows to your own unit's reads |
| `unit.is_snapshot`, `is_visible` | `unit.visibility is Visibility.IN_FOG`, `unit.is_visible`, which is false once the unit leaves the observation; `unit.is_listed` while the observation lists it, cloaked or remembered in the fog included |
| `unit.age`, `age_in_frames`, `is_memory`, of a unit kept from an earlier step | nothing: a unit is updated in place every observation, and `unit.is_listed` false once the observation leaves it out; `unit.first_seen` and `unit.last_seen`, the first and the last observation that showed it visible, each `None` if none has |
| `unit.is_ready`, `weapon_cooldown` | `unit.is_complete`, `weapon_cooldown`, a `GameTime` |
| nothing | `unit.morph_progress` of a command center, hatchery, lair or spire morphing, or of a cocoon or a lurker egg, whose progress the game does not report: a `Progress` with what it becomes, its `fraction` and its `time_left`, timed from the observation before the one that first showed it |
| `unit.buff_duration_remain`, `buff_duration_max` | `buff_duration_remaining`, `buff_duration_max`, on this player's own units alone, as the game reports them to no one else: each a `GameTime`, or `None` where nothing is timed |
| `unit.health_percentage`, `shield_percentage`, `energy_percentage` | `unit.health_fraction`, `shield_fraction`, `energy_fraction` |
| `unit.repairable` | `unit.is_repairable`, with `unit.total_repair_cost` and `unit.required_repair_cost` from its health now, each a `Cost` with its steps; not for the other races' mechanical units, which python-sc2 calls repairable, since none was measured |
| `unit.shield_health`, `shield_health_max` | `unit.life`, `life_max` |
| `unit.cargo_left` | `unit.cargo_max - unit.cargo_used` |
| `unit.add_on_tag`, `engaged_target_tag`, `order.target` as a tag | `unit.add_on`, `engaged_target`, `order.target` as the unit |
| `unit.is_constructing_scv` | `unit.is_constructing`, from the order on, as python-sc2's is, and for any unit ordered to place a structure, a probe or a drone on its way, a queen placing a tumor and a barracks building its add-on among them; or once the structure is placed `unit.construction is not None`, with `structure.builder` |
| `unit.has_add_on`, `has_reactor`, `has_techlab` | `unit.add_on is not None`, `unit.has_reactor`, `unit.has_tech_lab`, and `unit.production_capacity`, how many it trains at once |
| `unit.add_on_position`, `add_on_land_position` | `unit.add_on_position` of a landed barracks, factory or starport alone, which the type checker refuses on any other type; nothing for where a host lands to join an add-on, 2.5 left of it and 0.5 above |
| `unit.is_carrying_resource`, `is_carrying_minerals`, `is_carrying_vespene` | `unit.is_carrying_resource`, `is_carrying_minerals`, `is_carrying_gas`, every race's gas one buff, `BuffId.CARRYING_GAS`; in both, a worker carrying gas from a rich geyser carries nothing, as the game gives it no buff ([game behavior](game-behavior/damage-and-buffs.md#buffs)) |
| `unit.has_buff(b)` | `unit.has_buff(b)`, or any of several |
| `unit.can_be_attacked`, of an enemy | `unit.is_visible`, which a remembered structure and an undetected unit are not; it is true of a cloaked unit of your own or an ally's, which python-sc2 calls not attackable |
| `unit.distance_to(p)` | `unit.distance_to(p)`, a point or a unit, between positions |
| `unit.is_facing(t, angle_error)`, `relative_facing(t)` | `unit.time_to_face(t, facing_tolerance=angle_error) == GameTime(steps=0)`, which is false for a type `time_to_face` gives `None`, and `unit.position.angle_to(t)` less `unit.facing`, wrapped into -π to π as python-sc2 does; `time_to_face` is the time the unit's turn toward `t` takes once its order lands, at the turn rate measured for its type, `unit_data.turn_rate`, which python-sc2 has none of, as it has nothing of `unit_data.moves_while_turning` |
| nothing, for whether a unit fires facing its target | `weapon.turns_to_fire`, false for one that fires at any angle, a battlecruiser's or a planetary fortress's among them |
| `unit.name` | `unit.type_id.name` |
| `unit.real_speed`, `calculate_speed(upgrades)` | `unit.current_speed`, with upgrades, creep and buffs; `unit.speed_with(...)`, with any left out; see below |
| `unit.ground_range`, `air_range`, `ground_dps`, which count no upgrade | the same, which count them, a dps per second of Faster speed; with `unit.ground_weapon`, `air_weapon`, `ground_damage`, `air_damage`, and `unit.weapon_against(target)` |
| `unit.can_attack_ground`, `can_attack_air` | `unit.ground_weapon is not None`, `air_weapon`; `unit.weapon_against(target) is not None` against one target |
| `unit.is_melee` | `unit.is_melee`, a ground range above 0 and at most 1 |
| `unit.target_in_range(t, bonus_distance)` | `unit.has_in_range(t, margin=...)` |
| `units.in_attack_range_of(u)`, the units `u` can hit | `units.in_range_of(u)`, the units `u` has in range; and `units.having_in_range(target)`, the units that have `target` in range |
| `unit.calculate_damage_vs_target(t)[0]` | `unit.damage_against(t)`, one attack as the target stands |
| `unit.bonus_damage_against_target(t)` | `unit.bonus_damage_against(t)`, the bonus summed over the target's attributes, 0 without |
| `unit.calculate_dps_vs_target(t)` | `unit.dps_against(t)`, per second of Faster speed |
| `unit.weapon_ready` | `unit.is_weapon_ready`, on your own units, which is true too while an attack is under way, its cooldown reading zero |
| `unit.armor + unit.armor_upgrade_level` | `unit.armor` |
| `units.find_by_tag(t)`, `by_tag(t)` | `units.get(unit_id)`, `units.by_id(unit_id)` |
| `self.units.find_by_tag(t)` is `None`, for a unit of yours that left the observation | `unit.is_commandable` is false, on the unit kept: inside a transport or a gas building, under a neural parasite, or dead; and `units.commandable` |
| `units.tags_in(ts)`, `tags_not_in(ts)` | `units.with_ids(ids)`, `units.without_ids(ids)` |
| `units.of_type(UnitTypeId.MARINE)` | `units.of_type(UnitType.Marine)`, typed as marines; a `UnitTypeId` is still taken, untyped |
| `units.exclude_type(t)` | `units.excluding_type(t)` |
| `unit.type_id == UnitTypeId.MARINE`, to then use it as a marine | `UnitType.Marine.includes(unit)`, which narrows it |
| `mineral_ids`, `geyser_ids`, `ALL_GAS`, sets of type ids | `UnitType.AnyMineralField.type_ids`, `AnyVespeneGeyser.type_ids` and `GasBuilding.type_ids`, the same types; every type and group has its `type_ids`, for a type with no unit |
| `units.owned`, `structure`, `ready`, `not_ready` | `units.own`, `units.structures`, `units.complete`, `units.not_complete` |
| `units.flying`, `not_flying` | `units.air`, `units.ground`, a structure remembered in the fog counting as on the ground |
| `units.visible` | `units.visible` |
| nothing, a collection being new every step | `units.alive`, `units.dead`, `units.listed` and `units.not_listed`, for a collection kept from an earlier observation |
| `units.closer_than(d, p)`, `further_than(d, p)` | `units.within(d, of=p)`, a point, a unit or several, which counts a unit at exactly `d`, and `units.beyond(d, of=p)` |
| `units.filter(lambda u: u.position in area)` | `units.inside(areas)`, `units.outside(areas)`, one area or several |
| `units \| other`, `units - other`, `units.sorted(key, reverse)` | `units.combined_with(other)` and `units.without(other)`, by NachOS id, `other` one unit or several, and `units.sorted(key, reverse=...)`, `reverse` keyword-only, each a collection |
| `units.closest_n_units(p, n)` | `units.closest_n_to(n, p)`, `p` a point or a unit, as in `closest_to`, `sorted_by_distance_to` and `closest_distance_to` |
| nothing | `units.doing(a)`, your own units whose current order is `a` or one of several, and `units.with_buff(b)` |
| `sum(u.health for u in units)`, and so on | `units.health`, `shield`, `life` and `energy`, each with its `_max` and its `_fraction`, the fraction of the totals rather than the mean of the units', and `units.supply_used` |
| `units.amount`, `exists`, `empty`, `first` | `len(units)`, `bool(units)`, `not units`, `units[0]` |
| `units.random` | `random.choice(units)` |

- **A unit is one object under one id for the whole game.** The game's tags do not identify a unit: each time a
  structure goes out of sight it is replaced by a remembered copy under a new tag, and a mineral field starts the
  game as one. NachOS follows a structure through those swaps, so it keeps its object and id, and `unit.tag` is
  only the game's current handle. An id's first digit is the unit's alliance when first seen, 1 for yours and 4 for
  the enemy's; the rest counts that alliance's units. python-sc2 builds new objects every step, keyed by tag.
- **A bot's data for each unit goes in a `UnitDict`**, keyed by the unit: a dict that forgets a unit once it is dead.
  A dict keyed by tag, as a python-sc2 bot keeps one, loses a structure each time it goes out of sight.
- **A unit out of the observation is unlisted, not gone.** It keeps what it last read, `is_listed` is false, and it
  is in `api.known_units` but not `api.units`. If it comes back, as a unit leaving a transport or an enemy walking back
  into sight does, it is the same object. Only death ends it: `is_dead` becomes true.
- **The game reports only the deaths you can see.** A structure that burns down or is killed out of sight stays
  remembered until its spot is in sight again; NachOS then finds it missing and marks it dead. A structure that can
  lift off or uproot may have moved instead, so it stays unlisted until it turns up. python-sc2 drops the remembered
  copy and says nothing.
- **A drone that becomes a structure is unlisted until the structure finishes or dies, then dead**, up to an observation
  after the structure's `OwnConstructionFinishedEvent`. If the structure is cancelled, the drone comes back as the same
  object ([game behavior](game-behavior/units.md#units-coming-changing-and-going)). `builder` links the two
  for your own drones only, since only your own units' orders are reported.
- **A unit refers to other units by object.** An order's target, a rally target, a passenger, an add-on and an
  engaged target are units, unlisted or dead ones included; python-sc2 gives tags to look up. An order aimed at
  nothing has `None` for its target; python-sc2's is `0`.
- **`builder` and `construction` link a structure and what builds it.** `structure.builder` is the SCV building it,
  the queen planting a creep tumor, the barracks, factory or starport building its add-on, or the drone that became
  it, and `scv.construction` the structure. Both read `None` once it is finished, while it is halted, and for a
  Protoss structure. python-sc2 has `is_constructing_scv` and no link; it is true from the order on, while the SCV
  walks to the site, whereas `construction` is `None` until the structure is placed, and `is_constructing` is true
  from the order on, as python-sc2's is.
- **A remembered structure reads as it was last seen.** Its position and type are current; its health, contents
  and buffs are as of `unit.last_seen`. python-sc2 reads the zeros the game sends for them.
- **What the game never showed raises `NotReportedError`**: the health of a cloaked enemy never detected, or the
  contents of a mineral field no one has looked at. python-sc2 answers 0.
- **Orders, cargo, harvesters, rally points and weapon cooldown are on `OwnUnit` only**, the class of your own
  units, since the game reports them for nobody else's. python-sc2 has them on every unit, where an enemy is always
  `is_idle`. `units.own` is typed as your own units, and `units.idle` exists only on them. A unit taken over by a
  neural parasite changes class, and changes back, so a unit you kept may be an enemy `Unit` now:
  `unit.is_commandable` says whether it is yours and in the observation.
- **A unit's type is a type parameter too.** `UnitType` has a class for every type, `UnitType.Marine`, whose `id`
  is its `UnitTypeId`, and for the groups the game's tables put them in: `UnitType.Terran`, `UnitType.Structure`,
  `UnitType.ProtossStructure`. `Unit[UnitType.Marine]` is a marine, and a read only some types have is an error on
  the others, and on a group wider than them:
  - `is_powered`, for a Protoss structure, and `builder`, for any structure;
  - `mineral_contents`, for a mineral field, and `vespene_contents`, for a geyser or a gas building;
  - `assigned_harvesters` and `ideal_harvesters`, for a townhall or a gas building;
  - `add_on`, `has_reactor` and `has_tech_lab`, for a barracks, a factory or a starport, and `add_on_position` for a
    landed one.

  A unit typed `Unit[Any]` reads as any type, as python-sc2's does; on a `Unit[UnitType.AnyType]` such a read is an
  error until `UnitType.ProtossStructure.includes(unit)` narrows it. The type checker cannot follow a morph: a
  `Unit[UnitType.SiegeTank]` that sieges is still typed a siege tank.
- **Workers, townhalls, mineral fields, geysers and gas buildings are groups of `UnitType`**, `UnitType.Worker`,
  `Townhall`, `AnyMineralField`, `AnyVespeneGeyser` and `GasBuilding`, which `Units` also reads as `workers`,
  `townhalls`, `mineral_fields`, `geysers` and `gas_buildings`. A MULE is not a worker, and a lifted command center
  is a townhall. `UnitType.MineralField` and `UnitType.VespeneGeyser` are the plain kinds alone. `UnitType.Structure`
  and `UnitType.NonStructure` divide any collection into its `structures` and `non_structures`: a lifted barracks is a
  structure, and a larva, an egg and a sieged tank are not.
- **Velocity is built in.** `unit.velocity` is in distance per second, measured between its last two observations.
- **A unit's weapons, speed and armor include its owner's upgrades.** Yours come from the observation, the enemy's
  from `api.enemy.upgrades`. python-sc2's `real_speed` includes only your own upgrades and needs
  `calculate_speed(upgrades)` for anyone else's, and its `ground_range`, `ground_dps` and `armor` include none. For
  another set of upgrades, read `unit.type_data.with_upgrades(set)`.
- **A dps is per second of Faster speed, and counts what the game does.** `weapon.dps` and `unit.dps_against` divide by
  `average_cooldown`: `base_cooldown`, the tables' cooldown sped up by Adrenal Glands and Resonating
  Glaives, and the random delay the game adds to every attack, half a step on average. `dps_against` counts stim too,
  and `weapon.damage_against` works out one attack from a target's attributes, armor and shields alone. python-sc2's
  `ground_dps` is per Normal second, which leaves it 1.4 times too low, and leaves out the delay. NachOS also gives the
  battlecruiser, the oracle, the void ray and the sentry the weapons it measured, an oracle's only while the beam is on,
  and takes nothing off that beam for armor, as the game takes nothing. A hallucination does no damage. `weapon_against`
  picks a weapon as python-sc2 does, the ground one for a colossus where there is one, and `has_in_range` keeps
  python-sc2's rule: exact for a unit that can move firing at a unit, it reaches some 0.13 too far for a sieged tank
  and up to some 0.31 for a structure, firing or fired at ([game behavior](game-behavior/damage-and-buffs.md)).
- **`weapon_cooldown` reads zero while an attack is under way**, for up to 8 steps before it by type, and a move
  given then cancels the attack unless it comes in the last step. A unit that moves off between attacks waits for the
  cooldown to rise ([game behavior](game-behavior/damage-and-buffs.md)).
- **The enemy's upgrades are read off its units, once, for the whole player.** The game reports nothing of the
  enemy's upgrades beyond the attack, armor and shield levels on each unit in sight, and those belong to the player
  and the unit's line: a marine at attack level 2 puts the first two Terran Infantry Weapons into
  `api.enemy.upgrades`, and every enemy marauder then counts them, in the fog as much as in sight. An ultralisk's
  armor is left out, since 2 could be two levels or Chitinous Plating. Anything the game never reports, such as
  Grooved Spines, a bot adds with `api.enemy.assume_upgrades` and takes back with `forget_upgrades`. The extension
  `UpgradeInference` also reads what only an upgrade brings about: an enemy warp gate or burrowed unit, a stimmed,
  charging, lunging or cloaked enemy, a marine at 55 health, a unit of yours slowed by concussive shells or matrixed,
  an enemy storm, and the speed upgrades enemy units move at, such as Metabolic Boost
  ([extensions](../extensions.md#nachoss-own)). python-sc2 leaves all of this to the bot, per call.
- **`unit.armor` is what a unit in sight reports, so it is exact.** For a unit out of sight it is what the enemy is
  known to have.
- **`unit.shield_armor` is the shields level its owner has**, which python-sc2 writes as
  `enemy_shield_armor = target.shield_upgrade_level` inside `calculate_damage_vs_target`. The game's tables carry no
  shield armor at all ([game behavior](game-behavior/damage-and-buffs.md#damage-energy-and-spells)).
- **`unit.current_speed` is how fast a unit can move where it stands**: its type's speed with its owner's upgrades, on creep
  as measured for each type, since creep speeds up a drone, a queen and a locust otherwise than a zergling, times what
  each buff it wears makes of it, as measured, for a unit in sight ([game behavior](game-behavior/units.md#moving)).
  `unit.speed_with(buffs=False, on_creep=False)` is the speed off creep with no buff, and `on_creep=True` the same on
  creep, for planning a path; `upgrades=False` leaves the upgrades out. python-sc2's `real_speed` counts creep and buffs
  too.
- **Speeds are per second of the game's Faster speed, as `velocity` is.** The game's tables give them per second of
  its Normal speed, 16 steps, which python-sc2 hands on, so its code multiplies by 1.4 to get the distance a unit
  covers in a real second. NachOS has done that already: a zergling's `type_data.speed` is 4.13, not 2.95.
- **`armor_upgrade_level` is armor, not a count of levels**, where `attack_upgrade_level` is a count
  ([game behavior](game-behavior/units.md#what-is-reported-of-a-unit)).
- **Reaper grenades, force fields and the parasitic bombs vipers leave behind stay units**, and are not in
  `api.effects`. python-sc2 moves them into `state.effects`, a bomb as `PARASITICBOMB`; in NachOS a force field is
  among the map's units as `FORCE_FIELD`, a grenade among its thrower's as `REAPER_GRENADE`, a structure as the tables
  have it, and a bomb among its viper's player's as `PARASITIC_BOMB_LEFT_BEHIND`, once its target has died or the bomb
  has run out. Until then a bomb is its target's buff, `VIPER_PARASITIC_BOMB`. Leave them all out of an army count and
  a count of structures ([game behavior](game-behavior/units.md#what-an-observation-lists)).
- **Blips and placeholders are not units.** Neither has a tag. python-sc2 has `bot.blips` and puts placeholders in
  `all_units`; NachOS has neither yet.
- **`life` is health and shield together.** The protocol calls health alone life; NachOS does not.
- **A collection never changes.** python-sc2's `Units` is a list you can append to; NachOS's is a fixed sequence,
  and every filter returns a new one. It equals another `Units` of the same units in the same order, but never a
  list, as python-sc2's does.
- **Collections are combined with `Units.combined(a, b, ...)`**, or `a.combined_with(b)` for `b` one unit or several.
  Each keeps a unit where it first appears and knows it by its NachOS id. python-sc2 spells it `a | b` and `a + b`.
- **Your own data about a unit is keyed by the unit or its id.** A unit takes no attributes of yours, and its class
  is not yours to subclass. A `UnitDict` forgets a unit once it is dead; a `weakref.WeakKeyDictionary` keyed by unit
  never does, as NachOS keeps every unit it has seen all game.

## The state

| python-sc2 | NachOS |
|---|---|
| `state.score.killed_minerals_army` | `api.score.killed_minerals.army`, and `.total` across the categories |
| `state.score.collected_minerals`, `collection_rate_*`, `spent_*` | `api.score.collected.minerals`, `collection_rate`, `spent`, each a `Resources` |
| `state.score.total_value_units`, `killed_value_structures` | `api.score.total_value.units`, `killed_value.structures` |
| `state.score.idle_worker_time`, `idle_production_time`, in seconds | `api.score.idle_worker_time`, `idle_production_time`, each a `GameTime` |
| `bot.minerals`, `vespene` | `api.resources.minerals`, `vespene`, and `api.budget.covers(cost)` against a cost |
| `bot.supply_used`, `supply_cap`, `supply_left`, `supply_army`, `supply_workers` | `api.supply.used`, `cap`, `left`, `army`, `workers` |
| `bot.idle_worker_count`, `army_count`, `warp_gate_count` | `api.ui_unit_counts.idle_workers`, `army`, `warp_gates` |
| `bot.race`, `player_id` | `api.player.race`, `api.player.id` |
| `race_worker[race]`, `race_townhalls[race]` | `race.worker_type`; `race.starting_townhall_type`, where `api.units.own.townhalls` are all of this player's; and `race.supply_type` |
| `bot.enemy_race` | `api.enemy.race`, `None` until known; `api.enemy.requested_race` reads `RANDOM` |
| `game_info.players`, `player_races` | `api.player` and `api.enemy`, each with its `id`, races and `name`; reading `api.enemy` raises `NoEnemyError` in a game with no other player |
| `opponent_id`, a ladder argument | `api.enemy.ladder_id`, from the ladder's `--OpponentId`; `None` outside a ladder game |
| `state.upgrades` | `api.upgrades` |
| `bot.tech_requirement_progress(t) == 1` | `api.is_unlocked(t)`, a unit type or an upgrade, whether this player has every tech and upgrade it needs, the producer's tech lab apart; `api.techs`, the `Tech`s its finished structures grant |
| `bot.already_pending(t)` | `len(api.in_production(t))`, without the turn's commands and those sent too lately to show, which are in `unit.pending_commands`; each an `InProduction`, a `Progress` with its `product`, `fraction`, `total_time` and `time_left`, and its `producer` and its `unit` once it stands |
| `bot.already_pending_upgrade(u)` | `api.researches.get(u)`, `None` when nothing researches it, else a `Research`, a `Progress` with its `fraction` and `time_left`, and its structure; once done, `u in api.upgrades` |
| `state.visibility[p] == 2`, `> 0` | `api.vision.in_sight[p]`, `api.vision.explored[p]`, and `api.vision.last_in_sight[p]`, the step it was last in sight |
| `state.creep` | `api.creep` |
| `state.effects` | `api.effects` |
| `state.common.larva_count` | `len(api.units.own.of_type(UnitType.Larva))` |
| `state.dead_units`, `chat`, `actions`, `alerts` | events: see Events |
| `state.action_errors` | `api.action_failures`, each an `ActionFailure`, which is a report and not an exception |

- **The enemy's race is `None` until it is known, never `RANDOM`.** A game of two gives it from the start, as it
  does a Random player's, and `EnemyRaceKnownEvent` comes on the first turn; only a computer that asked for Random
  shows its race with its first unit ([game behavior](game-behavior/protocol.md)). No player has a name, so
  python-sc2's `name` reads empty where NachOS's reads `None`.
- **Each read answers from the last observation, and nothing is read until asked for.** There is no `state`
  object to hold on to; `api.score` read next turn is next turn's score.
- **Half a supply is kept.** The game rounds the supply in use, and the army's, down: one zergling leaves it where
  it was. python-sc2 counts zerglings and banelings to round it up instead; NachOS adds the half back, so
  `api.supply.used` reads `14.5`.
- **The larva count is always zero.** The game reports `larva_count` as 0 with larva at the hatchery, so NachOS
  leaves it out. Count the larva units.
- **The idle times are whole steps.** The game counts them in seconds of its Normal speed, 16 steps each, which
  python-sc2 hands on as they are. Each is summed over the idle units: two idle workers add two steps a step.
- **The recent APM is left out of the score**, since it reads zero in a game played through the raw interface.
- **The grids are the map's shape.** `api.vision`'s grids and `api.creep` cover the playable area and read `False`,
  or -1 for `last_in_sight`, past it, as `api.map.pathing` does, so they combine with it directly.

## The map

| python-sc2 | NachOS |
|---|---|
| `game_info.map_name` | `api.map.name` |
| `game_info.pathing_grid`, `in_pathing_grid(p)` | `api.map.pathing`, `api.map.pathing[p]` as the game began; `api.pathing.grid` now, asked of the game once a turn that reads it, blocking the structures in sight |
| `game_info.placement_grid`, `in_placement_grid(p)` | `api.map.placement`, `api.map.placement[p]` as the game began; `api.placement.free` now |
| `can_place(building, p)` | `api.placement.is_free(t, at=p)` |
| `find_placement(building, near, max_distance)` | `api.placement.nearest_free(t, near=near, max_distance=d)`, the nearest site rather than a random one, or `None` |
| `find_placement(..., addon_place=True)` | `nearest_free(..., margin=(0, 2, 0, 0))`, two tiles kept free right of its every row, where the add-on covers the lower two |
| nothing | `api.placement.reserve(t, at=p, margin=m)`, ground kept out of the grids for a build not given yet, with `margin` as `is_free` takes it |
| `game_info.terrain_height`, `get_terrain_z_height(p)` | `api.map.height`, `api.map.height_at(p)` |
| `await client.query_pathing(a, b)`, `query_pathings(pairs)`, asked of the game | `api.pathing.query_distance(a, b)`, `query_distances(pairs)`, asked of the game; or `api.pathing.cheapest_paths_from(a).distances[b]` over the turn's grid, which leaves a structure `a` lies in as the game does |
| `game_info.map_center` | `api.map.playable_area.center` |
| `start_location` | `api.map.start_location`, or `api.player.start_location`, its `StartLocation` |
| `enemy_start_locations` | `api.map.opponent_start_locations`, or `api.enemy.start_location`, its `StartLocation`, on a map of two starts or once `api.enemy.assume_start_location` names one |
| `game_info.map_ramps` | `api.map.ramps` |
| `game_info.vision_blockers` | nothing; see below |
| `ramp.points`, `ramp.upper`, `ramp.lower` | `ramp.tiles`, `ramp.top`, `ramp.bottom` |
| `ramp.top_center`, `ramp.bottom_center`, `ramp.center` | `ramp.top.center`, `ramp.bottom.center`, `ramp.tiles.center` |
| `main_base_ramp` | `api.player.start_location.main_ramp`, and `api.enemy.start_location.main_ramp` for the enemy's main |
| `ramp.corner_depots`, `ramp.depot_in_middle`, `ramp.depot_locations` | `api.placement.terran_wall(ramp)`'s `near_depot`, `far_depot` and `middle_depot` |
| `ramp.barracks_correct_placement`, `ramp.barracks_in_middle` | its `barracks_with_add_on`, with its `add_on`, and `barracks_in_wall` |
| `ramp.barracks_can_fit_addon` | `wall.barracks_with_add_on == wall.barracks_in_wall` |
| `ramp.protoss_wall_pylon`, `protoss_wall_buildings`, `protoss_wall_warpin` | `api.placement.protoss_wall(ramp)`'s `pylon`, `near_building` and `far_building`, and `gap` |
| nothing | `ramp.orientation`, the `Direction` it climbs, and `ramp.width`; `api.map.all_start_locations` |
| nothing | a `StartLocation`'s `natural`, `line_third` and `triangle_third`, and its `main_area`, the main's ground; any expansion's `plateau()` |
| `expansion_locations_list` | `[expansion.center for expansion in api.expansions]` |
| `expansion_locations_dict` | each expansion's `mineral_fields` and `geysers`, its units for the whole game |
| `get_next_expansion()` | the first of `api.expansions` whose `townhall` is `None` |
| `owned_expansions` | `[expansion for expansion in api.expansions if isinstance(expansion.townhall, OwnUnit)]` |

- **A wall is `None` rather than an exception**, on a ramp whose top, as NachOS reads it, is not 2 wide, or which does
  not climb along a diagonal. python-sc2 works from its own `upper`, which can differ: on three mains of the pool
  it reads five tiles where NachOS reads two. On every main of the pool the sites are python-sc2's, and on one left of
  its ramp both libraries' barracks with room for its add-on closes the wall only once the add-on stands
  ([game behavior](game-behavior/map.md)). A wall is asked of a main's ramp, and its near and far corners go by that
  main's start, where python-sc2 reads the bot's own start for its Protoss wall alone, whichever ramp it is asked of.
- **The grids cover the playable area and no more.** A grid's `values[0, 0]` is the playable area's lower left
  corner, not the map's. Past the playable area, pathing and placement read `False` and height raises.
- **The grids refuse writes.** python-sc2 rebuilds the pathing grid every step, so a write into it lasted one
  step. A grid the map hands out is `readonly`, so a write raises `TypeError`; `copy()` gives one you can change.
- **Height is the ground's height, not a byte, and python-sc2 decodes the byte a little low.** Its
  `terrain_height` holds the byte the game sends. Its `get_terrain_z_height` computes `-16 + 32 * byte / 255`,
  which reads up to 0.03 below where units stand ([game behavior](game-behavior/map.md)).
- **A tile's height is its center's.** The game sends the height at each tile's lower left corner, and python-sc2
  reads that as the tile's, which on a ramp or beside a cliff can be well off the tile's ground. `api.map.height`
  averages the tile's corners on its own side of any cliff, and `api.map.height_at(p)` interpolates between them.
- **A ramp's ends are the tiles within a byte of its highest and lowest, and come out the same size whichever
  way it faces.** python-sc2's `upper` and `lower` are the tiles sharing the highest and lowest terrain byte, read
  at each tile's lower left corner, so a ramp and its mirror image give ends of different sizes -- 13 and 6 tiles
  for two halves of the same map. NachOS reads the height at the tile's center, which is symmetric, and allows a
  byte because a row straight across a ramp is not quite level where the corners under it differ.
- **A patch of ground is a ramp as a whole, and no patch is dropped for being small.** python-sc2 asks of each
  tile alone whether the nine terrain bytes around it are equal, calls it a ramp point if they are not, and then
  throws away any group of fewer than 8. NachOS groups the ground a unit can walk over but cannot build on and
  reads the whole patch: one whose heights span half a level or more climbs from one level to the next, and is a
  ramp. On the 2026 ladder pool the two find the same ramps, tile for tile.
- **There is no `vision_blockers`, because the map's grids cannot tell.** Nothing in `ResponseGameInfo` tells a
  bridge, a stand of trees and the ground under an indestructible doodad apart
  ([game behavior](game-behavior/map.md)). python-sc2's `vision_blockers` is that whole
  mixture: on PylonAIE_v4 it calls 33 tiles of each of the map's two bridges a vision blocker. A bot that needs the
  real ones can find them in a game, from what its units can and cannot see.
- **The expansions are where the game takes a townhall, by pathing distance.** `api.expansions` comes nearest this
  player's start first by pathing distance; python-sc2's list has no order, and the nearest in a line is the wrong
  natural on 3 maps of the 2026 pool. On that pool both find the same expansions, but python-sc2 puts 4 where
  the game takes no townhall: both of Magannatha's gold bases, on a Xel'Naga tower, and two of LeyLines' bases, a
  tile too close to their resources. NachOS finds each spot by the rule the game was measured to follow, with towers
  and debris in the way ([game behavior](game-behavior/map.md)). Each expansion says its pathing distance from this
  player's start, `pathing_distance_from_start`, walked around every mineral field and geyser, which the game's grid
  leaves out but for this player's own, and one where a player starts is a `StartLocation`.
- **Where a structure may stand is read, not asked.** python-sc2's `can_place` and `find_placement` ask the game each
  time. `api.placement` reads it from what NachOS knows, in three layers: `static`, the map's buildable ground less its
  geysers and collapsible towers; `dynamic`, true where no structure in sight or remembered in the fog stands, and no
  mineral field; and `reserved`, the ground under this player's builds not standing yet. `free` combines them, and
  `free_for(unit_type)` keeps to creep or off it as the type needs, and a townhall off the ground around resources.
  `is_free` and `nearest_free` answer for one structure, by the `footprint` each type was measured to cover in game;
  a grid's `fits_footprint` and `where_footprint_fits` do it for any grid. Power and units in the way are the bot's to
  add.
- **No wall-in placements.** python-sc2's `Ramp` also says where to put supply depots and a barracks to wall off a
  ramp, and raises on any ramp whose shape it does not expect. NachOS has no equivalent yet.
- **A pathing distance with no path is `math.inf`.** python-sc2's `query_pathing` returns `None` and `query_pathings`
  0.0. A start inside a structure paths out of it; an end inside one has no path (in game).

## The tables

| python-sc2 | NachOS |
|---|---|
| `game_data` | `api.data` |
| `game_data.units[unit_type.value]` | `api.data.units[unit_type]` |
| `game_data.abilities`, `game_data.upgrades` | `api.data.abilities`, `api.data.upgrades`, `api.data.effects` |
| `unit_data.cost` | `unit_data.cost`, a `Cost` of minerals, vespene, supply and steps: what the command that made one cost, an orbital command's own 150 where python-sc2's is 550; see below |
| `unit_data.cost.time`, in steps | `unit_data.build_time`, a `GameTime`, a morph's own alone, as python-sc2's, but rounded up to a whole step, and the lurker's the 403 steps it took in game, where python-sc2 reads its row's 553.33, and the archon's the 192 it took, where python-sc2 reads its row's none; `unit_data.cost.time` is that of the last step that cost anything, a sieged tank's the tank's |
| `unit_data._proto.food_required`, `food_provided` | `unit_data.supply_used`, `unit_data.supply_provided` |
| `unit_data._proto.movement_speed`, and python-sc2's `1.4 *` before it | `unit_data.speed`, per second of Faster speed |
| `unit_data._proto.weapons` | `unit_data.weapons`, with the battlecruiser's, oracle's, void ray's and sentry's, which the rows leave out, as measured |
| `unit_data.unit_alias` | `unit_data.equivalent_types`, the `UnitType` group of the types a unit converts between and back rather than one type they count as: `UnitType.AnySiegeTank` for a siege tank sieged or not, and the type's own class for any other type, where python-sc2 reads `None`. Test a type with `UnitTypeId.SIEGE_TANK in unit_data.equivalent_types.type_ids`. A warp gate is with the gateway and a hellbat with the hellion, where python-sc2 reads `None`. Apart, where python-sc2 reads another type: an adept's shade, from its adept; a disguised changeling, a queen's or a burrowed creep tumor and a flying locust, none converted back and forth at will, from a plain one, though `UnitType.AnyChangeling`, `AnyCreepTumor` and `AnyLocust` hold them; a gas building on a rich geyser, from the plain one, though `UnitType.AnyRefinery`, `AnyExtractor` and `AnyAssimilator` hold both; and each rock or geyser of the map's, from a plain one |
| `unit_data.tech_alias` | `unit_data.techs_granted`, the `Tech`s it grants rather than the types it counts as; `unit_data.equivalent_types` for the types a unit converts between |
| `unit_data.creation_ability.exact_id` | `unit_data.creation_ability` |
| `upgrade_data.research_ability.exact_id` | `upgrade_data.research_ability` |
| `upgrade_data.cost.time`, in steps | `upgrade_data.cost.time`, a `GameTime` |
| `weapon.speed`, in Normal-speed seconds | `weapon.base_cooldown`, a `GameTime`; `average_cooldown` counts the random delay the game adds to each attack |
| `weapon.damage_bonus` | `weapon.damage_bonuses`, by the attribute each is earned by |
| `ability_data.link_name`, `button_name`, `friendly_name` | nothing; see below |
| `ability_data.is_building` | `ability_data.needs_placement` |
| `game_data.calculate_ability_cost(a)` | `ability_data.cost`, what the game charges as it is given |
| `bot.calculate_cost(x)` | `unit_data.cost` for a unit type, half a larva's morph for a zergling; `upgrade_data.cost` for an upgrade; `ability_data.cost` for an ability, nothing for a switch, where python-sc2's for a sieged tank is a tank's whole cost |
| `bot.calculate_supply_cost(t)` | `unit_data.supply_used`, the supply one takes; `unit_data.cost.supply` is the supply the command that made one cost, which counts what it frees too, -1 for a spawning pool, whose drone is used up, where python-sc2 answers 0 |
| `bot.calculate_unit_value(t)` | `unit_data.total_cost`, what every command that made one cost: 550 for an orbital command, 350 for a hatchery, two high templar's 100/300 for an archon, nothing for a MULE |
| `bot.can_afford(x)` | `api.budget.covers(cost)`, with `cost` as for `calculate_cost`: it takes off the turn's commands, and a command that takes no supply goes though the army stands over the cap |
| `unit_data._proto.tech_requirement`, `require_attached` | `data.units[performer].ability_requirements[ability]`; see below |
| `UNIT_TRAINED_FROM[t]` | `data.units[t].producers` |
| `UPGRADE_RESEARCHED_FROM[u]` | `data.upgrades[u].researchers` |
| `TRAIN_INFO[maker][t]`, `RESEARCH_INFO[maker][u]` | `data.units[maker].ability_requirements[ability]`, or every maker's together, `data.units[t].tech_requirements` and `data.upgrades[u].tech_requirements` |
| `TERRAN_TECH_REQUIREMENT` and its siblings | `data.units[t].tech_requirements.techs`, `Tech`s rather than unit types |
| `EQUIVALENTS_FOR_TECH_PROGRESS` | `data.types_granting(tech)`, every type whose `techs_granted` hold it |
| `UNIT_ABILITIES[t]` | `data.units[t].abilities` |
| `GENERIC_REDIRECT_ABILITIES` | nothing: a unit type's own id of an action reads as the action's |
| a requirement's `requires_power` | `unit_data.needs_power` |
| nothing | `ability_data.products`, by the type that carries it out, and `unit_data.morphed_from` |
| `DAMAGE_BONUS_PER_UPGRADE`, `SPEED_UPGRADE_DICT`, `SPEED_INCREASE_DICT` | `unit_data.upgrades`, `unit_data.with_upgrades(upgrades)` |
| nothing | `upgrade_data.upgrade_type` and `upgrade_data.level`: the upgrade level units report an upgrade adds to, and which level of its line it is |

- **A table is keyed by the id itself.** python-sc2 keys by the number inside it, so every lookup reads
  `units[UnitTypeId.MARINE.value]`.
- **No row carries a name**: the curated id is a better one than the game gives. A unit type, upgrade or effect
  names itself exactly as the catalog does, so `RawUnitTypeId(row.id.game_id).name` is the game's spelling. An
  ability has three names and none of them is it
  ([game behavior](game-behavior/upgrades-and-tables.md)), and python-sc2 carries all three.
- **An action several unit types perform has one id.** The game gives each type its own -- `HARVEST_GATHER_SCV`,
  `HARVEST_GATHER_PROBE` and `HARVEST_GATHER_DRONE` in python-sc2's spelling -- and a unit is offered and reports its
  own, though the game takes the action's id as an order for any of them. NachOS curates only `GATHER`, and reads each
  type's own as it: it is what you command, what a unit is offered and what it reports, and a table holds a row for the
  action alone, whose `id` is its own. python-sc2 folds the same way in `AbilityData.id`, which returns the remapped id
  while `exact_id` returns the row's own, and keeps both spellings in `AbilityId`. NachOS also reads the liberator's
  siege and the archon's merge as the ids given, which neither the game's rows nor python-sc2 link
  ([game behavior](game-behavior/abilities-and-orders.md#ids-what-a-unit-is-offered-ordered-and-runs)). A leveled
  research keeps an id per level and has no general one: python-sc2's `RESEARCH_TERRANINFANTRYWEAPONS` has no
  counterpart, and `ENGINEERINGBAYRESEARCH_TERRANINFANTRYWEAPONSLEVEL1` is
  `ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1`.
- **A table holds only the rows a bot can name.** It keeps the rows of the game's catalog that the curated ids
  name and drops the rest, so nothing it hands back is a number without a word for it. python-sc2 filters on the
  `available` flag instead, which filters nothing ([game behavior](game-behavior/upgrades-and-tables.md)).
- **A field naming something uncurated reads `None`, except where an override names what works.** Eight rows name a creation ability that does nothing, or none
  ([game behavior](game-behavior/abilities-and-orders.md#ids-what-a-unit-is-offered-ordered-and-runs)); for these,
  `creation_ability` is the ability that works, `ZERGLING_MORPH_BANELING`, `HYDRALISK_MORPH_LURKER`, the plain gas
  builds and so on, from `gamedata/_techtree/_overrides.py`, which the tech tree sweep checks in game each time it runs
  (`docs/maintaining/curating-ids.md`). python-sc2 papers over only the lurker, by writing `MORPH_LURKER` into the
  message it was handed, and keeps the rest, because the game marks them available. The rest name an ability nothing can
  order, such as a changeling's disguise, and read `None`.
- **There is no ability for unloading one passenger.** The game takes it only as a UI action, which NachOS has
  no path for yet ([game behavior](game-behavior/abilities-and-orders.md#loading-and-unloading)), so `UNLOAD`,
  and `UNLOAD_AT` put everyone down at once.
- **A cost is minerals, vespene, supply and time.** python-sc2's `Cost` carries a `time` in steps too, which its
  `__add__` adds and its `__eq__` ignores, and for a morph it is the morph's alone, an orbital command's 560. So is
  NachOS's `unit_data.cost.time`, a `GameTime`, the time of its last step that cost anything: an orbital command's 560,
  and a sieged tank's the tank's 720, since a switch costs nothing. NachOS's `Cost` adds, subtracts, scales and compares
  every field; costs added up add their times, which is production time one after another, not how long they take side
  by side. What a player holds is `Resources`, minerals and vespene alone, which adds, subtracts, scales, divides,
  answers `covers` and takes the `minimum` and `maximum` of each resource; `cost.resources` is what to hold against it.
  `ResourcesAndSupply` holds the supply too: what is left to spend, `api.budget`, and what the turn's commands take,
  `api.staged_cost`; `api.budget.covers(cost)` asks for supply only of a cost that takes some. Each of the
  three adds and subtracts only its own kind, but a `Cost` comes off a `ResourcesAndSupply` without its time. Its
  amounts are fractional, since half a cost and an average cost are ordinary things to want; what the game gave stays
  whole until something divides it. `cost.is_free` says whether a cost takes no minerals, vespene or supply, whatever
  its time.
- **A unit type's cost is what the command that made one cost, and an ability's what giving it costs.**
  python-sc2's `unit_data.cost` hands the game's number back as it is, an orbital command's 550 with the command
  center's 400 in it. NachOS's is that of the last step that cost anything, an orbital command's 150, as
  `COMMAND_CENTER_MORPH_ORBITAL_COMMAND` costs, an extractor's 25 and a baneling's 25/25
  ([game behavior](game-behavior/upgrades-and-tables.md)). Every form of a unit costs the same: a sieged tank the
  tank's 150/125, though the siege costs nothing. An archon, a MULE and an auto-turret cost nothing, whatever their
  rows hold. `unit_data.total_cost` adds up every step back to the first, an orbital command's 550 and a hatchery's
  350 with its drone, where the game's row reads 325; an archon counts two high templar. python-sc2 subtracts in
  `morph_cost` and `calculate_ability_cost` off a hand-written
  `UNIT_TRAINED_FROM`; two of its hard-coded corrections are stale, since the game's rows now price a reactor 50/50
  and a tech lab 50/25, and its `cost_zerg_corrected` is wrong for the hatchery, whose row is 325 rather than the
  drone's 50 and a hatchery's 300. An action several types perform costs the same whichever does it, every tech lab
  50/25.
- **A rich gas building's build time is its plain one's.** python-sc2's `cost.time` reads the game's row, which can
  give it none; NachOS's `build_time` reads its plain building's ([game behavior](game-behavior/upgrades-and-tables.md)).
- **The relations between the tables were swept in game, not read from the game's files**, since `RequestData` holds
  little of them ([game behavior](game-behavior/upgrades-and-tables.md)). python-sc2's dicts come from
  sc2-techtree, which read an older patch's data files; NachOS's come from `tools/sweep_tech_tree.py`, which asks the
  game what each unit type is offered and sees what goes when a structure dies or an upgrade finishes
  (`docs/maintaining/curating-ids.md`). Where the two disagree, the game says a probe is offered a gateway and a forge
  once a nexus stands, whatever the pylons, and a roach a ravager once a roach warren stands, where python-sc2 says a
  pylon and a hatchery.
- **Requirements belong to a unit type and an ability together**, since one ability can need different things of
  different types: a burrowed roach moves only once Tunneling Claws is researched, and nothing else needs anything
  to move. `units[t].ability_requirements` holds an entry for every ability `units[t]` is offered, even one that
  needs nothing. A required structure is a `Tech`, which a player has while a structure of a type granting it
  stands, where python-sc2 names a unit type and lists what counts as it apart: `units[t].techs_granted` says what a
  type grants, a greater spire `Tech.SPIRE` and `Tech.GREATER_SPIRE`, and `api.data.types_granting(tech)` lists the
  types granting one. A required tech lab is apart, `needs_tech_lab`, and has to be the unit's own, as python-sc2's
  `requires_techlab` says; nothing requires a reactor. Every type that makes a unit type or researches an upgrade
  needs the same for it, so `unit_data.tech_requirements` and `upgrade_data.tech_requirements` hold what each maker
  needs ([game behavior](game-behavior/upgrades-and-tables.md)).
- **Power is the structure's, not the ability's.** An unpowered gateway is offered nothing it trains, which
  python-sc2 writes as `requires_power` on each ability; NachOS has `needs_power` on the unit type.
- **A unit type is offered what the game offers it, less what does not work.** Once Burrow is researched, every
  zerg unit that burrows is offered every zerg unit's burrow, and given any of them burrows as itself, so a
  zergling is offered `BURROW` by its own burrow alone, and `BURROW`'s `products` make a burrowed
  zergling of a zergling and a burrowed roach of a roach.
  A cancel, a halt or an unload counts among a type's `abilities` though it is offered only while there is something
  to cancel, halt or unload. A warp gate warps in the six units a gateway trains, each by an ability of its own:
  `WARP_GATE_WARP_IN_ZEALOT`'s `products` are `{WARP_GATE: ZEALOT}`. A zealot's `creation_ability` is
  `GATEWAY_TRAIN_ZEALOT`, whose `performers` hold no warp gate.
- **`morphed_from` names the unit type used up making another**, where the unit commanded becomes the product or is
  gone: a larva for a zergling, a drone for a spawning pool, a command center for an orbital command, a siege tank
  for a sieged one. An SCV, a probe and a barracks make theirs beside themselves. A morph's `cost` is that of its own
  step, its `ability_data.cost`.
- **What an upgrade changes was swept in game too, and is added, not multiplied.** python-sc2 writes
  `DAMAGE_BONUS_PER_UPGRADE` and its speed dicts by hand, the speeds as factors. `unit_data.upgrades` holds what
  `tools/sweep_upgrades.py` read off the game's rows after each upgrade, plus every upgrade that raises a level the
  type's units report without changing the row: a shields level for every protoss type, and the attack levels for a void
  ray, a carrier and a sentry, which the rows give no weapon. Those rows take in weapon damage, bonuses and range, armor
  and speed, and nothing else, and Anabolic Synthesis counts there whether or not the ultralisk is on creep. Where the
  two disagree, the game says a cyclone's attack level adds 1 where python-sc2 says 2; Flux Vanes, Gravitic Boosters,
  Muscular Augments and Anabolic Synthesis speed up by other factors; Pneumatized Carapace speeds up an overlord
  transport too; Adaptive Talons changes no lurker's speed; and python-sc2's Rapid Deployment is an upgrade the game no
  longer has ([game behavior](game-behavior/upgrades-and-tables.md)). NachOS adds what `tools/sweep_combat.py` measured
  beside them: 1 a hit for each attack level on the battlecruiser's, void ray's and sentry's measured weapons, and the
  attack speed of Adrenal Glands, 1.4 times, and Resonating Glaives, 1.45, which divide the tables' cooldown ([game
  behavior](game-behavior/damage-and-buffs.md)).
- **A row is as it stands before any upgrade, unless `with_upgrades` made it.** Asked again later in a game, the
  game folds in the asking player's upgrades, and only that player's, though a unit type has one row; NachOS asks
  once.
- **Reading the tables leaves the message they came from alone.** Building python-sc2's `GameData` writes
  `MORPH_LURKER` over the lurker row in the `ResponseData` it was handed, so whatever reads that message afterwards
  sees the substitution rather than what the game said.
- **There is no buff table.** `BuffData` carries an id and a name and nothing else, and the name is the id's.
