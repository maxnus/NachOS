"""The game data, from tables written here and from the recorded games."""

import math
from dataclasses import replace
from pathlib import Path

import pytest
from s2clientprotocol import common_pb2, data_pb2, sc2api_pb2

from sc2nachos.gamedata import (
    Attribute,
    CommandBehavior,
    Cost,
    CreepRequirement,
    GameData,
    Resources,
    ResourcesAndSupply,
    TargetDomain,
    TargetType,
    Tech,
    UnitTypeUpgrade,
)
from sc2nachos.gamedata._ability_data import _cost_of_making
from sc2nachos.gamedata._game_data import _build_time_of_stages_that_cost, _step_costs
from sc2nachos.gamedata._missing_attacks import MISSING_WEAPONS
from sc2nachos.gamedata._sent_as import SentAs
from sc2nachos.gamedata._techtree import (
    COCOON_PRODUCTS,
    COST_OVERRIDES,
    KEEPS_ORDERS_ABILITIES,
    MISNAMED_RESEARCH_ABILITIES,
    UNIT_TYPE_BUILD_TIME_OVERRIDES,
    UNIT_TYPE_COST_OVERRIDES,
    UNNAMED_CREATION_ABILITIES,
)
from sc2nachos.gametime import GameTime
from sc2nachos.geometry import Footprint
from sc2nachos.ids import AbilityId, EffectId, UnitTypeId, UpgradeId
from sc2nachos.ids.raw import RawAbilityId, RawUnitTypeId
from sc2nachos.match import Race
from sc2nachos.protocol import Recording
from sc2nachos.units import UnitType

CORPUS = sorted((Path(__file__).parent / "corpus").glob("*.sc2rec"))

# What the game charges when each of these is ordered, as opposed to what its type's row holds. A morph, an add-on
# and a structure were each measured from the refund a cancel gives back, three quarters of the charge rounded up
# (tool `sweep_orders`, docs/reference/game-behavior/abilities-and-orders.md); the rest are the game's long-standing
# prices (stated).
_CHARGED = {
    AbilityId.BARRACKS_TECH_LAB_RESEARCH_STIMPACK: Cost(100, 100),
    AbilityId.BARRACKS_TRAIN_MARINE: Cost(50, 0, 1),
    AbilityId.CARRIER_BUILD_INTERCEPTORS: Cost(15, 0),
    AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND: Cost(150, 0),
    AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS: Cost(150, 150),
    AbilityId.COMMAND_CENTER_TRAIN_SCV: Cost(50, 0, 1),
    AbilityId.DRONE_MORPH_EXTRACTOR: Cost(25, 0, -1),
    AbilityId.DRONE_MORPH_HATCHERY: Cost(300, 0, -1),
    AbilityId.DRONE_MORPH_SPAWNING_POOL: Cost(200, 0, -1),
    AbilityId.GATEWAY_MORPH_WARP_GATE: Cost(0, 0),
    AbilityId.BUILD_REACTOR: Cost(50, 50),
    AbilityId.BUILD_TECH_LAB: Cost(50, 25),
    AbilityId.GHOST_ACADEMY_BUILD_NUKE: Cost(100, 100),
    AbilityId.HATCHERY_MORPH_LAIR: Cost(150, 100),
    AbilityId.LAIR_MORPH_HIVE: Cost(200, 150),
    AbilityId.LARVA_MORPH_ZERGLING: Cost(50, 0, 1),
    AbilityId.LIBERATOR_SIEGE_AT: Cost(0, 0),
    AbilityId.NEXUS_TRAIN_PROBE: Cost(50, 0, 1),
    AbilityId.OVERLORD_MORPH_OVERLORD_TRANSPORT: Cost(25, 25),
    AbilityId.PROBE_BUILD_PYLON: Cost(100, 0),
    AbilityId.ROACH_MORPH_RAVAGER: Cost(25, 75, 1),
    AbilityId.SCV_BUILD_SUPPLY_DEPOT: Cost(100, 0),
    AbilityId.ZERGLING_MORPH_BANELING: Cost(25, 25),
}

# The refund a cancel gave back, at real prices, in the observation the cancel landed in (tool `sweep_orders`).
_REFUNDED = {
    AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND: Resources(113, 0),
    AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS: Resources(113, 113),
    AbilityId.BUILD_TECH_LAB: Resources(38, 19),
    AbilityId.SCV_BUILD_SUPPLY_DEPOT: Resources(75, 0),
}


# The upgrade table has dead ids too: it says these three are researched by the `ArmoryResearchSwarm` spelling. An
# armory is never offered that spelling, ordering it does nothing, and no curated id names it.
# `gamedata/_techtree/_overrides.py` names the `ArmoryResearch` spelling an armory offers and runs.
_RESEARCHED_BY_A_DEAD_ID = frozenset(MISNAMED_RESEARCH_ABILITIES)

# Rows naming a maker the game no longer honors: tested in game, none is ever offered and ordering one does nothing.
# `gamedata/_techtree/_overrides.py` names the ability that works for each.
_DEAD_MAKERS = {
    UnitTypeId.LURKER: RawAbilityId.LurkerAspectMPFromHydraliskBurrowed_LurkerMPFromHydraliskBurrowed,
    UnitTypeId.BANELING: RawAbilityId.MorphZerglingToBaneling_Baneling,
    UnitTypeId.AUTO_TURRET: RawAbilityId.RavenBuild_AutoTurret,
    UnitTypeId.LOCUST: RawAbilityId.SpawnInfestedTerran_LocustMP,
    UnitTypeId.PURIFICATION_NOVA: RawAbilityId.PurificationNovaMorph_PurificationNova,
}
# Rows naming a maker nothing can order: the game itself disguises a changeling, collapses a tower and lifts a
# locust, and a bare tech lab or reactor is a tech requirement no unit is ever built as.
_NO_MAKER = {
    UnitTypeId.CHANGELING_MARINE: RawAbilityId.DisguiseAsMarineWithoutShield_Marine,
    UnitTypeId.CHANGELING_MARINE_SHIELD: RawAbilityId.DisguiseAsMarineWithShield_Marine,
    UnitTypeId.CHANGELING_ZEALOT: RawAbilityId.DisguiseAsZealot_Zealot,
    UnitTypeId.CHANGELING_ZERGLING: RawAbilityId.DisguiseAsZerglingWithoutWings_Zergling,
    UnitTypeId.CHANGELING_ZERGLING_WINGS: RawAbilityId.DisguiseAsZerglingWithWings_Zergling,
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_PURIFIER: RawAbilityId.MorphToCollapsiblePurifierTowerDebris,
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_RAMP_LEFT_ROCK: RawAbilityId.MorphToCollapsibleRockTowerDebrisRampLeft,
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_RAMP_LEFT_ROCK_GREEN: (
        RawAbilityId.MorphToCollapsibleRockTowerDebrisRampLeftGreen
    ),
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_RAMP_RIGHT_ROCK: RawAbilityId.MorphToCollapsibleRockTowerDebrisRampRight,
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_RAMP_RIGHT_ROCK_GREEN: (
        RawAbilityId.MorphToCollapsibleRockTowerDebrisRampRightGreen
    ),
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_ROCK: RawAbilityId.MorphToCollapsibleRockTowerDebris,
    UnitTypeId.COLLAPSIBLE_TOWER_DEBRIS_TERRAN: RawAbilityId.MorphToCollapsibleTerranTowerDebris,
    UnitTypeId.LOCUST_FLYING: RawAbilityId.LocustMPMorphToAir_LocustMPFlyingSwoop,
    UnitTypeId.REACTOR: RawAbilityId.ReactorMorph,
    UnitTypeId.TECH_LAB: RawAbilityId.TechLabMorph,
}
_DEAD_LURKER_MORPH = _DEAD_MAKERS[UnitTypeId.LURKER]

# The game's row for a marine, cut down to the fields the tests read.
_BONUS_AGAINST_ARMORED = data_pb2.DamageBonus(attribute=data_pb2.Attribute.Armored, bonus=10.0)
_MARINE = data_pb2.UnitTypeData(
    unit_id=UnitTypeId.MARINE.game_id,
    race=common_pb2.Race.Terran,
    mineral_cost=50,
    food_required=1.0,
    build_time=400.0,
    ability_id=RawAbilityId.BarracksTrain_Marine,
    attributes=[data_pb2.Attribute.Light, data_pb2.Attribute.Biological],
    weapons=[data_pb2.Weapon(type=data_pb2.Weapon.TargetType.Any, damage=6.0, attacks=1, range=5.0, speed=0.86)],
)


class TestResources:
    def test_amounts_add_and_subtract(self) -> None:
        assert Resources(50, 25) + Resources(100, 0) == Resources(150, 25)
        assert Resources(150, 25) - Resources(50, 25) == Resources(100, 0)

    def test_subtracting_more_than_there_is_says_how_short_it_is(self) -> None:
        assert Resources(50, 0) - Resources(75, 25) == Resources(-25, -25)

    def test_an_amount_totals_both_of_its_halves(self) -> None:
        assert Resources(150, 125).total == 275
        assert (Resources(50, 0) * 4).total == 200

    def test_an_amount_negates(self) -> None:
        assert -Resources(50, 25) == Resources(-50, -25)
        assert Resources(150, 50) + -Resources(50, 25) == Resources(100, 25)

    def test_an_amount_scales_by_a_count_from_either_side(self) -> None:
        assert Resources(50, 25) * 4 == 4 * Resources(50, 25) == Resources(200, 100)

    def test_an_amount_takes_a_fraction_of_itself(self) -> None:
        assert Resources(400, 300) / 2 == Resources(400, 300) * 0.5 == Resources(200, 150)
        assert Resources(50, 25) * 0.5 == Resources(25, 12.5)

    def test_what_the_game_gave_stays_whole_until_it_is_divided(self) -> None:
        """The tables are in whole minerals, and adding or scaling by a count keeps them that way."""
        marine = Resources(50, 0)
        assert isinstance((marine * 4 + marine).minerals, int)
        assert not isinstance((marine / 3).minerals, int)

    def test_a_bank_covers_what_it_has_enough_of(self) -> None:
        bank = Resources(150, 50)
        assert bank.covers(Resources(150, 50))
        assert bank.covers(Resources(100, 0))
        assert not bank.covers(Resources(100, 75))
        assert not bank.covers(Resources(200, 0))

    def test_covering_is_not_an_ordering(self) -> None:
        """Neither of these covers the other, so `covers` cannot be spelled `>=`."""
        assert not Resources(100, 0).covers(Resources(0, 100))
        assert not Resources(0, 100).covers(Resources(100, 0))

    def test_the_minimum_and_the_maximum_take_each_resource_on_its_own(self) -> None:
        assert Resources(100, 50).minimum(Resources(75, 80)) == Resources(75, 50)
        assert Resources(100, 50).maximum(Resources(75, 80)) == Resources(100, 80)

    def test_zero_is_none_of_either(self) -> None:
        assert Resources(0, 0) == Resources.ZERO
        assert Resources(100, 25) + Resources.ZERO == Resources(100, 25)

    def test_the_maximum_with_nothing_drops_what_is_owed(self) -> None:
        assert Resources(-25, 40).maximum(Resources.ZERO) == Resources(0, 40)

    def test_amounts_can_be_summed_from_nothing(self) -> None:
        costs = [Resources(50, 0), Resources(100, 25), Resources(0, 75)]
        assert sum(costs, start=Resources.ZERO) == Resources(150, 100)


