"""Catalogue (from the made-up game-data pack), new players, import, stats and economy."""
import pytest

import synthetic as syn
from powder.server.constants import CREDITS_ITEM
from powder.server.services import Services
from powder.server.services.economy import EconomyError
from powder.server.services.importer import ImportError_, import_recordings
from powder.server.services.stats import LEVEL_KEY


def test_catalog_filters(assets):
    ids = lambda offers: {o["offerId"] for o in offers}
    assert ids(assets.catalog.query(tags="SKI")) == {syn.SKI_A, syn.SKI_B}
    assert ids(assets.catalog.query(tags="SKI,BASIC")) == {syn.SKI_A}             # AND
    assert ids(assets.catalog.query(type="progression")) == {syn.REWARD}
    assert ids(assets.catalog.query(item_ids=syn.SKI_B_ITEM)) == {syn.SKI_B}        # grants any of
    assert len(assets.catalog.query(tags="SKI", offset=1, limit=1)) == 1


def test_import_makes_the_recorded_player_the_default(services, player):
    assert services.default_player_id() == syn.PLAYER


def test_import_from_recordings(services, player):
    assert services.repos.players.get(player).name == syn.PLAYER_NAME
    assert services.stats.get(player, LEVEL_KEY) == syn.LEVEL
    assert services.economy.credits(player) == syn.SEEDED_CREDITS                  # snapshot + update
    assert services.repos.inventory.quantity(player, syn.BADGE_ITEM) == 1


def test_stat_group_reply_is_byte_identical_to_recording(services, player, recordings_dir):
    from powder.server.fixtures.rmc import RmcFixtures
    recorded = RmcFixtures.load(recordings_dir / "fixtures-rmc.json").latest("PlayerStats2Protocol::GetStatisticGroup_V1")
    assert services.stats.group_reply(player, "player_profile") == recorded


def test_purchase_deducts_credits_adds_item_and_persists(make_services, config, recordings_dir):
<<<<<<< HEAD
    s = make_services(free_purchases=False)
=======
    s = make_services()
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
    import_recordings(s, recordings_dir)
    reply, _ = s.economy.apply_offer(syn.PLAYER, syn.SKI_A, 6)
    credits = next(i for i in reply["items"] if i["itemId"] == CREDITS_ITEM)
    after = syn.SEEDED_CREDITS - syn.SKI_A_PRICE
    assert (credits["quantityBefore"], credits["quantity"]) == (syn.SEEDED_CREDITS, after)
    assert {d["receivedQuantity"] for d in reply["additionalDetails"]} == {1, -syn.SKI_A_PRICE}
    inv = {i["itemId"]: i["quantity"] for i in s.economy.inventory_reply(syn.PLAYER)["items"]}
    assert inv[CREDITS_ITEM] == after and inv[syn.SKI_A_ITEM] == 1
    s.db.close()

    reopened = Services.open(config, s.assets)                  # same database file
    assert reopened.economy.credits(syn.PLAYER) == after
    assert reopened.repos.ledger.recent(syn.PLAYER, 1)[0]["reason"] == "purchase"
    reopened.db.close()


def test_reward_adds_credits(services, player):
    services.economy.apply_offer(player, syn.REWARD)
    assert services.economy.credits(player) == syn.SEEDED_CREDITS + 600


<<<<<<< HEAD
def test_not_enough_credits_is_refused_and_changes_nothing(make_services, recordings_dir):
    s = make_services(free_purchases=False)
    import_recordings(s, recordings_dir)
    s.economy.grant(syn.PLAYER, CREDITS_ITEM, -syn.SEEDED_CREDITS + 100)
    with pytest.raises(EconomyError) as e:
        s.economy.apply_offer(syn.PLAYER, syn.SKI_A)
    assert e.value.status == 400
    assert s.economy.credits(syn.PLAYER) == 100
    assert s.repos.inventory.quantity(syn.PLAYER, syn.SKI_A_ITEM) == 0
=======
def test_not_enough_credits_is_refused_and_changes_nothing(services, player):
    services.economy.grant(player, CREDITS_ITEM, -syn.SEEDED_CREDITS + 100)
    with pytest.raises(EconomyError) as e:
        services.economy.apply_offer(player, syn.SKI_A)
    assert e.value.status == 400
    assert services.economy.credits(player) == 100
    assert services.repos.inventory.quantity(player, syn.SKI_A_ITEM) == 0
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8


def test_unknown_offer_is_404(services, player):
    with pytest.raises(EconomyError) as e:
        services.economy.apply_offer(player, "ffffffff-ffff-4fff-8fff-ffffffffffff")
    assert e.value.status == 404


