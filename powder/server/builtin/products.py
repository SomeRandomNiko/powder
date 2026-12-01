"""Steep's owned-games entries for Ubisoft Connect, without a game-data pack.

Connect only starts a game it finds in the player's owned games. The entries' ids and numbers come from
product_table.py; their product configuration (YAML, field 17) is written here, with only what Connect
needs to start Steep: how to launch it (Steam, or Steep.exe from Connect's install folder), its app and
space ids, no cloud saves, and the achievement definitions file if the server has one. Names, images and
links of the real configuration are left out (Connect's library then shows less).
"""
from __future__ import annotations

from ..constants import APP_ID, SPACE_ID
from ..transport.demux import pb
from .product_table import KINDS, PRODUCTS

<<<<<<< HEAD
PRODUCT_ID = 1
CD_KEY = 2
PRODUCT_TYPE = 8
STATE = 13
PRODUCT_CONFIG = 17
OWNED = 20
LOCKED_BY_SUBSCRIPTION = 23
ACTIVE_BRANCH_ID = 25
AVAILABLE_BRANCHES = 26
ACTIVATION_IDS = 27
DEFAULT_ACTIVATION_IDS = (4599, 14382)          # Steep's Steam (3280) and Ubisoft Connect (3279) activations
BASE_GAME_IDS = frozenset({3279, 3280})
=======
PRODUCT_CONFIG = 17
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
STEAM_APP_ID = 460920

_COMMON = """\
  installer:
    game_identifier: Steep
  digital_distribution:
    version: 0
  cloud_saves: {cloud_saves}
{achievements}  app_id: {app_id}
  space_id: {space_id}
"""

CONNECT_GAME = """\
version: 2.0
root:
  name: Steep
  start_game:
    online:
      overlay_required: yes
      overlay_supported: yes
      executables:
      - shortcut_name: Steep
        path:
          relative: steep.exe
        working_directory:
          register: HKEY_LOCAL_MACHINE\\SOFTWARE\\Ubisoft\\Launcher\\Installs\\{product_id}\\InstallDir
""" + _COMMON + "localizations: {{}}\n"

STEAM_GAME = """\
version: 2.0
root:
  name: Steep
  start_game:
    steam:
      overlay_required: yes
      overlay_supported: yes
      steam_app_id: {steam_app_id}
      steam_installation_status_register: HKEY_LOCAL_MACHINE\\SOFTWARE\\Valve\\Steam\\InstallPath
      game_installation_status_register: HKEY_CURRENT_USER\\SOFTWARE\\Valve\\Steam\\Apps\\{steam_app_id}\\Installed
  third_party_platform:
    name: Steam
""" + _COMMON + "localizations: {{}}\n"

ADDON = "version: 2.0\nroot:\n  name: {name}\n  is_visible: {visible}\n{ulc}localizations: {{}}\n"


def _yaml(product_id: int, fields: list, cloud_saves: bool, achievements_file: str | None) -> bytes:
    kind = KINDS.get(product_id, "none")
    if kind == "game":
        steam = pb.first(fields, 7) == 3                       # target partner: Steam
        achievements = (f"  uplay:\n    achievements: {achievements_file}\n    achievements_sync_id: STP\n"
                        if achievements_file else "")
        text = (STEAM_GAME if steam else CONNECT_GAME).format(
            product_id=product_id, steam_app_id=STEAM_APP_ID, cloud_saves="yes" if cloud_saves else "no",
            achievements=achievements, app_id=APP_ID, space_id=SPACE_ID)
    elif kind == "dlc":
        text = ADDON.format(name=f"Steep add-on {product_id}", visible="yes", ulc="")
    elif kind == "ulc":
        text = ADDON.format(name="", visible="no", ulc="  is_ulc: yes\n")
    else:
        return b""
    return text.replace("\n", "\r\n").encode()


<<<<<<< HEAD
def mark_addon_owned(fields: list, activation_ids: tuple[int, ...] = DEFAULT_ACTIVATION_IDS) -> tuple[list, bool]:
    """Ensure a Steep DLC/ULC add-on entry is marked owned and playable, leaving base games untouched.

    Base game entries (3279 / 3280, product_type 0) keep their existing ownership state so the base
    game check is preserved. Add-on entries (product_type 1, or known DLC/ULC ids) receive the exact
    ownership fields Ubisoft Connect expects on owned add-ons (state=3, owned=1, live branch, activations).
    """
    pid = pb.first(fields, PRODUCT_ID)
    ptype = pb.first(fields, PRODUCT_TYPE)
    if pid in BASE_GAME_IDS or ptype == 0:
        return fields, False
    is_addon = ptype == 1 or (ptype is None and KINDS.get(pid) in ("dlc", "ulc"))
    if not is_addon:
        return fields, False
    if pb.first(fields, OWNED) == 1 and pb.first(fields, STATE) == 3:
        return fields, False

    out = list(fields)
    present = {f[0] for f in out}
    if CD_KEY not in present:
        out.append((CD_KEY, b""))
    out = pb.replace(out, STATE, 3)
    out = pb.replace(out, OWNED, 1)
    out = pb.replace(out, LOCKED_BY_SUBSCRIPTION, 0)
    if AVAILABLE_BRANCHES not in present:
        branch = pb.first(out, ACTIVE_BRANCH_ID)
        if isinstance(branch, int) and branch:
            out.append((AVAILABLE_BRANCHES, [(1, branch), (2, "live")]))
    if ACTIVATION_IDS not in present:
        for aid in activation_ids:
            out.append((ACTIVATION_IDS, aid))
    for flag in (29, 33, 36, 37, 38, 39):
        if flag not in present:
            out.append((flag, 0))
    out.sort(key=lambda f: f[0])
    return out, True


def entries(cloud_saves: bool = False, achievements_file: str | None = None,
            unlock_dlcs: bool = True) -> list[bytes]:
    """The encoded product messages of Steep, its Steam entry and its add-ons."""
    out = []
    for fields in PRODUCTS:
        pid = pb.first(fields, PRODUCT_ID)
        config = _yaml(pid, fields, cloud_saves, achievements_file)
        updated = [(n, config if n == PRODUCT_CONFIG else v) for n, v in fields]
        if unlock_dlcs:
            updated, _ = mark_addon_owned(updated)
        out.append(pb.encode(updated))
=======
def entries(cloud_saves: bool = False, achievements_file: str | None = None) -> list[bytes]:
    """The encoded product messages of Steep, its Steam entry and its add-ons."""
    out = []
    for fields in PRODUCTS:
        pid = pb.first(fields, 1)
        config = _yaml(pid, fields, cloud_saves, achievements_file)
        out.append(pb.encode([(n, config if n == PRODUCT_CONFIG else v) for n, v in fields]))
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
    return out