class TestCost:
    def test_a_cost_adds_subtracts_and_scales_its_supply_and_time_with_the_rest(self) -> None:
        marine = Cost(50, 0, 1)
        assert marine + Cost(100, 25, 2) == Cost(150, 25, 3)
        marine_time, marauder_time = GameTime(steps=400), GameTime(steps=640)
        assert Cost(50, 0, 1, time=marine_time) + Cost(100, 25, 2, time=marauder_time) == Cost(
            150, 25, 3, time=GameTime(steps=1040)
        )
        assert Cost(50, 0, 1, time=marine_time) * 0.25 == Cost(12.5, 0, 0.25, time=GameTime(steps=100))
        assert Cost(550, 0, 0) - Cost(400, 0, 0) == Cost(150, 0)
        assert 3 * marine == marine * 3 == Cost(150, 0, 3)

    def test_a_cost_shares_out_and_negates_as_resources_do(self) -> None:
        assert Cost(150, 0, 3) / 3 == Cost(50, 0, 1)
        assert -Cost(50, 25, 1) == Cost(-50, -25, -1)

    def test_a_cost_holds_its_minerals_and_vespene_as_resources_for_the_purse(self) -> None:
        """Supply is room under the cap, not something a player holds, so it is left out."""
        cost = Cost(150, 100, 2)
        assert cost.resources == Resources(150, 100)
        assert Resources(200, 100).covers(cost.resources)

    def test_a_cost_is_free_with_no_minerals_vespene_or_supply_whatever_its_time(self) -> None:
        assert Cost(0, 0, time=GameTime(steps=16)).is_free
        assert not Cost(0, 25).is_free
        assert not Cost(0, 0, -1).is_free


class TestResourcesAndSupply:
    def test_it_covers_another_amount_with_at_least_its_minerals_its_vespene_and_its_supply(self) -> None:
        left = ResourcesAndSupply(150, 50, 2)
        assert left.covers(Cost(150, 50, 2))
        assert not left.covers(Cost(151, 0))
        assert not left.covers(Cost(0, 51))
        assert not left.covers(Cost(50, 0, 3))
        assert left.covers(ResourcesAndSupply(150, 50, 2))
        assert not left.covers(ResourcesAndSupply(0, 0, 3))
        assert left.covers(Resources(150, 50))
        assert not left.covers(Resources(150, 51))

    def test_what_takes_no_supply_is_covered_however_little_is_free(self) -> None:
        """Over the cap, once units that provided supply are lost, a player can still build what provides more."""
        over_the_cap = ResourcesAndSupply(400, 0, -3)
        assert over_the_cap.covers(Cost(100, 0))
        assert over_the_cap.covers(Cost(200, 0, -1))
        assert over_the_cap.covers(Resources(400, 0))
        assert not over_the_cap.covers(Cost(50, 0, 1))

    def test_paying_takes_off_the_supply_too_and_may_leave_it_negative(self) -> None:
        left = ResourcesAndSupply(100, 0, 2)
        left -= Cost(50, 0, 1, time=GameTime(steps=272))
        assert left == ResourcesAndSupply(50, 0, 1)
        assert left - ResourcesAndSupply(150, 25, 2) == ResourcesAndSupply(-100, -25, -1)

    def test_paying_for_a_spawning_pool_frees_the_supply_of_the_drone_it_uses_up(self) -> None:
        assert ResourcesAndSupply(200, 0, 0) - Cost(200, 0, -1) == ResourcesAndSupply(0, 0, 1)

    def test_it_adds_scales_shares_out_and_negates_part_by_part(self) -> None:
        marine = ResourcesAndSupply(50, 0, 1)
        assert marine + ResourcesAndSupply(100, 25, 2) == ResourcesAndSupply(150, 25, 3)
        assert 3 * marine == marine * 3 == ResourcesAndSupply(150, 0, 3)
        assert ResourcesAndSupply(150, 0, 3) / 3 == marine
        assert -marine == ResourcesAndSupply(-50, 0, -1)

    def test_it_holds_its_minerals_and_vespene_as_resources_and_a_cost_its_parts_but_the_time(self) -> None:
        assert ResourcesAndSupply(150, 100, 3).resources == Resources(150, 100)
        assert Cost(150, 100, 2, time=GameTime(steps=400)).resources_and_supply == ResourcesAndSupply(150, 100, 2)


class TestArithmeticOfAmounts:
    def test_each_kind_adds_and_takes_off_only_its_own_kind(self) -> None:
        """So that the supply or the time of the other is never silently dropped; a cost taken off what is left is the
        one exception, which drops only the time."""
        with pytest.raises(TypeError):
            _ = Resources(100, 0) + Cost(50, 0)  # pyright: ignore[reportOperatorIssue]
        with pytest.raises(TypeError):
            _ = Resources(100, 0) - ResourcesAndSupply(50, 0)  # pyright: ignore[reportOperatorIssue]
        with pytest.raises(TypeError):
            _ = Cost(100, 0) - ResourcesAndSupply(50, 0)  # pyright: ignore[reportOperatorIssue]
        with pytest.raises(TypeError):
            _ = ResourcesAndSupply(100, 0) + Cost(50, 0)  # pyright: ignore[reportOperatorIssue]

    def test_each_kind_gives_its_parts_in_the_order_its_constructor_takes_them(self) -> None:
        time = GameTime(steps=400)
        assert Resources(50, 25).to_tuple() == (50, 25)
        assert ResourcesAndSupply(50, 25, 1).to_tuple() == (50, 25, 1)
        assert Cost(50, 25, 1, time=time).to_tuple() == (50, 25, 1, time)