<<<<<<< HEAD
def test_store_items_are_free_by_default_and_rewards_stay_positive(services, player):
    formatted_shop = services.economy.format_offer(player, syn.OFFERS[syn.SKI_A])
    shop_credits = next(i for i in formatted_shop["items"] if i["itemId"] == CREDITS_ITEM)
    assert shop_credits["quantity"] == 0
    formatted_reward = services.economy.format_offer(player, syn.OFFERS[syn.REWARD])
    reward_credits = next(i for i in formatted_reward["items"] if i["itemId"] == CREDITS_ITEM)
    assert reward_credits["quantity"] == 600
    services.economy.apply_offer(player, syn.SKI_A)
    assert services.economy.credits(player) == syn.SEEDED_CREDITS
    assert services.repos.inventory.quantity(player, syn.SKI_A_ITEM) == 1


def test_primarystore_dlc_items_granted_automatically(config, tmp_path):
    import json
    from powder.server.constants import SPACE_ID
    from powder.server.fixtures.http import HttpFixture, HttpFixtures
    from powder.server.services import Assets
    dlc_item = "11111111-2222-4333-8444-555555555555"
    payload = {"mappings": [{"productId": "5064", "items": [{"itemId": dlc_item}, {"itemId": CREDITS_ITEM}]}]}
    http = HttpFixtures([HttpFixture("GET", syn.UBI, f"/v1/spaces/{SPACE_ID}/configs/primarystore",
                                     200, "application/json", json.dumps(payload).encode())])
    s = Services.open(config, Assets(http=http))
    try:
        pid = s.accounts.player(syn.PLAYER).profile_id
        inv = {i["itemId"]: i["quantity"] for i in s.economy.inventory_reply(pid)["items"]}
        assert inv.get(dlc_item) == 1
        assert CREDITS_ITEM not in inv
    finally:
        s.db.close()


=======
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
def test_toggles_free_purchases_and_reward_multiplier(make_services, recordings_dir):
    s = make_services(free_purchases=True, reward_credit_multiplier=2.0)
    import_recordings(s, recordings_dir)
    s.economy.apply_offer(syn.PLAYER, syn.SKI_A)
    assert s.economy.credits(syn.PLAYER) == syn.SEEDED_CREDITS
    s.economy.apply_offer(syn.PLAYER, syn.REWARD)
    assert s.economy.credits(syn.PLAYER) == syn.SEEDED_CREDITS + 1200


def test_new_player_starts_empty_with_starting_credits(make_services):
    s = make_services(starting_credits=5000)
    p = s.accounts.player("11111111-2222-4333-8444-555555555555")
    assert s.economy.credits(p.profile_id) == 5000
    assert s.stats.group(p.profile_id, "player_profile") == []


def test_new_player_by_default_and_never_from_recordings(services):
    """Without an import, logging in creates a new player, even with recordings lying around."""
    pid = services.default_player_id()
    assert pid != syn.PLAYER
    p = services.accounts.player(pid)
    assert p.name.startswith("Player-") and services.economy.credits(pid) == 0
    assert services.stats.group(pid, "player_profile") == []


def test_without_a_pack_a_local_default_player_is_created_once(tmp_path):
    from powder.server.config import Config, ServerConfig
    cfg = Config(server=ServerConfig(data_dir=tmp_path / "d", gamedata_dir=tmp_path / "none"))
    s = Services.open(cfg)
    first = s.default_player_id()
    assert s.assets.empty and s.default_player_id() == first
    s.db.close()
    assert Services.open(cfg).default_player_id() == first       # kept across restarts


def test_reimport_with_replace_restores_recorded_state(services, player, recordings_dir):
    services.economy.apply_offer(player, syn.SKI_A)
    with pytest.raises(ImportError_):
        import_recordings(services, recordings_dir)                 # exists: refused without --replace
    import_recordings(services, recordings_dir, replace=True)
    assert services.economy.credits(player) == syn.SEEDED_CREDITS


def test_reset_starts_over_as_a_new_player(services, player):
    services.reset(player)
    assert services.accounts.player(player).name.startswith("Player-")
    assert services.economy.credits(player) == 0


def test_database_from_before_the_rename_is_moved(make_services, config, recordings_dir):
    s = make_services()
    import_recordings(s, recordings_dir)
    s.db.close()
    data = config.server.data_dir
    for suffix in ("", "-wal", "-shm"):                  # as a pre-rename install left it
        src = data / f"powder.db{suffix}"
        if src.exists():
            src.rename(data / f"steep.db{suffix}")
    s2 = Services.open(config, s.assets)
    assert (data / "powder.db").exists() and not (data / "steep.db").exists()
    assert s2.repos.players.get(syn.PLAYER) is not None
    s2.db.close()
