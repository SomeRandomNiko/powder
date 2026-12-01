"""Tests for `powder-server gamedata fetch` (offline mocked UbiServices responses)."""
import json

import pytest

import synthetic as syn
from powder.server.constants import CREDITS_ITEM, SPACE_ID
from powder.server.gamedata import fetch, pack
from powder.server.services import Assets, Services


def test_login_supports_2fa():
    calls = []

    def fake_req(method, path, headers, body=None):
        calls.append((method, path, headers))
        if len(calls) == 1:
            return 200, "application/json", json.dumps({"ticket": None, "twoFactorAuthenticationTicket": "tfa-123"}).encode()
        assert headers["Authorization"] == "ubi_2fa_v1 t=tfa-123"
        assert headers["Ubi-2faCode"] == "654321"
        return 200, "application/json", json.dumps({
            "ticket": "real-ticket-xyz", "sessionId": "sess-999999",
            "profileId": syn.PLAYER, "userId": syn.PLAYER, "nameOnPlatform": syn.PLAYER_NAME,
        }).encode()

    session = fetch.login("user@example.com", "secret", code_prompt=lambda: "654321", request_fn=fake_req)
    assert session.ticket == "real-ticket-xyz" and session.session_id == "sess-999999"
    assert {"user@example.com", syn.PLAYER, syn.PLAYER_NAME, "real-ticket-xyz"} <= session.markers


def test_check_not_redirected_blocks_loopback(monkeypatch):
    monkeypatch.setattr(fetch.socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(fetch.FetchError, match="hosts-file redirect"):
        fetch.check_not_redirected()


def test_fetch_writes_verified_pack_that_powers_free_store_and_dlc_items(tmp_path, config):
    dlc_item = "11111111-2222-4333-8444-555555555555"
    primarystore = {"mappings": [{"productId": "5064", "items": [{"itemId": dlc_item}]}]}
    session = fetch.Session(ticket="tok-abcdef", session_id="sid-123456", app_id="a",
                            markers=frozenset({"secret-user@example.com", syn.PLAYER}))

    def fake_req(method, path, headers, body=None):
        assert headers["Ubi-LocaleCode"] == "en-US"
        if "configs/primarystore" in path:
            return 200, "application/json", json.dumps(primarystore).encode()
        if "offers?" in path:
            if "type=shop" in path and "offset=0" in path:
                return 200, "application/json", json.dumps({"offers": [syn.OFFERS[syn.SKI_A]]}).encode()
            if "type=progression" in path and "offset=0" in path:
                return 200, "application/json", json.dumps({"offers": [syn.OFFERS[syn.REWARD]]}).encode()
            return 200, "application/json", json.dumps({"offers": []}).encode()
        raise fetch.FetchError("HTTP 404")

    http_entries = fetch.fetch_primarystore(session, request_fn=fake_req)
    offers = fetch.fetch_offers(session, request_fn=fake_req)
    out = tmp_path / "gamedata"
    manifest = fetch.write_pack(out, http_entries=http_entries, offers=offers, markers=session.markers)

    assert manifest["contents"]["offers.json"] == 2
    assert pack.check(out)["format"] == pack.PACK_FORMAT

    # Load into Services: store offers are free, primarystore DLC item is auto-granted, built-in DLCs still apply
    assets = Assets.load(out)
    assert not assets.empty and len(assets.catalog) == 2 and assets.products.products == []
    s = Services.open(config, assets)
    try:
        pid = s.accounts.player(syn.PLAYER).profile_id
        inv = {i["itemId"]: i["quantity"] for i in s.economy.inventory_reply(pid)["items"]}
        assert inv.get(dlc_item) == 1
        fmt = s.economy.format_offer(pid, s.assets.catalog.get(syn.SKI_A))
        assert next(i["quantity"] for i in fmt["items"] if i["itemId"] == CREDITS_ITEM) == 0
    finally:
        s.db.close()


def test_write_pack_rejects_personal_data(tmp_path):
    leaked = {**syn.OFFERS[syn.SKI_A], "nameId": syn.PLAYER}
    with pytest.raises(fetch.FetchError, match="privacy check failed"):
        fetch.write_pack(tmp_path / "gamedata", http_entries=[], offers=[leaked], markers=frozenset({syn.PLAYER}))
