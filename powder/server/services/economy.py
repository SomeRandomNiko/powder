"""Inventory and store (UbiServices). Credits are inventory item CREDITS_ITEM.

Buying in the shop AND receiving challenge rewards are the same call:
    POST /v1/profiles/{id}/inventory  {"spaceId", "offerId", "offerRevision"}
The offer (from the recorded catalogue) lists items with SIGNED quantities, e.g. a shop offer
+1 skis / -12000 credits, a gold-medal reward +600 credits / +1 item. Applying an offer adds each
delta to the stored inventory; the reply reports quantityBefore and the new total `quantity`
(shape copied from real replies, see captures/2026-10-04_19-17-35_full/inventory-flows.jsonl).
"""
from __future__ import annotations

<<<<<<< HEAD
import json
import logging
import re
=======
import logging
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
import uuid
from dataclasses import dataclass

from ..config import Config
<<<<<<< HEAD
from ..constants import APP_ID, CONNECT_APP_ID, CONNECT_SPACE_ID, CREDITS_ITEM, SPACE_ID
from ..core.events import EventBus
from ..db.repos import Repos
from ..fixtures.catalog import OfferCatalog
from ..fixtures.http import HttpFixtures
=======
from ..constants import CREDITS_ITEM, SPACE_ID
from ..core.events import EventBus
from ..db.repos import Repos
from ..fixtures.catalog import OfferCatalog
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
from ..util import iso_now

log = logging.getLogger("powder.economy")

<<<<<<< HEAD
GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
PRIMARYSTORE_CONFIG = r"/v1/spaces/[^/]+/configs/primarystore$"
_NOT_ITEMS = ("space", "application", "appid", "profile", "product", "offer", "transaction", "user")
_KNOWN_IDS = frozenset({APP_ID, SPACE_ID, CONNECT_APP_ID, CONNECT_SPACE_ID, CREDITS_ITEM})


def _collect_item_ids(node, out: set[str], item_context: bool = False) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            k = key.lower()
            if any(word in k for word in _NOT_ITEMS) and "item" not in k:
                continue
            _collect_item_ids(value, out, item_context or "item" in k)
    elif isinstance(node, list):
        for value in node:
            _collect_item_ids(value, out, item_context)
    elif isinstance(node, str) and item_context and GUID.fullmatch(node):
        item = node.lower()
        if item not in _KNOWN_IDS:
            out.add(item)


def dlc_item_ids(http_fixtures: HttpFixtures | None) -> frozenset[str]:
    """Every DLC item id referenced in the pack's configs/primarystore mappings (empty without a pack)."""
    if http_fixtures is None:
        return frozenset()
    items: set[str] = set()
    for fixture in http_fixtures.find("GET", PRIMARYSTORE_CONFIG):
        try:
            _collect_item_ids(json.loads(fixture.body), items)
        except ValueError:
            continue
    return frozenset(items)

=======
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8

class EconomyError(Exception):
    def __init__(self, status: int, error_code: int, message: str):
        super().__init__(message)
        self.status, self.error_code, self.message = status, error_code, message

    def body(self) -> dict:
        """UbiServices-style error body."""
        return {"errorCode": self.error_code, "message": self.message, "httpCode": self.status}


@dataclass(frozen=True)
class Change:
    item_id: str
    delta: int
    before: int
    after: int


class EconomyService:
<<<<<<< HEAD
    def __init__(self, config: Config, repos: Repos, catalog: OfferCatalog, events: EventBus,
                 http_fixtures: HttpFixtures | None = None):
        self.config, self.repos, self.catalog, self.events = config, repos, catalog, events
        self.dlc_items: frozenset[str] = dlc_item_ids(http_fixtures)

    # ---- reads ---------------------------------------------------------------------------------
    def ensure_dlc_items(self, profile_id: str) -> list[Change]:
        """Grant every DLC item mapped by configs/primarystore without DLC ownership checks."""
        if not self.dlc_items or not profile_id or not self.config.toggles(profile_id).unlock_dlcs:
            return []
        if self.repos.players.get(profile_id) is None:
            return []
        changes: list[Change] = []
        now = iso_now()
        with self.repos.db.transaction():
            for item_id in sorted(self.dlc_items):
                before = self.repos.inventory.quantity(profile_id, item_id)
                if before < 1:
                    delta = 1 - before
                    self.repos.inventory.set(profile_id, item_id, 1, last_modified=now)
                    self.repos.ledger.add(profile_id, item_id, delta, 1, "dlc")
                    changes.append(Change(item_id, delta, before, 1))
        if changes:
            log.info("%s: granted %d DLC item(s)", profile_id[:8], len(changes))
        return changes

    def format_offer(self, profile_id: str | None, offer: dict) -> dict:
        """Return `offer` with store credit prices zeroed when free_purchases is on (rewards untouched)."""
        if not self.config.toggles(profile_id).free_purchases:
            return offer
        items = offer.get("items")
        if not items:
            return offer
        if not any(str(i.get("itemId", "")).lower() == CREDITS_ITEM and int(i.get("quantity", 0)) < 0 for i in items):
            return offer
        free_items = [
            {**i, "quantity": 0}
            if str(i.get("itemId", "")).lower() == CREDITS_ITEM and int(i.get("quantity", 0)) < 0 else i
            for i in items
        ]
        return {**offer, "items": free_items}

    def inventory_reply(self, profile_id: str) -> dict:
        """GET /v1/profiles/{id}/inventory body (items sorted by itemId, descending, like the real one)."""
        self.ensure_dlc_items(profile_id)