class TestReadingTheTables:
    def test_a_unit_type_is_read_under_the_curated_id_that_names_it(self) -> None:
        """A row carries no name: the id is the name, and the catalog spelling follows from it."""
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        marine = data.units[UnitTypeId.MARINE]
        assert marine.id is UnitTypeId.MARINE
        assert marine.race is Race.TERRAN
        assert marine.cost == Cost(minerals=50, vespene=0, supply=1, time=GameTime(steps=400))
        assert marine.attributes == {Attribute.LIGHT, Attribute.BIOLOGICAL}
        assert marine.creation_ability is AbilityId.BARRACKS_TRAIN_MARINE

    def test_a_row_the_curated_ids_do_not_name_is_left_out(self) -> None:
        """The game describes its whole catalog; a table holds only what a bot has a name for."""
        ursadon = data_pb2.UnitTypeData(unit_id=RawUnitTypeId.Ursadon)
        unheard_of = data_pb2.UnitTypeData(unit_id=99999)
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE, ursadon, unheard_of]))
        assert set(data.units) == {UnitTypeId.MARINE}

    @pytest.mark.parametrize("reported_first", [True, False], ids=["reported first", "ordered first"])
    def test_the_row_of_an_id_a_unit_reports_for_another_does_not_take_the_commanded_ones_place(
        self, reported_first: bool
    ) -> None:
        """A templar reports `Archon_Warp_Target`, aimed at the other, for the merge it was given; the row is the
        merge's own, which takes no target."""
        merge = data_pb2.AbilityData(ability_id=AbilityId.MORPH_ARCHON.game_id)
        reported = data_pb2.AbilityData(
            ability_id=RawAbilityId.Archon_Warp_Target, target=data_pb2.AbilityData.Target.Unit
        )
        rows = [reported, merge] if reported_first else [merge, reported]
        data = GameData(sc2api_pb2.ResponseData(abilities=rows))
        assert set(data.abilities) == {AbilityId.MORPH_ARCHON}
        assert data.abilities[AbilityId.MORPH_ARCHON].target_type is TargetType.NOTHING

    def test_what_makes_a_unit_type_is_what_the_tech_tree_found_and_not_what_the_message_names(self) -> None:
        """The game names an ability for a lurker that no longer works; the tech tree names the one that does."""
        lurker = data_pb2.UnitTypeData(unit_id=UnitTypeId.LURKER.game_id, ability_id=_DEAD_LURKER_MORPH)
        data = GameData(sc2api_pb2.ResponseData(units=[lurker]))
        assert data.units[UnitTypeId.LURKER].creation_ability is AbilityId.HYDRALISK_MORPH_LURKER

    def test_an_id_of_zero_names_nothing(self) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        marine = data.units[UnitTypeId.MARINE]
        assert marine.techs_granted == frozenset()

    def test_a_build_time_is_in_the_steps_the_game_counts(self) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        assert data.units[UnitTypeId.MARINE].build_time.steps == 400

    def test_a_fractional_build_time_is_rounded_up_to_the_whole_step_a_train_takes(self) -> None:
        """A void ray's 963.2 took 964 steps to train (in game)."""
        void_ray = data_pb2.UnitTypeData(unit_id=UnitTypeId.VOID_RAY.game_id, build_time=963.19921875)
        unit_row = GameData(sc2api_pb2.ResponseData(units=[void_ray])).units[UnitTypeId.VOID_RAY]
        assert (unit_row.build_time.steps, unit_row.cost.time.steps) == (964, 964)

    def test_a_type_the_table_gives_no_build_time_takes_that_of_what_its_creation_ability_builds(self) -> None:
        """A rich refinery's row reads no build time on the ladder, and the refinery an SCV's build puts up on a rich
        geyser takes a refinery's (tool `sweep_orders`)."""
        refinery = data_pb2.UnitTypeData(unit_id=UnitTypeId.REFINERY.game_id, build_time=480.0)
        rich = data_pb2.UnitTypeData(unit_id=UnitTypeId.REFINERY_RICH.game_id, unit_alias=UnitTypeId.REFINERY.game_id)
        data = GameData(sc2api_pb2.ResponseData(units=[refinery, rich]))
        assert data.units[UnitTypeId.REFINERY_RICH].build_time.steps == 480.0
        assert data.units[UnitTypeId.REFINERY_RICH].cost.time.steps == 480.0

    def test_a_morph_whose_source_has_no_row_costs_its_own_steps_alone(self) -> None:
        orbital = data_pb2.UnitTypeData(unit_id=UnitTypeId.ORBITAL_COMMAND.game_id, mineral_cost=550, build_time=560.0)
        data = GameData(sc2api_pb2.ResponseData(units=[orbital]))
        assert data.units[UnitTypeId.ORBITAL_COMMAND].cost.time.steps == 560.0

    def test_counting_a_types_steps_stops_at_a_stage_it_passed(self) -> None:
        """No table makes two types each other's source, but one that did would not loop."""
        game_data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        marine = replace(game_data.units[UnitTypeId.MARINE], morphed_from=UnitTypeId.MARAUDER)
        marauder = replace(marine, id=UnitTypeId.MARAUDER, _whole_cost=Cost(100, 25, 2), morphed_from=UnitTypeId.MARINE)
        unit_rows = {UnitTypeId.MARINE: marine, UnitTypeId.MARAUDER: marauder}
        assert _build_time_of_stages_that_cost(marine, unit_rows) == marine.build_time * 2

    def test_a_weapon_says_what_it_hits_and_how_long_it_waits(self) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        (weapon,) = data.units[UnitTypeId.MARINE].weapons
        assert weapon.target_domain is TargetDomain.ANY
        assert (weapon.damage, weapon.attacks, weapon.range) == (6.0, 1, 5.0)
        # The tables' 0.86 seconds at Normal speed, and the mean of the random delay the game adds to every attack.
        assert weapon.base_cooldown.steps == pytest.approx(0.86 * 16)
        assert weapon.average_cooldown.steps == pytest.approx(0.86 * 16 + 0.4996, abs=1e-4)
        assert weapon.damage_bonuses == {}
        assert not weapon.ignores_armor

    def test_a_weapons_dps_is_every_hit_of_an_attack_per_second_at_faster_speed(self) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        (weapon,) = data.units[UnitTypeId.MARINE].weapons
        assert weapon.dps == pytest.approx(6 * 22.4 / (0.86 * 16 + 0.4996), abs=1e-3)

    def test_a_type_the_tables_give_no_weapon_takes_the_weapons_measured_with_their_upgrades(self) -> None:
        """And whether each turns to fire, which a void ray's does (tool `sweep_turning`)."""
        void_ray = data_pb2.UnitTypeData(unit_id=UnitTypeId.VOID_RAY.game_id)
        row = GameData(sc2api_pb2.ResponseData(units=[void_ray])).units[UnitTypeId.VOID_RAY]
        measured = MISSING_WEAPONS[UnitTypeId.VOID_RAY]
        assert row.weapons == tuple(replace(weapon, turns_to_fire=True) for weapon in measured)
        assert row.with_upgrades({UpgradeId.PROTOSS_AIR_WEAPONS_1}).weapons[0].damage == 7.0

    def test_a_weapon_the_tables_leave_out_attacks_with_no_random_delay(self) -> None:
        """A void ray's beam hit every 8 steps (tool `sweep_combat`, `no-weapon`)."""
        assert all(
            weapon.mean_delay.steps == 0.0 and weapon.average_cooldown.steps == weapon.base_cooldown.steps
            for weapons in MISSING_WEAPONS.values()
            for weapon in weapons
        )
        assert MISSING_WEAPONS[UnitTypeId.VOID_RAY][0].average_cooldown.steps == 8.0

    def test_a_weapon_the_tables_give_stands_over_the_one_measured(self) -> None:
        weapon = data_pb2.Weapon(type=data_pb2.Weapon.TargetType.Any, damage=9.0, attacks=1, range=5.0, speed=1.0)
        sentry = data_pb2.UnitTypeData(unit_id=UnitTypeId.SENTRY.game_id, weapons=[weapon])
        row = GameData(sc2api_pb2.ResponseData(units=[sentry])).units[UnitTypeId.SENTRY]
        assert [weapon.damage for weapon in row.weapons] == [9.0]
        assert row.upgrades[UpgradeId.PROTOSS_GROUND_WEAPONS_1] == UnitTypeUpgrade()

    def test_an_oracles_beam_ignores_armor_and_hits_only_the_ground(self) -> None:
        """It took as much off a target with 3 more armor, and off a zealot's shields at shields level 3, and never
        fired at an overlord (tool `sweep_combat`, `no-weapon`)."""
        oracle = data_pb2.UnitTypeData(unit_id=UnitTypeId.ORACLE.game_id)
        (beam,) = GameData(sc2api_pb2.ResponseData(units=[oracle])).units[UnitTypeId.ORACLE].weapons
        assert (beam.target_domain, beam.ignores_armor) == (TargetDomain.GROUND, True)

    @pytest.mark.parametrize(
        ("weapon", "target", "damage"),
        [
            # A marauder's 10 and 10 against armored, on a roach's armor 1 and on a stalker's shields, at level 3 too.
            (data_pb2.Weapon(damage=10.0, attacks=1, damage_bonus=[_BONUS_AGAINST_ARMORED]), {"armor": 1.0}, 19.0),
            (
                data_pb2.Weapon(damage=10.0, attacks=1, damage_bonus=[_BONUS_AGAINST_ARMORED]),
                {"armor": 1.0, "shield": 80.0},
                20.0,
            ),
            (
                data_pb2.Weapon(damage=10.0, attacks=1, damage_bonus=[_BONUS_AGAINST_ARMORED]),
                {"armor": 1.0, "shield_armor": 3.0, "shield": 80.0},
                17.0,
            ),
            # A marine's 6 on an ultralisk's armor 7, at least 0.5.
            (data_pb2.Weapon(damage=6.0, attacks=1), {"armor": 7.0}, 0.5),
        ],
    )
    def test_a_weapons_damage_against_an_armored_target_takes_off_its_armor_shields_first(
        self, weapon: data_pb2.Weapon, target: dict[str, float], damage: float
    ) -> None:
        """As `tools/sweep_combat.py`'s `damage` measured each, against a roach, a stalker and an ultralisk."""
        marauder = data_pb2.UnitTypeData(unit_id=UnitTypeId.MARAUDER.game_id, weapons=[weapon])
        (read,) = GameData(sc2api_pb2.ResponseData(units=[marauder])).units[UnitTypeId.MARAUDER].weapons
        assert read.damage_against(attributes={Attribute.ARMORED}, **target) == damage

    def test_what_a_hit_has_past_the_shields_goes_on_to_health_less_the_armor(self) -> None:
        """A zealot's two blades of 11, on a zealot with 2 shields, shields level 3 and armor 4, took the 2 and 2 of its
        health, and then 7 (tool `sweep_combat`, `damage`)."""
        zealot = data_pb2.UnitTypeData(
            unit_id=UnitTypeId.ZEALOT.game_id, weapons=[data_pb2.Weapon(damage=11.0, attacks=2)]
        )
        (blades,) = GameData(sc2api_pb2.ResponseData(units=[zealot])).units[UnitTypeId.ZEALOT].weapons
        light = {Attribute.LIGHT, Attribute.BIOLOGICAL}
        assert blades.damage_against(attributes=light, armor=4.0, shield_armor=3.0, shield=2.0) == (2.0 + 2.0) + 7.0

    def test_a_weapons_bonus_damage_is_read_by_the_attribute_it_is_earned_by(self) -> None:
        bonus = data_pb2.DamageBonus(attribute=data_pb2.Attribute.Armored, bonus=10.0)
        marauder = data_pb2.UnitTypeData(
            unit_id=UnitTypeId.MARAUDER.game_id, weapons=[data_pb2.Weapon(damage=10.0, damage_bonus=[bonus])]
        )
        data = GameData(sc2api_pb2.ResponseData(units=[marauder]))
        (weapon,) = data.units[UnitTypeId.MARAUDER].weapons
        assert weapon.damage_bonuses == {Attribute.ARMORED: 10.0}

    def test_a_weapons_total_damage_is_every_hit_of_an_attack(self) -> None:
        zealot = data_pb2.UnitTypeData(
            unit_id=UnitTypeId.ZEALOT.game_id, weapons=[data_pb2.Weapon(damage=11.0, attacks=2)]
        )
        (blades,) = GameData(sc2api_pb2.ResponseData(units=[zealot])).units[UnitTypeId.ZEALOT].weapons
        assert blades.total_damage == 22.0

    def test_a_weapons_bonus_per_hit_is_the_sum_of_its_bonuses_for_the_targets_attributes(self) -> None:
        """No weapon the tables give has two bonuses (corpus); a made one does."""
        light_bonus = data_pb2.DamageBonus(attribute=data_pb2.Attribute.Light, bonus=4.0)
        weapon_proto = data_pb2.Weapon(damage=10.0, damage_bonus=[_BONUS_AGAINST_ARMORED, light_bonus])
        marauder = data_pb2.UnitTypeData(unit_id=UnitTypeId.MARAUDER.game_id, weapons=[weapon_proto])
        (weapon,) = GameData(sc2api_pb2.ResponseData(units=[marauder])).units[UnitTypeId.MARAUDER].weapons
        assert weapon.bonus_per_hit_against({Attribute.ARMORED, Attribute.LIGHT}) == 14.0
        assert weapon.bonus_per_hit_against({Attribute.ARMORED, Attribute.BIOLOGICAL}) == 10.0
        unearned = weapon.bonus_per_hit_against({Attribute.BIOLOGICAL})
        assert unearned == 0.0 and isinstance(unearned, float)

    @pytest.mark.parametrize(
        ("ability", "is_research", "places_at_target"),
        [
            (AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1, True, False),
            (AbilityId.SCV_BUILD_SUPPLY_DEPOT, False, True),
            (AbilityId.LAND, False, True),
            (AbilityId.WARP_GATE_WARP_IN_ZEALOT, False, True),
            (AbilityId.BARRACKS_TRAIN_MARINE, False, False),
            (AbilityId.MOVE, False, False),
        ],
    )
    def test_an_ability_says_whether_it_researches_and_whether_it_places_at_its_target(
        self, ability: AbilityId, is_research: bool, places_at_target: bool
    ) -> None:
        row = data_pb2.AbilityData(ability_id=ability.game_id, is_building=ability is AbilityId.SCV_BUILD_SUPPLY_DEPOT)
        data = GameData(sc2api_pb2.ResponseData(abilities=[row]))

        assert data.abilities[ability].is_research is is_research
        assert data.abilities[ability].places_at_target is places_at_target

    def test_an_ability_that_places_a_structure_says_how_much_room_it_takes(self) -> None:
        depot = data_pb2.AbilityData(
            ability_id=AbilityId.SCV_BUILD_SUPPLY_DEPOT.game_id,
            target=data_pb2.AbilityData.Target.Point,
            is_building=True,
            footprint_radius=1.0,
        )
        data = GameData(sc2api_pb2.ResponseData(abilities=[depot]))
        row = data.abilities[AbilityId.SCV_BUILD_SUPPLY_DEPOT]
        assert row.needs_placement
        assert row.footprint_radius == 1.0
        assert row.target_type is TargetType.POINT

    @pytest.mark.parametrize(
        ("unit_type", "footprint"),
        [
            (UnitTypeId.SUPPLY_DEPOT, Footprint.square(2)),
            (UnitTypeId.SUPPLY_DEPOT_LOWERED, Footprint.square(2)),
            (UnitTypeId.ORBITAL_COMMAND, Footprint.square(5)),
            (UnitTypeId.REFINERY, Footprint.square(3)),
            (UnitTypeId.TECH_LAB_BARRACKS, Footprint.square(2)),
            (UnitTypeId.MINERAL_FIELD, Footprint.from_rows("##")),
            (UnitTypeId.DESTRUCTIBLE_4X4_ROCK_EX1, Footprint.from_rows(".##.", "####", "####", ".##.")),
            (UnitTypeId.HEALING_SHRINE_XEL_NAGA, Footprint.empty()),
            (UnitTypeId.MARINE, None),
            (UnitTypeId.BARRACKS_FLYING, None),
            (UnitTypeId.ACCELERATION_ZONE_LARGE, None),
        ],
        ids=lambda value: value.name if isinstance(value, UnitTypeId) else None,
    )
    def test_a_unit_type_covers_the_tiles_measured_in_game(
        self, unit_type: UnitTypeId, footprint: Footprint | None
    ) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[data_pb2.UnitTypeData(unit_id=unit_type.game_id)]))
        assert data.units[unit_type].footprint == footprint

    def test_types_of_one_shape_share_one_footprint(self) -> None:
        ids = (UnitTypeId.BARRACKS, UnitTypeId.ARMORY, UnitTypeId.SUPPLY_DEPOT)
        data = GameData(
            sc2api_pb2.ResponseData(units=[data_pb2.UnitTypeData(unit_id=unit_type.game_id) for unit_type in ids])
        )
        assert data.units[UnitTypeId.BARRACKS].footprint is data.units[UnitTypeId.ARMORY].footprint
        assert data.units[UnitTypeId.BARRACKS].footprint is not data.units[UnitTypeId.SUPPLY_DEPOT].footprint

    @pytest.mark.parametrize(
        ("unit_type", "requirement"),
        [
            (UnitTypeId.SUPPLY_DEPOT, CreepRequirement.OFF_CREEP),
            (UnitTypeId.SPAWNING_POOL, CreepRequirement.ON_CREEP),
            (UnitTypeId.HATCHERY, CreepRequirement.NONE),
            (UnitTypeId.AUTO_TURRET, CreepRequirement.NONE),
            (UnitTypeId.REFINERY, None),
            (UnitTypeId.MARINE, None),
        ],
        ids=lambda value: value.name if isinstance(value, UnitTypeId) else None,
    )
    def test_a_structure_placed_at_a_point_keeps_to_creep_or_off_it_as_measured_in_game(
        self, unit_type: UnitTypeId, requirement: CreepRequirement | None
    ) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[data_pb2.UnitTypeData(unit_id=unit_type.game_id)]))
        assert data.units[unit_type].creep_requirement is requirement

    def test_an_ability_that_is_aimed_at_nothing_has_no_footprint(self) -> None:
        stim = data_pb2.AbilityData(ability_id=AbilityId.STIM.game_id, target=data_pb2.AbilityData.Target.Value("None"))
        data = GameData(sc2api_pb2.ResponseData(abilities=[stim]))
        row = data.abilities[AbilityId.STIM]
        assert row.target_type is TargetType.NOTHING
        assert row.footprint_radius is None

    def test_an_upgrade_is_read_with_the_ability_that_researches_it(self) -> None:
        stimpack = data_pb2.UpgradeData(
            upgrade_id=UpgradeId.STIMPACK.game_id,
            mineral_cost=100,
            vespene_cost=100,
            research_time=2240.0,
            ability_id=AbilityId.BARRACKS_TECH_LAB_RESEARCH_STIMPACK.game_id,
        )
        data = GameData(sc2api_pb2.ResponseData(upgrades=[stimpack]))
        row = data.upgrades[UpgradeId.STIMPACK]
        assert row.cost == Cost(minerals=100, vespene=100, time=GameTime(steps=2240))
        assert isinstance(row.cost.time.steps, int)  # A whole number of steps, read as one.
        assert row.research_ability is AbilityId.BARRACKS_TECH_LAB_RESEARCH_STIMPACK

    def test_an_effect_is_read_with_the_ground_it_covers(self) -> None:
        storm = data_pb2.EffectData(effect_id=EffectId.HIGH_TEMPLAR_STORM.game_id, radius=1.5)
        data = GameData(sc2api_pb2.ResponseData(effects=[storm]))
        assert data.effects[EffectId.HIGH_TEMPLAR_STORM].radius == 1.5

    def test_the_tables_refuse_writes(self) -> None:
        data = GameData(sc2api_pb2.ResponseData(units=[_MARINE]))
        with pytest.raises(TypeError):
            data.units[UnitTypeId.MARINE] = data.units[UnitTypeId.MARINE]  # type: ignore[index]


