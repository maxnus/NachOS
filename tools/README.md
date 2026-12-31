# Tools

The sweeps measure what the game does, need StarCraft II installed and take minutes; what they find goes on its topic's
page under [`docs/reference/game-behavior/`](../docs/reference/game-behavior/README.md). The generators turn what a
sweep wrote, or the vendored data, into source, and run without the game. Each tool's docstring says what it does and
what it takes. Before measuring anything in game, look here: a sweep may already do it.

| To | Run | Starts the game |
|---|---|---|
| Find what the game does with an order, how long a gas building takes to build, and how long what a unit makes has left against the progress it reports | `uv run python tools/sweep_orders.py`, which writes its trials as JSON, or with `production-times` for the last | yes |
| Find which alerts a game raises, and when | `uv run python tools/sweep_alerts.py` | yes |
| Find what the game does with debug commands, chat, leaving, the pathing query and saving a replay, how its tables differ from the corpus's, and what it says of each player | `uv run python tools/sweep_requests.py` | yes |
| Find what the game does when it plays a replay back: a player's view against the game as it was played, the fog off and player 0, what the fog off shows of units unseen, what it answers in a replay, how a replay ends, and how fast one plays back and records | `uv run python tools/sweep_replays.py`, or with `views`, `requests`, `ending`, `unseen`, `scouting` or `speed` | yes |
| Find the buffs a game puts on units | `uv run python tools/sweep_buffs.py` | yes |
| Find what the game lists of a structure in the fog seen again between two observations, and of one killed out of sight and made again at its point | `uv run python tools/sweep_fog.py`, or with `retag` or `rebuilt` | yes |
| Find what the game reports of how long a force field, a reaper's grenade, a MULE and broodlings have left, to the player who made them and to its enemy | `uv run python tools/sweep_timed_life.py`, or with `force-field`, `grenade`, `mule` or `broodlings` | yes |
| Sweep the tech tree again | `uv run python tools/sweep_tech_tree.py`, a game as each race, then `uv run python tools/generate_tech_tree.py` | yes |
| Find what each upgrade adds to each unit type | `uv run python tools/sweep_upgrades.py`, then `uv run python tools/generate_tech_tree.py` | yes |
| Measure every structure's footprint, and what lies under the map's rocks | `uv run python tools/sweep_placement.py footprints` or `ground-under-rocks`, then `uv run python tools/generate_footprints.py` | yes |
| Find how far an attack reaches, what one hit takes off, what the units the tables give no weapon do, what speeds an attack up, how far apart shots come and what random delay each draws, what the cooldown reads between them, what an attack speed-up does to the delay, whether a move cancels a shot, and what the enemy sees of a missile's shot: its target, when it came and when it lands | `uv run python tools/sweep_combat.py range`, `damage`, `no-weapon`, `attack-speed`, `shot-timing`, `delay-bounds`, `delay-weapons`, `delay-sped-up`, `cooldown-trace`, `move-before-shot` or `enemy-view` | yes |
| Find what the game's pathing grid shows as a game goes on, what each structure blocks for walking, and what the pathing query does from inside one | `uv run python tools/sweep_pathing.py timeline`, `footprints` or `inside` | yes |
| Measure how long one SCV takes to repair each Terran mechanical type, and what it costs | `uv run python tools/sweep_repair.py`, then `uv run python tools/generate_repair_steps.py` | yes |
| Measure how much vespene workers collect from a refinery in a set time, on plain gathers, speed collected by `SpeedMining.collect`, and with moves of several kinds at a trip's ends, on lanes, by way of waypoints and with one collector yielding to another, at one to three a geyser, and how long they stay inside and where they go in and come out | `uv run python tools/sweep_gas.py`, which writes its trials as JSON, or with `--collectors`, `--variants`, `--seeds` and `--replays`, a folder to save each game's replay into | yes |
| Measure how each unit type turns, and whether it turns to fire | `uv run python tools/sweep_turning.py`, then `uv run python tools/generate_turning.py` | yes |
| Measure how fast each unit type a speed upgrade changes moves, with the upgrade and without, on creep and off, and as a hallucination; every other Zerg ground type on creep and off; and units stimmed, slowed by concussive shells, a fungal or a time warp, and run through inhibitor zones, alone, two at once and on creep | `uv run python tools/sweep_movement.py`, or with `terran`, `zerg`, `protoss` or `rivals`, the game of two players | yes |
| Play a sample of bots' replays back as each player, recording how the enemy's units of the types a speed upgrade changes moved and when each player's upgrades finished, count the votes each window and band would give against the truth, and check what upgrade inference's rule assumes | `uv run python tools/replay_movement.py play <folder of replays>`, then `summarize`, or `check` | yes |
| Benchmark the build planner, on its defaults but for `opening` and `stages`: each solve's time, reward, gap and counts, and what its plan starts first | `uv run python tools/benchmark_planner.py reference`, or with `replans`, from two states in the middle of a game, `items`, a wide reward's 38 items, `opening`, every start whole on a fine grid from the game's start, without and with earliest starts, `stages`, the reward of `opening` in one stage and in four, or `cancellations`, the states of `replans` with structures going up, without cancelling, with it, and with it under a restart delay, and `--time-limit`, `--solver`, `--half-lives` and `--horizon` | no |
| Time what upgrade inference's speed upgrades cost a turn, with them and without, over recorded games, and the time spent in the speed code itself | `uv run python tools/time_speed_upgrades.py`, or with the recordings to time | no |
| Find where a townhall may stand around resources, and check the expansions by it | `uv run python tools/sweep_townhall_placement.py` | yes |
| Look at the ramps on a map | `uv run python tools/show_ramps.py` | yes |
| Check that the walls `api.placement` gives close each main's ramp of the pool | `uv run python tools/sweep_walls.py`, or with the maps to check | yes |
| Record the corpus again, and the game's data `sc2nachos.testing` ships from it | `uv run python tools/record_corpus.py`, then `uv run python tools/write_shipped_game_data.py` | yes |
| Read again what the AI Arena ladder's image carries, which `sc2nachos.aiarena` leaves out of a bot's zip, in the image itself, with Docker; with no Docker here, the ladder release check reads it and keeps what it wrote as its `ladder-image` artifact | `uv run python tools/write_ladder_image_packages.py aiarena/arenaclient-bot-base:v0.9.0` | no |
| Regenerate the raw ids | `uv run python tools/generate_ids.py`, after refreshing `data/stableid.json` as [curating ids](../docs/maintaining/curating-ids.md) says | no |
| Regenerate `UnitType` | `uv run python tools/generate_unit_types.py`, after changing `UnitTypeId` | no |
| Regenerate `ActionResult` | `uv run python tools/generate_action_results.py`, after a protocol release adds results | no |
| List the multi-line docstrings, to check each after a round of doc edits | `uv run python tools/list_multiline_docstrings.py` | no |
| Build the API reference, a page for each public module, as the release publishes it | `uv run python tools/build_api_reference.py`, into `build/api-reference` | no |

`_sandbox.py` is what the in-game tools share: a game to play, free ground to put structures on, and the requests they
make of the game.

Measure as a bot plays: ask for an observation after every step, and turn on no cheat the measurement can do without.
The game's answer to a command has turned on both, as an add-on given to a structure whose site a unit holds
([not understood yet](../docs/reference/game-behavior/not-understood-yet.md),
[cheats](../docs/reference/game-behavior/cheats.md)).