=======
    def __init__(self, config: Config, repos: Repos, catalog: OfferCatalog, events: EventBus):
        self.config, self.repos, self.catalog, self.events = config, repos, catalog, events

    # ---- reads ---------------------------------------------------------------------------------
    def inventory_reply(self, profile_id: str) -> dict:
        """GET /v1/profiles/{id}/inventory body (items sorted by itemId, descending, like the real one)."""
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
        return {"items": [{"itemId": row.item_id, "quantity": row.quantity,
                           "expirationDate": row.expiration_date, "lastModified": row.last_modified,
                           "expirationDetails": None}
                          for row in self.repos.inventory.all(profile_id)]}

    def credits(self, profile_id: str) -> int:
        return self.repos.inventory.quantity(profile_id, CREDITS_ITEM)

    # ---- writes --------------------------------------------------------------------------------
    def apply_offer(self, profile_id: str, offer_id: str, revision: int | None = None) -> tuple[dict, list[Change]]:
        """Purchase / reward. -> (reply body, changes). Raises EconomyError."""
        offer = self.catalog.get(offer_id)
        if offer is None:
            raise EconomyError(404, 1001, f"offer {offer_id} not found")
        if revision is not None and revision != offer.get("revision"):
            log.warning("offer %s: client revision %s, catalogue revision %s (accepted)",
                        offer_id, revision, offer.get("revision"))

        toggles = self.config.toggles(profile_id)
        deltas: list[tuple[str, int, int]] = []          # (item, requested delta, applied delta)
        for item in offer.get("items", ()):
<<<<<<< HEAD
            item_id = item["itemId"].lower()
            requested = int(item["quantity"])
            applied = requested
            if item_id == CREDITS_ITEM:
=======
            requested = int(item["quantity"])
            applied = requested
            if item["itemId"] == CREDITS_ITEM:
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
                if requested < 0 and toggles.free_purchases:
                    applied = 0
                elif requested > 0 and offer.get("type") == "progression":
                    applied = round(requested * toggles.reward_credit_multiplier)
<<<<<<< HEAD
            deltas.append((item_id, requested, applied))
=======
            deltas.append((item["itemId"].lower(), requested, applied))
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8

        reason = "purchase" if offer.get("type") == "shop" else (offer.get("type") or "offer")
        now = iso_now()
        changes: list[Change] = []
        with self.repos.db.transaction():
            for item_id, _requested, applied in deltas:
                before = self.repos.inventory.quantity(profile_id, item_id)
                after = before + applied
                if after < 0:
                    raise EconomyError(400, 1002, f"not enough of item {item_id} "
                                                  f"(have {before}, need {-applied})")
                changes.append(Change(item_id, applied, before, after))
            for c in changes:
                self.repos.inventory.set(profile_id, c.item_id, c.after, last_modified=now)
                self.repos.ledger.add(profile_id, c.item_id, c.delta, c.after, reason, offer_id)

        reply = {
            "primaryStoreItemQuantity": 0,
            "primaryStoreItemIsConsumable": False,
            "items": [{"quantityBefore": c.before, "spaceId": SPACE_ID, "profileId": profile_id,
                       "itemId": c.item_id, "quantity": c.after, "expirationDate": None,
                       "lastModified": now, "expirationDetails": []} for c in changes],
            "additionalDetails": [{"receivedItemId": item_id, "requestedItemId": item_id,
                                   "receivedQuantity": applied, "requestedQuantity": requested,
                                   "code": None, "description": None}
                                  for item_id, requested, applied in deltas],
            "transactionId": str(uuid.uuid4()),
        }
        log.info("%s %s offer %s (%s): %s", profile_id[:8], reason, offer_id, offer.get("nameId"),
                 ", ".join(f"{c.item_id[:8]} {c.before}->{c.after}" for c in changes))
        return reply, changes

    def grant(self, profile_id: str, item_id: str, delta: int, reason: str = "grant") -> Change:
        """Admin/plugin: add (or remove) a quantity of an item."""
        item_id = item_id.lower()
        with self.repos.db.transaction():
            before = self.repos.inventory.quantity(profile_id, item_id)
            after = before + delta
            if after < 0:
                raise EconomyError(400, 1002, f"would go negative ({before} {delta:+})")
            self.repos.inventory.set(profile_id, item_id, after)
            self.repos.ledger.add(profile_id, item_id, delta, after, reason)
        return Change(item_id, delta, before, after)