# Each gas building on a rich geyser, and the one on a plain geyser it is built as.
_RICH_GAS_BUILDINGS = {
    UnitTypeId.REFINERY_RICH: UnitTypeId.REFINERY,
    UnitTypeId.ASSIMILATOR_RICH: UnitTypeId.ASSIMILATOR,
    UnitTypeId.EXTRACTOR_RICH: UnitTypeId.EXTRACTOR,
}


def _type_or_class_name(value: UnitTypeId | type) -> str:
    """A unit type's name, or a `UnitType` class's, to name a test case by."""
    return value.name if isinstance(value, UnitTypeId) else value.__name__


class TestEquivalentTypes:
    @pytest.mark.parametrize(
        ("unit_type", "equivalent_types"),
        [
            (UnitTypeId.SUPPLY_DEPOT_LOWERED, UnitType.AnySupplyDepot),
            (UnitTypeId.BARRACKS_FLYING, UnitType.AnyBarracks),
            (UnitTypeId.ORBITAL_COMMAND, UnitType.AnyOrbitalCommand),
            (UnitTypeId.SIEGE_TANK, UnitType.AnySiegeTank),
            (UnitTypeId.HELLBAT, UnitType.AnyHellion),
            (UnitTypeId.ROACH_BURROWED, UnitType.AnyRoach),
            (UnitTypeId.WARP_GATE, UnitType.AnyGateway),
        ],
        ids=_type_or_class_name,
    )
    def test_a_type_converted_to_another_and_back_has_the_group_of_both(
        self, first_corpus_tables: GameData, unit_type: UnitTypeId, equivalent_types: type[UnitType.AnyType]
    ) -> None:
        assert first_corpus_tables.units[unit_type].equivalent_types is equivalent_types

    @pytest.mark.parametrize(
        ("unit_type", "own_class"),
        [
            (UnitTypeId.MARINE, UnitType.Marine),
            (UnitTypeId.LAIR, UnitType.Lair),
            (UnitTypeId.BANELING_COCOON, UnitType.BanelingCocoon),
            (UnitTypeId.OVERLORD_TRANSPORT, UnitType.OverlordTransport),
            (UnitTypeId.ADEPT_SHADE, UnitType.AdeptShade),
            (UnitTypeId.ARCHON, UnitType.Archon),
            (UnitTypeId.REFINERY_RICH, UnitType.RefineryRich),
            (UnitTypeId.CHANGELING_ZEALOT, UnitType.ChangelingZealot),
            (UnitTypeId.CREEP_TUMOR_QUEEN, UnitType.CreepTumorQueen),
            (UnitTypeId.LOCUST_FLYING, UnitType.LocustFlying),
        ],
        ids=_type_or_class_name,
    )
    def test_a_type_converted_to_no_other_and_back_has_its_own_class(
        self, first_corpus_tables: GameData, unit_type: UnitTypeId, own_class: type[UnitType.AnyType]
    ) -> None:
        """A lair, a cocoon and an overlord transport each cost something to morph into, an adept's shade stands apart
        from its adept, an archon is made of two templar, a refinery on a rich geyser is another structure than one on a
        plain geyser, and a changeling, a creep tumor and a locust are not converted back and forth."""
        assert first_corpus_tables.units[unit_type].equivalent_types is own_class

    def test_a_types_equivalent_types_are_the_same_in_tables_holding_no_row_of_the_others(self) -> None:
        """They are curated, not read from the tables, so tables made up for a test give them too."""
        data = GameData(sc2api_pb2.ResponseData(units=[data_pb2.UnitTypeData(unit_id=UnitTypeId.HELLBAT.game_id)]))
        assert data.units[UnitTypeId.HELLBAT].equivalent_types is UnitType.AnyHellion


def _answer(path: Path) -> sc2api_pb2.ResponseData:
    """The `ResponseData` of a recorded game."""
    for exchange in Recording(path):
        if exchange.response.HasField("data"):
            return exchange.response.data
    raise AssertionError(f"{path.name} holds no tables")


def _tables(path: Path) -> GameData:
    """The game data of a recorded game."""
    return GameData(_answer(path))


