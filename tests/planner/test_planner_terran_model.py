"""The build planner's model of Terran: what a plan may make, from what."""

import pytest

from planner_support import TERRAN_MODEL
from sc2nachos.extensions.planner import ProductionKind
from sc2nachos.ids import UnitTypeId, UpgradeId
from sc2nachos.match import Race


class TestTerranModel:
    def test_a_reward_on_marines_marauders_and_medivacs_needs_fourteen_items(self) -> None:
        items = TERRAN_MODEL.items_for(
            unit_types=[UnitTypeId.MARINE, UnitTypeId.MARAUDER, UnitTypeId.MEDIVAC], upgrades=[]
        )
        assert {item.unit_type for item in items} == {
            UnitTypeId.SCV,
            UnitTypeId.SUPPLY_DEPOT,
            UnitTypeId.COMMAND_CENTER,
            UnitTypeId.ORBITAL_COMMAND,
            UnitTypeId.REFINERY,
            UnitTypeId.BARRACKS,
            UnitTypeId.TECH_LAB_BARRACKS,
            UnitTypeId.REACTOR_BARRACKS,
            UnitTypeId.FACTORY,
            UnitTypeId.STARPORT,
            UnitTypeId.REACTOR_STARPORT,
            UnitTypeId.MARINE,
            UnitTypeId.MARAUDER,
            UnitTypeId.MEDIVAC,
        }

    def test_an_upgrade_brings_its_researcher_and_the_upgrades_and_techs_it_needs(self) -> None:
        items = TERRAN_MODEL.items_for(unit_types=[], upgrades=[UpgradeId.TERRAN_INFANTRY_WEAPONS_2])
        assert {item.upgrade for item in items if item.upgrade is not None} == {
            UpgradeId.TERRAN_INFANTRY_WEAPONS_1,
            UpgradeId.TERRAN_INFANTRY_WEAPONS_2,
        }
        assert {UnitTypeId.ENGINEERING_BAY, UnitTypeId.ARMORY} <= {item.unit_type for item in items}

    def test_a_unit_counts_as_the_type_an_order_makes_of_its_equivalent_types(self) -> None:
        """Not one morphed from another of them, and of two an order makes, the one needing fewer techs: a hellion,
        which needs no armory. A rich refinery counts as the refinery its order makes."""
        expected = {
            UnitTypeId.BARRACKS_FLYING: UnitTypeId.BARRACKS,
            UnitTypeId.SUPPLY_DEPOT_LOWERED: UnitTypeId.SUPPLY_DEPOT,
            UnitTypeId.SIEGE_TANK_SIEGED: UnitTypeId.SIEGE_TANK,
            UnitTypeId.ORBITAL_COMMAND: UnitTypeId.ORBITAL_COMMAND,
            UnitTypeId.ORBITAL_COMMAND_FLYING: UnitTypeId.ORBITAL_COMMAND,
            UnitTypeId.HELLBAT: UnitTypeId.HELLION,
            UnitTypeId.HELLION: UnitTypeId.HELLION,
            UnitTypeId.REFINERY_RICH: UnitTypeId.REFINERY,
        }
        assert {unit_type: TERRAN_MODEL.unit_type_counted_as(unit_type) for unit_type in expected} == expected

    def test_every_terran_type_counts_as_one_of_its_equivalent_types_but_a_rich_refinery(self) -> None:
        game_data = TERRAN_MODEL.game_data
        for unit_type, row in game_data.units.items():
            if row.race is Race.TERRAN and unit_type is not UnitTypeId.REFINERY_RICH:
                assert TERRAN_MODEL.unit_type_counted_as(unit_type) in row.equivalent_types.type_ids, unit_type.name

    def test_a_hellbat_is_no_item_and_a_reward_on_it_brings_hellions_and_no_armory(self) -> None:
        items = TERRAN_MODEL.items_for(unit_types=[UnitTypeId.HELLBAT], upgrades=[])
        unit_types = {item.unit_type for item in items}
        assert UnitTypeId.HELLBAT not in TERRAN_MODEL.unit_items
        assert UnitTypeId.HELLION in unit_types
        assert UnitTypeId.ARMORY not in unit_types

    def test_a_barracks_builds_its_tech_lab_and_its_reactor_and_an_scv_no_add_on(self) -> None:
        assert TERRAN_MODEL.add_ons_of(UnitTypeId.BARRACKS) == {
            UnitTypeId.TECH_LAB_BARRACKS,
            UnitTypeId.REACTOR_BARRACKS,
        }
        assert TERRAN_MODEL.add_ons_of(UnitTypeId.SCV) == frozenset()

    def test_a_command_center_morphs_into_an_orbital_command_or_a_planetary_fortress(self) -> None:
        assert TERRAN_MODEL.types_morphed_from(UnitTypeId.COMMAND_CENTER) == {
            UnitTypeId.ORBITAL_COMMAND,
            UnitTypeId.PLANETARY_FORTRESS,
        }
        assert TERRAN_MODEL.types_morphed_from(UnitTypeId.MARINE) == frozenset()

    def test_start_limits_of_two_types_that_count_as_one_come_to_the_lower(self) -> None:
        limits = TERRAN_MODEL.start_limits_by_counted_type(
            {UnitTypeId.HELLION: 4, UnitTypeId.HELLBAT: 2, UnitTypeId.MARINE: 0, UpgradeId.STIMPACK: 1}
        )
        assert limits == {UnitTypeId.HELLION: 2.0, UnitTypeId.MARINE: 0.0, UpgradeId.STIMPACK: 1.0}

    def test_an_orbital_command_is_a_morph_of_a_command_center_that_adds_no_supply(self) -> None:
        orbital = TERRAN_MODEL.unit_items[UnitTypeId.ORBITAL_COMMAND]
        assert orbital.morphed_from is UnitTypeId.COMMAND_CENTER
        assert orbital.producers == {UnitTypeId.COMMAND_CENTER}
        assert orbital.supply_provided == 0.0
        assert (orbital.cost.minerals, orbital.build_seconds) == (150.0, 25.0)

    def test_an_item_is_of_the_kind_its_product_is_made_by(self) -> None:
        items = TERRAN_MODEL.items_for(
            unit_types=[UnitTypeId.MARINE, UnitTypeId.ORBITAL_COMMAND], upgrades=[UpgradeId.STIMPACK]
        )
        kinds = {item.product: item.kind for item in items}
        assert kinds == {
            UnitTypeId.SCV: ProductionKind.TRAIN,
            UnitTypeId.MARINE: ProductionKind.TRAIN,
            UnitTypeId.COMMAND_CENTER: ProductionKind.BUILD,
            UnitTypeId.SUPPLY_DEPOT: ProductionKind.BUILD,
            UnitTypeId.REFINERY: ProductionKind.BUILD,
            UnitTypeId.BARRACKS: ProductionKind.BUILD,
            UnitTypeId.TECH_LAB_BARRACKS: ProductionKind.ADD_ON,
            UnitTypeId.REACTOR_BARRACKS: ProductionKind.ADD_ON,
            UnitTypeId.ORBITAL_COMMAND: ProductionKind.MORPH,
            UpgradeId.STIMPACK: ProductionKind.RESEARCH,
        }

    @pytest.mark.parametrize("unit_type", [UnitTypeId.ZERGLING, UnitTypeId.MULE, UnitTypeId.AUTO_TURRET])
    def test_a_type_terran_does_not_make_raises(self, unit_type: UnitTypeId) -> None:
        with pytest.raises(ValueError, match=unit_type.name):
            TERRAN_MODEL.items_for(unit_types=[unit_type], upgrades=[])

    def test_the_townhalls_make_the_same_things_and_every_other_producer_makes_its_own(self) -> None:
        townhalls = frozenset({UnitTypeId.COMMAND_CENTER, UnitTypeId.ORBITAL_COMMAND, UnitTypeId.PLANETARY_FORTRESS})
        producer_type_sets = TERRAN_MODEL.producer_type_sets

        assert townhalls in producer_type_sets
        assert frozenset({UnitTypeId.COMMAND_CENTER}) not in producer_type_sets
        assert frozenset({UnitTypeId.BARRACKS}) in producer_type_sets
        assert frozenset({UnitTypeId.TECH_LAB_BARRACKS}) in producer_type_sets
        assert all(len(producer_types) == 1 for producer_types in producer_type_sets if producer_types != townhalls)
        assert not any(UnitTypeId.SCV in producer_types for producer_types in producer_type_sets)

    def test_the_item_making_a_unit_type_or_researching_an_upgrade_is_found_by_either(self) -> None:
        assert TERRAN_MODEL.item_making(UnitTypeId.MARINE) is TERRAN_MODEL.unit_items[UnitTypeId.MARINE]
        assert TERRAN_MODEL.item_making(UpgradeId.STIMPACK) is TERRAN_MODEL.upgrade_items[UpgradeId.STIMPACK]

    @pytest.mark.parametrize("product", [UnitTypeId.ZERGLING, UpgradeId.BLINK])
    def test_the_item_making_what_terran_does_not_make_raises(self, product: UnitTypeId | UpgradeId) -> None:
        with pytest.raises(ValueError, match=product.name):
            TERRAN_MODEL.item_making(product)
