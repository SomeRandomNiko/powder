"""ownership_service initialize: the games Ubisoft Connect thinks the player owns.

The reply lists products, each with its configuration as YAML (field 17). They come from the game-data
<<<<<<< HEAD
pack (connect/demux.json: Steep's Steam entry 3279, product 3280 and its add-ons), or from the built-in
table when no pack is installed. The YAML includes `cloud_saves: yes|no`; unless [server]
connect_cloud_saves is on, it is switched off: Connect then skips syncing instead of failing at launch
and exit.

When [gameplay] unlock_dlcs is enabled (the default), every Steep DLC/ULC add-on is marked owned and
playable without DLC ownership checks, while the base game entries (3279 / 3280) keep their existing
ownership state.
=======
pack (connect/demux.json: Steep's Steam entry 3279, product 3280 and its add-ons). The YAML includes
`cloud_saves: yes|no`; this server does not store cloud saves, so unless [server] connect_cloud_saves is
on, it is switched off: Connect then skips syncing instead of failing (and asking) at launch and exit.
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8

Reply layout: {1: {1 request_id, 2 initialize {1 result, 2 {1 product (repeated)}, 5 0, 6 0}}}
"""
from __future__ import annotations

import logging

from ...builtin import products as builtin_products
from . import pb
from .services import ServiceContext, ServiceRequest, handler, make_reply

log = logging.getLogger("powder.demux")

SERVICE = "ownership_service"
INITIALIZE = 2
<<<<<<< HEAD
PRODUCT_ASSOCIATIONS = 16
=======
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
PRODUCT_CONFIG = 17


def without_cloud_saves(products: list[bytes]) -> tuple[list[bytes], int]:
    """Products with `cloud_saves: yes` turned off in their configuration -> (products, number changed)."""
    out, changed = [], 0
    for value in products:
        fields = pb.decode(value)
        config = pb.first(fields, PRODUCT_CONFIG)
        if isinstance(config, bytes) and b"cloud_saves: yes" in config:
            fields = pb.replace(fields, PRODUCT_CONFIG, config.replace(b"cloud_saves: yes", b"cloud_saves: no"))
            value = pb.encode(fields)
            changed += 1
        out.append(value)
    return out, changed


<<<<<<< HEAD
def _base_game_owned(fields: list) -> bool:
    """True when `fields` is an owned Steep base game entry (3279 or 3280)."""
    pid = pb.first(fields, builtin_products.PRODUCT_ID)
    if pid not in builtin_products.BASE_GAME_IDS:
        return False
    owned = pb.first(fields, builtin_products.OWNED)
    if owned is not None:
        return bool(owned)
    return pb.first(fields, builtin_products.PRODUCT_TYPE) is None


def with_all_dlcs_owned(products: list[bytes], *, cloud_saves: bool = True,
                        achievements_file: str | None = None) -> tuple[list[bytes], int, int]:
    """Mark every Steep DLC/ULC add-on owned and add any missing built-in Steep add-ons.

    Requires at least one owned Steep base game entry (3279 or 3280) in `products`, keeping the base
    game ownership check intact. Returns (products, number_marked_owned, number_added).
    """
    decoded = [pb.decode(p) for p in products]
    if not any(_base_game_owned(f) for f in decoded):
        return products, 0, 0

    activation_ids = tuple(dict.fromkeys(
        v for f in decoded if _base_game_owned(f)
        for n, v, _ in f if n == builtin_products.ACTIVATION_IDS and isinstance(v, int)
    )) or builtin_products.DEFAULT_ACTIVATION_IDS

    marked = 0
    have_ids: set[int] = set()
    updated: list[list] = []
    for fields in decoded:
        pid = pb.first(fields, builtin_products.PRODUCT_ID)
        if isinstance(pid, int):
            have_ids.add(pid)
        fields, did_mark = builtin_products.mark_addon_owned(fields, activation_ids)
        if did_mark:
            marked += 1
        updated.append(fields)

    added_ids: list[int] = []
    for raw in builtin_products.entries(cloud_saves=cloud_saves, achievements_file=achievements_file,
                                        unlock_dlcs=True):
        fields = pb.decode(raw)
        pid = pb.first(fields, builtin_products.PRODUCT_ID)
        ptype = pb.first(fields, builtin_products.PRODUCT_TYPE)
        if not isinstance(pid, int) or pid in have_ids or pid in builtin_products.BASE_GAME_IDS or ptype != 1:
            continue
        updated.append(fields)
        have_ids.add(pid)
        added_ids.append(pid)

    if added_ids:
        for i, fields in enumerate(updated):
            if not _base_game_owned(fields):
                continue
            assoc = {v for n, v, _ in fields if n == PRODUCT_ASSOCIATIONS and isinstance(v, int)}
            missing = [pid for pid in added_ids if pid not in assoc]
            if missing:
                merged = list(fields) + [(PRODUCT_ASSOCIATIONS, pid) for pid in missing]
                merged.sort(key=lambda f: f[0])
                updated[i] = merged

    return [pb.encode(f) for f in updated], marked, len(added_ids)


=======
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
def initialize_body(products: list[bytes]) -> list:
    return [(1, 1), (2, [(1, p) for p in products]), (5, 0), (6, 0)]


@handler(SERVICE, INITIALIZE)
def initialize(ctx: ServiceContext, req: ServiceRequest) -> bytes | None:
    cloud_saves = ctx.services.config.server.connect_cloud_saves
<<<<<<< HEAD
    unlock_dlcs = ctx.services.config.toggles(ctx.profile_id).unlock_dlcs
    achievements_file = ctx.services.assets.achievements_file()
    products = ctx.services.assets.products.products
    if not products:                                    # no game-data pack: the server's own entries
        products = builtin_products.entries(cloud_saves=cloud_saves, achievements_file=achievements_file,
                                            unlock_dlcs=unlock_dlcs)
        log.info("demux owned games: %d products (built in, no game-data pack%s)",
                 len(products), ", all DLCs unlocked" if unlock_dlcs else "")
        return make_reply(req, INITIALIZE, initialize_body(products))
    if unlock_dlcs:
        products, marked, added = with_all_dlcs_owned(products, cloud_saves=cloud_saves,
                                                      achievements_file=achievements_file)
        if marked or added:
            log.info("demux owned games: unlocked %d DLC(s), added %d missing add-on(s)", marked, added)
=======
    products = ctx.services.assets.products.products
    if not products:                                    # no game-data pack: the server's own entries
        products = builtin_products.entries(cloud_saves=cloud_saves,
                                            achievements_file=ctx.services.assets.achievements_file())
        log.info("demux owned games: %d products (built in, no game-data pack)", len(products))
        return make_reply(req, INITIALIZE, initialize_body(products))
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
    if not cloud_saves:
        products, changed = without_cloud_saves(products)
        log.info("demux owned games: %d products, cloud saves switched off for %d", len(products), changed)
    return make_reply(req, INITIALIZE, initialize_body(products))