@pytest.mark.parametrize("path", CORPUS, ids=lambda path: path.stem)
class TestARecordedGamesTables:
    def test_every_curated_id_has_a_row(self, path: Path) -> None:
        data = _tables(path)
        assert not set(UnitTypeId) - set(data.units)
        assert not set(AbilityId) - set(data.abilities)
        assert not set(UpgradeId) - set(data.upgrades)
        assert not set(EffectId) - set(data.effects)

    def test_the_tables_give_no_weapon_to_the_types_a_weapon_was_measured_for(self, path: Path) -> None:
        """Once the tables give one of these a weapon, its entry can go."""
        rows = {row.unit_id: row for row in _answer(path).units}
        assert [unit_type.name for unit_type in MISSING_WEAPONS if rows[unit_type.game_id].weapons] == []

    def test_only_the_rows_a_bot_can_name_are_read(self, path: Path) -> None:
        """The game describes 2005 unit types and 4134 abilities; a bot has a name for a seventh of them."""
        data = _tables(path)
        assert (len(data.units), len(data.abilities)) == (len(UnitTypeId), len(AbilityId))
        assert (len(data.upgrades), len(data.effects)) == (len(UpgradeId), len(EffectId))

    def test_an_unnamed_creation_ability_stands_in_only_where_the_table_names_nothing_that_works(
        self, path: Path
    ) -> None:
        """Once the table names one of these for its type, the entry can go."""
        answer = _answer(path)
        data = GameData(answer)
        named = {row.unit_id: row.ability_id for row in answer.units}
        for ability, unit in UNNAMED_CREATION_ABILITIES.items():
            assert named[unit.game_id] != ability.game_id, f"the table names {ability.name} for {unit.name}"
            assert data.units[unit].creation_ability is (AbilityId.get(named[unit.game_id]) or ability)
        stood_in = {
            unit for ability, unit in UNNAMED_CREATION_ABILITIES.items() if data.units[unit].creation_ability is ability
        }
        dead = {unit: named[unit.game_id] for unit in stood_in if named[unit.game_id]}
        assert dead == _DEAD_MAKERS

    def test_only_the_known_rows_lose_the_ability_that_makes_them(self, path: Path) -> None:
        """Everything else a curated row names is curated too, so nothing else comes back empty."""
        answer = _answer(path)
        data = GameData(answer)
        named = {row.unit_id: row.ability_id for row in answer.units if row.ability_id}
        lost = {
            unit: named[unit.game_id]
            for unit in UnitTypeId
            if unit.game_id in named and data.units[unit].creation_ability is None
        }
        assert lost == _NO_MAKER

    def test_only_a_rich_gas_building_takes_its_build_time_from_another_type(self, path: Path) -> None:
        """Each takes as long as its plain one (tool `sweep_orders`), whether its row reads that or nothing. Every other
        type takes its row's, rounded up, but where a build time is written down."""
        answer = _answer(path)
        data = GameData(answer)
        tabled = {row.unit_id: math.ceil(row.build_time) for row in answer.units}
        borrowed = {
            unit_type for unit_type, row in data.units.items() if row.build_time.steps != tabled[unit_type.game_id]
        }
        assert borrowed - UNIT_TYPE_BUILD_TIME_OVERRIDES.keys() <= set(_RICH_GAS_BUILDINGS)
        for rich, plain in _RICH_GAS_BUILDINGS.items():
            assert data.units[rich].build_time.steps == data.units[plain].build_time.steps == 480, rich.name

    def test_a_morph_that_costs_nothing_keeps_a_units_equivalent_types_and_one_that_costs_does_not(
        self, path: Path
    ) -> None:
        """As the step costs read it, the overlord transport's 25/25 corrected: a siege keeps a tank in
        `UnitType.AnySiegeTank`, and an orbital command, morphed for 150, is in `UnitType.AnyOrbitalCommand`, apart from
        the command center."""
        units = _tables(path).units
        step_costs = _step_costs(units)
        for unit_type, row in units.items():
            if row.morphed_from is not None and row.morphed_from in units:
                kept = row.equivalent_types is units[row.morphed_from].equivalent_types
                assert kept == step_costs[unit_type].is_free, unit_type.name

    def test_a_type_grants_the_techs_the_tables_name_it_and_its_tech_aliases_after(self, path: Path) -> None:
        """The techs named after the types back along `morphed_from` are those named after the type and its
        `tech_alias`, for every curated type."""
        answer = _answer(path)
        data = GameData(answer)
        for row in answer.units:
            if (unit_type := UnitTypeId.get(row.unit_id)) is not None:
                granting = (UnitTypeId.get(game_id) for game_id in (row.unit_id, *row.tech_alias))
                aliased = frozenset(Tech(granted) for granted in granting if granted in Tech)
                assert data.units[unit_type].techs_granted == aliased, unit_type.name

    def test_a_build_time_is_written_down_only_where_the_tables_get_it_wrong(self, path: Path) -> None:
        """Once the game's own row gives the time measured, the entry can go."""
        tabled = {row.unit_id: math.ceil(row.build_time) for row in _answer(path).units}
        for unit_type, build_time in UNIT_TYPE_BUILD_TIME_OVERRIDES.items():
            assert tabled[unit_type.game_id] != build_time.steps, f"the tables now give {unit_type.name} {build_time}"

    def test_a_build_time_written_down_is_the_types_own_its_costs_and_its_whole_costs(self, path: Path) -> None:
        """A lurker takes 403 steps, and so does its cost, and its whole cost a hydralisk's and those."""
        units = _tables(path).units
        lurker = units[UnitTypeId.LURKER]
        assert (lurker.build_time.steps, lurker._unrounded_build_time.steps, lurker.cost.time.steps) == (403, 403, 403)
        hydralisk = units[UnitTypeId.HYDRALISK]
        assert lurker.total_cost.time == hydralisk.total_cost.time + GameTime(steps=403)

    def test_every_ability_that_acts_at_once_is_one_a_unit_is_offered(self, path: Path) -> None:
        """Each was seen in game to leave a moving unit's orders alone, so each must still be offered to a unit.

        The off half of a toggle is offered to nobody in the tables, since a unit is offered it only once the on half
        has taken effect (in game); it counts as offered when the on half is.
        """
        data = _tables(path)
        for ability in KEEPS_ORDERS_ABILITIES:
            row = data.abilities[ability]
            offered = ability if not ability.name.endswith("_OFF") else AbilityId[f"{ability.name[:-4]}_ON"]
            assert data.abilities[offered].performers, f"{offered.name} is offered to nobody"
            assert row.command_behavior is CommandBehavior.KEEPS_ORDERS

    def test_a_structure_covers_the_square_its_creation_ability_places_it_in(self, path: Path) -> None:
        """An add-on's ability reads 3.5, its reach past its host's far side, and the add-on itself 2x2."""
        data = _tables(path)
        for unit_type, row in data.units.items():
            if row.footprint is None or row.creation_ability is None:
                continue
            maker = data.abilities[row.creation_ability]
            if maker.footprint_radius is None:
                continue
            side = 2 if maker.footprint_radius == 3.5 else round(2 * maker.footprint_radius)
            assert row.footprint == Footprint.square(side), unit_type.name

    def test_every_row_can_be_kept_in_a_set(self, path: Path) -> None:
        abilities = _tables(path).abilities
        assert len(set(abilities.values())) == len(abilities)

    def test_a_general_ability_acts_at_once_where_every_one_it_stands_for_does(self, path: Path) -> None:
        data = _tables(path)
        for ability in (AbilityId.STIM, AbilityId.CLOAK_ON, AbilityId.CLOAK_OFF):
            assert data.abilities[ability].command_behavior is CommandBehavior.KEEPS_ORDERS, ability.name

    def test_a_general_ability_does_for_each_type_what_the_one_that_type_performs_does(self, path: Path) -> None:
        """A ghost's hold fire keeps its orders, and a lurker's takes a burrowed lurker off its attack (in game); a
        queen's creep tumor replaces her orders, and the tumor's own needs it idle."""
        data = _tables(path)
        for ability in (AbilityId.HOLD_FIRE_ON, AbilityId.HOLD_FIRE_OFF):
            row = data.abilities[ability]
            assert row.command_behavior is CommandBehavior.REPLACES, ability.name
            assert row.command_behavior_for(UnitTypeId.GHOST) is CommandBehavior.KEEPS_ORDERS, ability.name
            assert row.command_behavior_for(UnitTypeId.LURKER_BURROWED) is CommandBehavior.REPLACES, ability.name
        tumor = data.abilities[AbilityId.BUILD_CREEP_TUMOR]
        assert tumor.command_behavior_for(UnitTypeId.QUEEN) is CommandBehavior.REPLACES
        assert tumor.command_behavior_for(UnitTypeId.CREEP_TUMOR_BURROWED) is CommandBehavior.NEEDS_IDLE
        attack = data.abilities[AbilityId.ATTACK]
        assert attack.command_behavior_for(UnitTypeId.MARINE) is CommandBehavior.REPLACES
        assert attack.command_behavior_for(UnitTypeId.BUNKER) is CommandBehavior.KEEPS_ORDERS

    def test_an_ability_offered_to_nobody_has_no_say_in_its_general_ones(self, path: Path) -> None:
        """The tables offer a command center's, a medivac's and a carrier's own id to nobody, since a unit is offered
        unload only while it carries something; each takes the behavior the offered ids share."""
        data = _tables(path)
        unload = data.abilities[AbilityId.UNLOAD]
        for unit_type in (UnitTypeId.COMMAND_CENTER, UnitTypeId.PLANETARY_FORTRESS, UnitTypeId.MEDIVAC):
            assert unload.command_behavior_for(unit_type) is CommandBehavior.KEEPS_ORDERS, unit_type.name
        cancel = data.abilities[AbilityId.CANCEL_LAST]
        assert cancel.command_behavior_for(UnitTypeId.CARRIER) is CommandBehavior.KEEPS_ORDERS

    def test_an_ability_that_keeps_every_type_s_orders_keeps_each_one_s(self, path: Path) -> None:
        stim = _tables(path).abilities[AbilityId.STIM]
        assert stim.command_behavior is CommandBehavior.KEEPS_ORDERS
        for unit_type in (UnitTypeId.MARINE, UnitTypeId.MARAUDER):
            assert stim.command_behavior_for(unit_type) is CommandBehavior.KEEPS_ORDERS, unit_type.name

    def test_a_unit_that_cannot_move_still_holds_an_order_of_its_own(self, path: Path) -> None:
        """A sieged tank and a burrowed lurker hold an attack, which leaving the form takes them off (in game)."""
        data = _tables(path)
        unsiege = data.abilities[AbilityId.UNSIEGE]
        for unit_type in (UnitTypeId.SIEGE_TANK_SIEGED, UnitTypeId.LIBERATOR_SIEGED):
            assert unsiege.command_behavior_for(unit_type) is CommandBehavior.REPLACES, unit_type.name
        unburrow = data.abilities[AbilityId.UNBURROW]
        assert unburrow.command_behavior_for(UnitTypeId.LURKER_BURROWED) is CommandBehavior.REPLACES

    def test_a_fortress_trains_on_through_an_attack_and_a_stop(self, path: Path) -> None:
        """It attacks and stops with the ids every unit does, yet neither takes it off its training (in game)."""
        data = _tables(path)
        for ability in (AbilityId.ATTACK, AbilityId.STOP):
            row = data.abilities[ability]
            assert row.command_behavior_for(UnitTypeId.PLANETARY_FORTRESS) is CommandBehavior.KEEPS_ORDERS, ability.name
            assert row.command_behavior_for(UnitTypeId.MARINE) is CommandBehavior.REPLACES, ability.name

    def test_a_command_center_and_a_fortress_train_on_while_they_unload_and_load(self, path: Path) -> None:
        data = _tables(path)
        for ability in (AbilityId.UNLOAD, AbilityId.LOAD_ALL):
            for unit_type in (UnitTypeId.COMMAND_CENTER, UnitTypeId.PLANETARY_FORTRESS):
                behavior = data.abilities[ability].command_behavior_for(unit_type)
                assert behavior is CommandBehavior.KEEPS_ORDERS, (ability.name, unit_type.name)

    def test_the_unload_keeps_every_transport_s_orders_and_goes_out_to_a_medivac_as_its_unload_at(
        self, path: Path
    ) -> None:
        data = _tables(path)
        row = data.abilities[AbilityId.UNLOAD]
        assert row.sent_as[UnitTypeId.MEDIVAC] == SentAs(AbilityId.UNLOAD_AT.game_id, aimed_at_itself=True)
        assert UnitTypeId.BUNKER not in row.sent_as
        assert row.target_type is TargetType.NOTHING
        assert {UnitTypeId.BUNKER, UnitTypeId.MEDIVAC, UnitTypeId.WARP_PRISM, UnitTypeId.OVERLORD_TRANSPORT} <= (
            row.performers
        )
        for unit_type in (UnitTypeId.BUNKER, UnitTypeId.MEDIVAC):
            assert row.command_behavior_for(unit_type) is CommandBehavior.KEEPS_ORDERS, unit_type.name
        assert not data.abilities[AbilityId.UNLOAD_AT].sent_as
        unload_at = data.abilities[AbilityId.UNLOAD_AT]
        assert unload_at.command_behavior_for(UnitTypeId.MEDIVAC) is CommandBehavior.REPLACES

    def test_a_stim_is_the_marine_s_for_a_marauder_too_and_goes_out_to_a_bunker_as_its_own(self, path: Path) -> None:
        stim = _tables(path).abilities[AbilityId.STIM]
        assert stim.id.game_id == RawAbilityId.Effect_Stim_Marine
        assert {UnitTypeId.MARINE, UnitTypeId.MARAUDER} <= stim.performers
        assert stim.sent_as == {UnitTypeId.BUNKER: SentAs(RawAbilityId.Effect_Stim_Marine_Redirect)}
        for unit_type in (UnitTypeId.MARINE, UnitTypeId.MARAUDER, UnitTypeId.BUNKER):
            assert stim.command_behavior_for(unit_type) is CommandBehavior.KEEPS_ORDERS, unit_type.name

    def test_the_siege_is_a_custom_id_taking_nothing_and_the_liberator_s_its_own_at_a_point(self, path: Path) -> None:
        """Each type's own siege makes its sieged form; the liberator's is aimed at its zone, so it is an id of its own,
        and the unsiege is one for all four."""
        data = _tables(path)
        siege = data.abilities[AbilityId.SIEGE]
        assert siege.target_type is TargetType.NOTHING
        assert siege.cast_range == 0.0
        assert UnitTypeId.LIBERATOR not in siege.sent_as
        assert siege.performers == {UnitTypeId.SIEGE_TANK, UnitTypeId.OBSERVER, UnitTypeId.OVERSEER}
        assert siege.products[UnitTypeId.SIEGE_TANK] is UnitTypeId.SIEGE_TANK_SIEGED
        assert siege.command_behavior is CommandBehavior.REPLACES
        at = data.abilities[AbilityId.LIBERATOR_SIEGE_AT]
        assert at.target_type is TargetType.POINT
        assert at.cast_range == _answer_row(path, RawAbilityId.Morph_LiberatorAGMode).cast_range > 0
        assert (at.performers, dict(at.products)) == (
            {UnitTypeId.LIBERATOR},
            {UnitTypeId.LIBERATOR: UnitTypeId.LIBERATOR_SIEGED},
        )
        unsiege = data.abilities[AbilityId.UNSIEGE]
        assert unsiege.target_type is TargetType.NOTHING
        assert UnitTypeId.LIBERATOR_SIEGED in unsiege.sent_as
        assert data.units[UnitTypeId.SIEGE_TANK_SIEGED].creation_ability is AbilityId.SIEGE
        assert data.units[UnitTypeId.LIBERATOR_SIEGED].creation_ability is AbilityId.LIBERATOR_SIEGE_AT

    def test_a_smart_sets_a_producer_s_rally_and_takes_a_unit_off_its_orders(self, path: Path) -> None:
        smart = _tables(path).abilities[AbilityId.SMART]
        for unit_type in (UnitTypeId.BARRACKS, UnitTypeId.NEXUS, UnitTypeId.GATEWAY, UnitTypeId.HATCHERY):
            assert smart.command_behavior_for(unit_type) is CommandBehavior.KEEPS_ORDERS, unit_type.name
        assert smart.command_behavior_for(UnitTypeId.MARINE) is CommandBehavior.REPLACES

    def test_a_structure_holds_no_order_of_its_own_even_with_a_weapon(self, path: Path) -> None:
        """A bunker is offered an attack and a stop, yet loading it leaves alone what it is doing."""
        load = _tables(path).abilities[AbilityId.LOAD]
        assert load.command_behavior_for(UnitTypeId.BUNKER) is CommandBehavior.KEEPS_ORDERS
        assert load.command_behavior_for(UnitTypeId.MEDIVAC) is CommandBehavior.REPLACES

    def test_both_halves_of_a_toggle_keep_a_unit_s_orders(self, path: Path) -> None:
        """Each half was given in turn to a moving unit, and its move stayed first in its orders (in game)."""
        data = _tables(path)
        halves = (
            (UnitTypeId.BANELING, AbilityId.BANELING_ATTACK_STRUCTURES_ON, AbilityId.BANELING_ATTACK_STRUCTURES_OFF),
            (UnitTypeId.BANSHEE, AbilityId.CLOAK_ON, AbilityId.CLOAK_OFF),
            (UnitTypeId.GHOST, AbilityId.CLOAK_ON, AbilityId.CLOAK_OFF),
            (UnitTypeId.GHOST, AbilityId.HOLD_FIRE_ON, AbilityId.HOLD_FIRE_OFF),
            (UnitTypeId.ORACLE, AbilityId.ORACLE_PULSAR_BEAM_ON, AbilityId.ORACLE_PULSAR_BEAM_OFF),
            (UnitTypeId.OVERLORD, AbilityId.OVERLORD_CREEP_ON, AbilityId.OVERLORD_CREEP_OFF),
        )
        for unit_type, *pair in halves:
            for ability in pair:
                behavior = data.abilities[ability].command_behavior_for(unit_type)
                assert behavior is CommandBehavior.KEEPS_ORDERS, (unit_type.name, ability.name)
        # A lurker is offered hold fire only while burrowed, and a burrowed lurker is offered no move, so neither half
        # was ever given to a moving one; hold fire takes it off its attack (in game).
        for ability in (AbilityId.HOLD_FIRE_ON, AbilityId.HOLD_FIRE_OFF):
            behavior = data.abilities[ability].command_behavior_for(UnitTypeId.LURKER_BURROWED)
            assert behavior is CommandBehavior.REPLACES, ability.name

    def test_what_a_structure_makes_queues_and_what_it_becomes_needs_it_idle(self, path: Path) -> None:
        """Ordering one of these was seen in game to queue behind what a structure was making, or to be refused
        while it was making anything."""
        data = _tables(path)
        queues = (AbilityId.BARRACKS_TRAIN_MARINE, AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1)
        idle = (AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND, AbilityId.BUILD_TECH_LAB)
        replaces = (AbilityId.MOVE, AbilityId.SCV_BUILD_BARRACKS, AbilityId.LARVA_MORPH_DRONE)
        assert [data.abilities[ability].command_behavior for ability in queues] == [CommandBehavior.QUEUES] * 2
        assert [data.abilities[ability].command_behavior for ability in idle] == [CommandBehavior.NEEDS_IDLE] * 2
        assert [data.abilities[ability].command_behavior for ability in replaces] == [CommandBehavior.REPLACES] * 3

    def test_an_action_several_structures_perform_takes_the_class_of_what_each_makes(self, path: Path) -> None:
        """A lift makes a flying barracks of a barracks and a flying starport of a starport."""
        data = _tables(path)
        for ability in (AbilityId.BUILD_REACTOR, AbilityId.LIFT):
            assert data.abilities[ability].command_behavior is CommandBehavior.NEEDS_IDLE, ability.name

    def test_what_a_structure_does_besides_making_something_leaves_its_orders_alone(self, path: Path) -> None:
        """Measured for a rally and a cancel, and taken to hold for the rest
        (docs/reference/game-behavior/abilities-and-orders.md)."""
        data = _tables(path)
        for ability in (AbilityId.RALLY_UNITS, AbilityId.RALLY_WORKERS, AbilityId.CANCEL_LAST):
            assert data.abilities[ability].command_behavior is CommandBehavior.KEEPS_ORDERS, ability.name

    def test_a_row_is_keyed_by_its_own_id(self, path: Path) -> None:
        data = _tables(path)
        assert all(key == row.id for key, row in data.units.items())
        assert all(key == row.id for key, row in data.abilities.items())

    def test_a_morph_costs_its_own_step_and_a_form_what_it_switched_from(self, path: Path) -> None:
        """What the order that made one cost, not the whole the tables hold for a morph; a switch costs nothing, so a
        form costs what the unit cost before it switched."""
        units = _tables(path).units
        assert units[UnitTypeId.ORBITAL_COMMAND].cost == Cost(150, 0, time=GameTime(steps=560))
        assert units[UnitTypeId.BANELING].cost == Cost(25, 25, time=GameTime(steps=320))
        assert units[UnitTypeId.HIVE].cost.resources == Resources(200, 150)
        for switched_type, unswitched_type in (
            (UnitTypeId.SIEGE_TANK_SIEGED, UnitTypeId.SIEGE_TANK),
            (UnitTypeId.BARRACKS_FLYING, UnitTypeId.BARRACKS),
            (UnitTypeId.VIKING_LANDED, UnitTypeId.VIKING),
            (UnitTypeId.SUPPLY_DEPOT_LOWERED, UnitTypeId.SUPPLY_DEPOT),
            (UnitTypeId.ORBITAL_COMMAND_FLYING, UnitTypeId.ORBITAL_COMMAND),
            (UnitTypeId.WARP_GATE, UnitTypeId.GATEWAY),
            (UnitTypeId.BANELING_BURROWED, UnitTypeId.BANELING),
        ):
            assert units[switched_type].cost == units[unswitched_type].cost, switched_type.name
        assert units[UnitTypeId.SIEGE_TANK_SIEGED].cost == Cost(150, 125, 3, time=GameTime(steps=720))

    def test_a_zergling_costs_half_its_command_and_a_drones_structure_gives_the_drone_back(self, path: Path) -> None:
        units = _tables(path).units
        assert units[UnitTypeId.ZERGLING].cost == Cost(25, 0, 0.5, time=GameTime(steps=384))
        assert units[UnitTypeId.SPAWNING_POOL].cost.resources == Resources(200, 0)
        assert units[UnitTypeId.SPAWNING_POOL].cost.supply == -1
        assert units[UnitTypeId.HATCHERY].cost == Cost(300, 0, -1, time=GameTime(steps=1600))

    def test_what_energy_or_a_merge_makes_costs_nothing(self, path: Path) -> None:
        """A MULE and an auto-turret are paid for with energy, and two templar merge into an archon for nothing (tool
        `sweep_orders`; #23), though their rows hold 50, 100 and one of each templar's cost."""
        units = _tables(path).units
        for unit_type in (UnitTypeId.MULE, UnitTypeId.AUTO_TURRET, UnitTypeId.ARCHON):
            assert units[unit_type].cost.resources == Resources(0, 0), unit_type.name
            assert units[unit_type].cost.supply == 0, unit_type.name

    def test_a_cocoon_costs_what_it_becomes(self, path: Path) -> None:
        units = _tables(path).units
        for cocoon, becoming in COCOON_PRODUCTS.items():
            assert units[cocoon].cost == units[becoming].cost, cocoon.name
        assert units[UnitTypeId.BANELING_COCOON].cost.resources == Resources(25, 25)

    def test_the_supply_one_takes_is_the_tables_whatever_its_command_cost(self, path: Path) -> None:
        units = _tables(path).units
        assert units[UnitTypeId.ZERGLING].supply_used == 0.5
        assert units[UnitTypeId.BANELING].supply_used == 0.5
        assert units[UnitTypeId.SIEGE_TANK_SIEGED].supply_used == 3
        assert units[UnitTypeId.ARCHON].supply_used == 4
        assert units[UnitTypeId.BANELING].cost.supply == 0

    def test_a_total_cost_counts_every_step_back_to_the_first(self, path: Path) -> None:
        """A morph counts what it morphed from, and a form what it switched from, for which the switch adds nothing."""
        units = _tables(path).units
        orbital_command = units[UnitTypeId.ORBITAL_COMMAND].total_cost
        assert orbital_command.resources == Resources(550, 0)
        assert orbital_command.time == units[UnitTypeId.COMMAND_CENTER].build_time + GameTime(steps=560)
        assert units[UnitTypeId.HATCHERY].total_cost.resources == Resources(350, 0)
        assert units[UnitTypeId.LAIR].total_cost.resources == Resources(500, 100)
        baneling = units[UnitTypeId.BANELING].total_cost
        assert (baneling.resources, baneling.supply) == (Resources(50, 25), 0.5)
        assert units[UnitTypeId.BANELING_COCOON].total_cost == baneling
        assert units[UnitTypeId.SIEGE_TANK_SIEGED].total_cost == units[UnitTypeId.SIEGE_TANK].total_cost

    def test_a_total_cost_counts_two_high_templar_for_an_archon_and_nothing_for_energy(self, path: Path) -> None:
        """An archon's time counts the 192 steps its merge takes besides."""
        units = _tables(path).units
        archon = units[UnitTypeId.ARCHON].total_cost
        two_templar = units[UnitTypeId.HIGH_TEMPLAR].total_cost * 2
        assert (archon.resources, archon.supply) == (two_templar.resources, two_templar.supply)
        assert archon.time == two_templar.time + GameTime(steps=192)
        assert units[UnitTypeId.MULE].total_cost.is_free
        assert units[UnitTypeId.AUTO_TURRET].total_cost.is_free

    def test_the_supply_of_every_step_adds_up_to_the_supply_one_takes(self, path: Path) -> None:
        """A drone's structure gives the drone's supply back, and a baneling's morph takes none. A cocoon counts what
        it becomes, and a corrected type what its correction says."""
        for unit_type, row in _tables(path).units.items():
            if unit_type not in COCOON_PRODUCTS and unit_type not in UNIT_TYPE_COST_OVERRIDES:
                assert row.total_cost.supply == row.supply_used, unit_type.name

    def test_a_type_costs_what_its_creation_ability_costs_but_for_a_form_and_a_pair(self, path: Path) -> None:
        """A form costs what it switched from, while its switch costs nothing; a larva's order makes two zerglings."""
        data = _tables(path)
        for unit_type, row in data.units.items():
            if row.creation_ability is None or unit_type is UnitTypeId.ZERGLING:
                continue
            ordered = data.abilities[row.creation_ability].cost
            if row.morphed_from is not None and not (ordered.minerals or ordered.vespene or ordered.supply):
                assert row.cost == data.units[row.morphed_from].cost, unit_type.name
            else:
                assert row.cost == ordered, unit_type.name
        pair, zergling = data.abilities[AbilityId.LARVA_MORPH_ZERGLING].cost, data.units[UnitTypeId.ZERGLING].cost
        assert (pair.resources, pair.supply, pair.time) == (zergling.resources * 2, zergling.supply * 2, zergling.time)

    def test_a_type_that_turns_has_its_rate_and_whether_it_moves_while_turning(self, path: Path) -> None:
        """As `tools/sweep_turning.py` measured them, a rate in 1/4096 of a full turn; none for one whose facing never
        changes, or that cannot move."""
        unit_rows = _tables(path).units
        marine, thor = unit_rows[UnitTypeId.MARINE], unit_rows[UnitTypeId.THOR]
        assert (marine.turn_rate, marine.moves_while_turning) == (pytest.approx(711 * math.tau / 4096), True)
        assert (thor.turn_rate, thor.moves_while_turning) == (pytest.approx(512 * math.tau / 4096), False)
        for unit_type in (UnitTypeId.COLOSSUS, UnitTypeId.BARRACKS, UnitTypeId.SIEGE_TANK_SIEGED):
            assert (unit_rows[unit_type].turn_rate, unit_rows[unit_type].moves_while_turning) == (None, None)

    def test_a_weapon_says_whether_its_unit_turns_to_fire_it(self, path: Path) -> None:
        """A marine's does, a planetary fortress's and a battlecruiser's, whose the tables leave out, do not, and a
        void ray's, which hits both, does; a sieged liberator's, never seen to fire, is taken to."""
        unit_rows = _tables(path).units

        def turns_to_fire(unit_type: UnitTypeId) -> set[bool]:
            """Whether each of `unit_type`'s weapons turns to fire."""
            return {weapon.turns_to_fire for weapon in unit_rows[unit_type].weapons}

        assert turns_to_fire(UnitTypeId.MARINE) == turns_to_fire(UnitTypeId.VOID_RAY) == {True}
        assert turns_to_fire(UnitTypeId.PLANETARY_FORTRESS) == turns_to_fire(UnitTypeId.BATTLECRUISER) == {False}
        assert turns_to_fire(UnitTypeId.LIBERATOR_SIEGED) == {True}

    def test_a_types_whole_steps_are_those_of_each_of_its_stages_that_costs_something(self, path: Path) -> None:
        """What a repair takes: a morph adds its source's steps, and a switch that costs nothing adds none, so every
        form of a unit takes the same steps. A drone's are in what it becomes, as its 50 minerals are."""
        unit_rows = _tables(path).units

        def build_steps_of(unit_type: UnitTypeId) -> float:
            """The tables' build steps of `unit_type` alone."""
            return unit_rows[unit_type].build_time.steps

        assert unit_rows[UnitTypeId.MARINE]._whole_cost.time.steps == build_steps_of(UnitTypeId.MARINE)
        orbital_command, spawning_pool = unit_rows[UnitTypeId.ORBITAL_COMMAND], unit_rows[UnitTypeId.SPAWNING_POOL]
        assert (
            orbital_command._whole_cost.time.steps
            == build_steps_of(UnitTypeId.COMMAND_CENTER) + orbital_command.build_time.steps
        )
        assert spawning_pool._whole_cost.time.steps == build_steps_of(UnitTypeId.DRONE) + spawning_pool.build_time.steps
        for switched_type, unswitched_type in (
            (UnitTypeId.SIEGE_TANK_SIEGED, UnitTypeId.SIEGE_TANK),
            (UnitTypeId.BARRACKS_FLYING, UnitTypeId.BARRACKS),
            (UnitTypeId.SUPPLY_DEPOT_LOWERED, UnitTypeId.SUPPLY_DEPOT),
            (UnitTypeId.ORBITAL_COMMAND_FLYING, UnitTypeId.ORBITAL_COMMAND),
            (UnitTypeId.WARP_GATE, UnitTypeId.GATEWAY),
        ):
            assert (
                unit_rows[switched_type]._whole_cost.time.steps == unit_rows[unswitched_type]._whole_cost.time.steps
            ), switched_type.name

    def test_a_command_takes_the_steps_of_what_it_makes_and_a_switch_none(self, path: Path) -> None:
        game_data = _tables(path)
        ability_rows, unit_rows = game_data.abilities, game_data.units
        assert (
            ability_rows[AbilityId.BARRACKS_TRAIN_MARINE].cost.time.steps
            == unit_rows[UnitTypeId.MARINE].build_time.steps
        )
        orbital_morph = ability_rows[AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND]
        assert orbital_morph.cost.time.steps == unit_rows[UnitTypeId.ORBITAL_COMMAND].build_time.steps
        stimpack_research = ability_rows[AbilityId.BARRACKS_TECH_LAB_RESEARCH_STIMPACK]
        assert stimpack_research.cost.time.steps == game_data.upgrades[UpgradeId.STIMPACK].cost.time.steps
        switch_abilities = (AbilityId.SIEGE, AbilityId.UNSIEGE, AbilityId.LIFT)
        assert [ability_rows[switch_ability].cost.time.steps for switch_ability in switch_abilities] == [0] * 3

    def test_a_cost_written_down_takes_the_steps_the_tables_give_what_it_makes_or_none(self, path: Path) -> None:
        """So an entry whose product's build time changes in a patch fails here, rather than going stale."""
        game_data = _tables(path)
        for ability, written_cost in COST_OVERRIDES.items():
            ability_row = game_data.abilities.get(ability)
            products = ability_row.products.values() if ability_row is not None else ()
            build_times_of_products = {
                game_data.units[product].build_time
                for product in products
                if isinstance(product, UnitTypeId) and product in game_data.units
            }
            assert written_cost.time in {GameTime(steps=0), *build_times_of_products}, f"{ability.name}: {written_cost}"

    def test_an_ability_is_charged_what_the_game_takes_as_it_is_given(self, path: Path) -> None:
        """Not what its type's row holds, which for a morph is everything spent to reach it. A refund shows no time,
        so it is left out here."""
        data = _tables(path)
        charged = {ability: replace(data.abilities[ability].cost, time=GameTime(steps=0)) for ability in _CHARGED}
        assert charged == _CHARGED

    def test_three_quarters_of_what_a_command_is_charged_is_what_cancelling_it_gave_back(self, path: Path) -> None:
        """A refund does not depend on how far the work got, so a refund measured in game shows what the command was
        charged, and these costs must match it."""
        data = _tables(path)
        for ability, refund in _REFUNDED.items():
            cost = data.abilities[ability].cost
            given_back = Resources(math.ceil(cost.minerals * 3 / 4), math.ceil(cost.vespene * 3 / 4))
            assert given_back == refund, f"{ability.name} is charged {cost}"

    def test_a_cost_is_written_down_only_where_the_tables_get_it_wrong(self, path: Path) -> None:
        """Once the game's own rows give the right price, the entry can go."""
        data = _tables(path)
        for ability, cost in COST_OVERRIDES.items():
            assert _derived(data, ability) != cost, f"the tables now charge {ability.name} {cost}"

    def test_a_unit_types_cost_is_written_down_only_where_its_row_gets_it_wrong(self, path: Path) -> None:
        """Its row less its source's, as the tables would have it; once that is right, the entry can go."""
        units = _tables(path).units
        for unit_type, corrected in UNIT_TYPE_COST_OVERRIDES.items():
            row = units[unit_type]
            whole = row._whole_cost
            source = units.get(row.morphed_from) if row.morphed_from is not None else None
            uncorrected = whole if source is None else whole - source._whole_cost
            assert (uncorrected.resources, uncorrected.supply) != (corrected.resources, corrected.supply), (
                f"the tables now charge {unit_type.name} {corrected}"
            )

    def test_an_action_several_types_perform_costs_what_each_makes_and_each_level_its_own(self, path: Path) -> None:
        """Every tech lab is 50/25 and 400 steps, and each level of a research is priced apart."""
        data = _tables(path)
        assert data.abilities[AbilityId.BUILD_TECH_LAB].cost == Cost(50, 25, time=GameTime(steps=400))
        levels = (
            AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1,
            AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_2,
            AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_3,
        )
        assert [data.abilities[level].cost for level in levels] == [
            Cost(100, 100, time=GameTime(steps=2560)),
            Cost(150, 150, time=GameTime(steps=3040)),
            Cost(200, 200, time=GameTime(steps=3520)),
        ]

    def test_what_an_action_makes_costs_the_same_whichever_type_carries_it_out(self, path: Path) -> None:
        """One id has one price, so none is left at zero because what it makes differs by type."""
        data = _tables(path)
        step_costs = _step_costs(data.units)
        for ability, row in data.abilities.items():
            product_costs = {_cost_of_making(product, step_costs, data.upgrades) for product in row.products.values()}
            assert len(product_costs) <= 1, f"{ability.name} costs {product_costs}"

    def test_an_ability_that_makes_nothing_is_charged_nothing(self, path: Path) -> None:
        """Energy is not a budget to count here, so a cast, a move and a cancel all cost nothing."""
        data = _tables(path)
        for ability in (AbilityId.STIM, AbilityId.MOVE, AbilityId.CANCEL_LAST):
            assert data.abilities[ability].cost == Cost(0, 0)

    def test_a_morph_and_an_add_on_are_cancelled_by_the_general_cancel(self, path: Path) -> None:
        """Each structure part way through one is offered its own cancel, the one the general cancel runs (tool
        `sweep_orders`, `cancels-whole`); a training one answers the general cancel `Error`."""
        data = _tables(path)
        for ability in (
            AbilityId.COMMAND_CENTER_MORPH_ORBITAL_COMMAND,
            AbilityId.COMMAND_CENTER_MORPH_PLANETARY_FORTRESS,
            AbilityId.BUILD_TECH_LAB,
            AbilityId.BUILD_REACTOR,
            AbilityId.HATCHERY_MORPH_LAIR,
            AbilityId.LAIR_MORPH_HIVE,
            AbilityId.SPIRE_MORPH_GREATER_SPIRE,
        ):
            assert data.abilities[ability].cancelled_by is AbilityId.CANCEL, ability.name
        assert data.abilities[AbilityId.MOVE].cancelled_by is None

    def test_a_train_or_a_research_is_cancelled_by_the_general_queue_cancel_where_there_is_a_queue(
        self, path: Path
    ) -> None:
        """Every structure's own queue cancel reads as it, so it is right for any structure: a command center and a
        planetary fortress train an SCV with different cancels of their own, and a researching tech lab accepted it
        (tool `sweep_tech_tree`). A warp gate keeps no queue, so a warp-in has no cancel."""
        data = _tables(path)
        for ability in (
            AbilityId.BARRACKS_TRAIN_MARINE,
            AbilityId.COMMAND_CENTER_TRAIN_SCV,
            AbilityId.BARRACKS_TECH_LAB_RESEARCH_STIMPACK,
            AbilityId.ENGINEERING_BAY_RESEARCH_INFANTRY_WEAPONS_1,
        ):
            assert data.abilities[ability].cancelled_by is AbilityId.CANCEL_LAST, ability.name
        warp_ins = [ability for ability in AbilityId if ability.name.startswith("WARP_GATE_WARP_IN_")]
        assert warp_ins
        assert all(data.abilities[ability].cancelled_by is None for ability in warp_ins)

    def test_what_every_unit_of_a_command_carries_out_is_what_the_sweep_saw_and_costs_nothing(self, path: Path) -> None:
        """One unit of a command carries out a build, a train, a research or a morph (in game), and every spell but a
        toggle, with a few more; every unit the rest (tool `sweep_orders`, `group-abilities-terran`, `-protoss` and
        `-zerg`). Once the game charges for an entry of `MULTI_UNIT_ABILITIES`, the entry is wrong."""
        data = _tables(path)
        for row in data.abilities.values():
            if row.cost.minerals or row.cost.vespene:
                assert not row.multi_unit, f"the tables now charge {row.id.name} {row.cost}"
        for ability in (
            AbilityId.SCV_BUILD_SUPPLY_DEPOT,
            AbilityId.BARRACKS_TRAIN_MARINE,
            AbilityId.ZERGLING_MORPH_BANELING,
            AbilityId.HIGH_TEMPLAR_STORM,
            AbilityId.QUEEN_INJECT,
            AbilityId.BUILD_CREEP_TUMOR,
            AbilityId.RAVAGER_CORROSIVE_BILE,
            AbilityId.LAND,
            AbilityId.LIBERATOR_SIEGE_AT,
            AbilityId.RECALL,
            AbilityId.GHOST_TACTICAL_NUKE,
        ):
            assert not data.abilities[ability].multi_unit, ability.name
        for ability in (
            AbilityId.MOVE,
            AbilityId.STIM,
            AbilityId.BURROW,
            AbilityId.LIFT,
            AbilityId.CLOAK_ON,
            AbilityId.ORACLE_PULSAR_BEAM_ON,
            AbilityId.UNLOAD_AT,
            AbilityId.MORPH_ARCHON,
            AbilityId.SIEGE,
            AbilityId.UNSIEGE,
        ):
            assert data.abilities[ability].multi_unit, ability.name

    def test_commands_given_apart_join_for_what_every_unit_carries_out_but_an_archon_s_merge_and_a_load_all(
        self, path: Path
    ) -> None:
        """An archon's merge merges the two templar each of its commands names (in game), and one load-all naming two
        command centers took in the workers of one of them in one run (tool `sweep_orders`)."""
        data = _tables(path)
        kept_to_their_orders = {AbilityId.MORPH_ARCHON, AbilityId.LOAD_ALL}
        for row in data.abilities.values():
            assert row.joins_other_commands == (row.multi_unit and row.id not in kept_to_their_orders), row.id.name
        assert data.abilities[AbilityId.MOVE].joins_other_commands
        assert not any(data.abilities[ability].joins_other_commands for ability in kept_to_their_orders)

    def test_every_research_time_is_a_whole_number_of_steps(self, path: Path) -> None:
        assert all(upgrade.research_time == round(upgrade.research_time) for upgrade in _answer(path).upgrades)

    def test_every_curated_upgrade_names_the_ability_that_researches_it(self, path: Path) -> None:
        data = _tables(path)
        for upgrade in UpgradeId:
            row = data.upgrades[upgrade]
            assert row.cost.time.steps > 0
            assert row.research_ability is not None, f"{upgrade} cannot be researched"

    def test_a_misnamed_research_ability_stands_in_only_where_the_table_names_a_dead_one(self, path: Path) -> None:
        """Once the table names a working id for these, the entry can go."""
        answer = _answer(path)
        data = GameData(answer)
        named = {row.upgrade_id: row.ability_id for row in answer.upgrades}
        for upgrade, ability in MISNAMED_RESEARCH_ABILITIES.items():
            assert AbilityId.get(named[upgrade.game_id]) is None, (
                f"the table names a curated ability for {upgrade.name}"
            )
            assert data.upgrades[upgrade].research_ability is ability
            assert set(data.abilities[ability].products.values()) == {upgrade}
            # Without the product it would read as an ability that makes nothing, which keeps a unit's orders.
            assert data.abilities[ability].command_behavior is CommandBehavior.QUEUES
        assert _RESEARCHED_BY_A_DEAD_ID


def _answer_row(path: Path, ability: int) -> data_pb2.AbilityData:
    """The game's own row of `ability` in a recorded game's tables."""
    return next(row for row in _answer(path).abilities if row.ability_id == ability)


def _derived(data: GameData, ability: AbilityId) -> Cost:
    """What the game's own rows say the ability costs, before the overrides correct them."""
    products = data.abilities[ability].products.values()
    step_costs = _step_costs(data.units)
    derived = {_cost_of_making(product, step_costs, data.upgrades) for product in products}
    return derived.pop() or Cost(0, 0) if len(derived) == 1 else Cost(0, 0)
