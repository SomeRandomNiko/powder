"""Game logic. Transports, the admin CLI and plugins all go through a Services instance."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import zipfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from ..core.events import EventBus
from ..core.ratelimit import FailureLimiter
from ..core.sessions import SessionRegistry
from ..db.database import Database
from ..db.repos import Repos
from ..fixtures.catalog import OfferCatalog
from ..fixtures.http import HttpFixtures
from ..fixtures.rmc import RmcFixtures
from ..gamedata import pack
from .accounts import AccountService
from .channels import ChannelService
from .cloudsaves import CloudSaveService
from .economy import EconomyService
from .entities import EntityService
from .matchmaking import MatchmakingService
from .seed import create_player
from .stats import StatsService

log = logging.getLogger("powder")

DB_NAME = "powder.db"
LEGACY_DB_NAME = "steep.db"                    # before the rename to Powder
MATCHMAKING_PUSH_DELAY_S = 0.3


def move_legacy_db(data_dir: Path) -> Path:
    """data/powder.db; if only a database from before the rename exists, move it (and its WAL files)."""
    db, old = data_dir / DB_NAME, data_dir / LEGACY_DB_NAME
    if not db.exists() and old.exists():
        for suffix in ("", "-wal", "-shm"):
            src = old.with_name(old.name + suffix)
            if src.exists():
                src.rename(db.with_name(db.name + suffix))
        log.info("moved the database %s to %s", old, db)
    return db


@dataclass
class Assets:
    """The game-data pack (gamedata_dir): non-personal server data the game needs, read-only. Every
    part is optional: without a pack the server runs, but the store is empty and configs are missing."""
    http: HttpFixtures = field(default_factory=lambda: HttpFixtures([]))
    rmc: RmcFixtures = field(default_factory=lambda: RmcFixtures({}))
    catalog: OfferCatalog = field(default_factory=lambda: OfferCatalog([]))
    actions: list[dict] = field(default_factory=list)                    # Ubisoft Club action definitions
    connect_http: HttpFixtures = field(default_factory=lambda: HttpFixtures([]))
    products: pack.ConnectProducts = field(default_factory=pack.ConnectProducts)
    manifest: dict | None = None

    @classmethod
    def load(cls, root: Path) -> "Assets":
        if not (root / "MANIFEST.json").exists():          # optional: no store catalogue, no Connect pages
            log.info("no game-data pack at %s: built-in replies (empty store, no challenge rewards, "
                     "no achievement names in Ubisoft Connect)", root)
            return cls()
        try:
            manifest = pack.read_manifest(root)
        except pack.PackError as e:
            log.warning("%s", e)
            return cls()
        changed = pack.verify_files(root, manifest)
        if changed:
            log.warning("game-data pack files changed since it was built: %s", ", ".join(changed))
        actions_path = root / "actions.json"
        return cls(http=HttpFixtures.load(root / "http.json"), rmc=RmcFixtures.load(root / "rmc.json"),
                   catalog=OfferCatalog.load(root / "offers.json"),
                   actions=json.loads(actions_path.read_text(encoding="utf-8")).get("actions", [])
                   if actions_path.exists() else [],
                   connect_http=HttpFixtures.load(root / "connect" / "http.json"),
                   products=pack.ConnectProducts.load(root / "connect" / "demux.json"),
                   manifest=manifest)

    @property
    def empty(self) -> bool:
        return self.manifest is None

    def _achievement_file(self, name: str) -> bytes | None:
        """A file from Ubisoft Connect's achievement definitions in the pack (a zip with '<lang>_loc.txt'
        files of 'id<TAB>name<TAB>description' lines and '<id>.png' icons)."""
        for e in self.connect_http.entries:
            if not (e.path.split("?")[0].endswith(".zip") and "/assets/" in e.path):
                continue
            try:
                with zipfile.ZipFile(io.BytesIO(e.body)) as z:
                    return z.read(name)
            except (zipfile.BadZipFile, KeyError):
                continue
        return None

    def achievements_file(self) -> str | None:
        """File name of Ubisoft Connect's achievement definitions in the pack (referenced in Steep's product
        configuration; Connect downloads it), or None without one."""
        for e in self.connect_http.entries:
            path = e.path.split("?")[0]
            if path.endswith(".zip") and "/assets/" in path:
                return path.rsplit("/", 1)[1]
        return None

    def achievement_names(self, lang: str = "en-US") -> dict[int, tuple[str, str]]:
        """{achievement id: (name, description)} of Steep's achievements, from the pack."""
        raw = self._achievement_file(f"{lang}_loc.txt")
        names = {}
        for line in raw.decode("utf-8-sig").splitlines() if raw else []:
            parts = line.split("\t")
            if len(parts) >= 3 and parts[0].isdigit():
                names[int(parts[0])] = (parts[1], parts[2])
        return names

    def achievement_icon(self, achievement_id: int) -> bytes | None:
        return self._achievement_file(f"{int(achievement_id)}.png")


@dataclass
class Services:
    config: Config
    db: Database
    assets: Assets
    repos: Repos = field(init=False)
    events: EventBus = field(default_factory=EventBus)
    sessions: SessionRegistry = field(default_factory=SessionRegistry)
    connect_clients: set = field(default_factory=set)     # live Ubisoft Connect demux connections
    connect_versions: dict = field(default_factory=dict)  # client IP -> Ubisoft Connect version it reported

    def __post_init__(self):
        self.repos = Repos(self.db)
        self.accounts = AccountService(self.config, self.repos, self.sessions, self.seed,
                                       self.default_player_id)
<<<<<<< HEAD
        self.economy = EconomyService(self.config, self.repos, self.assets.catalog, self.events,
                                      self.assets.http)
=======
        self.economy = EconomyService(self.config, self.repos, self.assets.catalog, self.events)
>>>>>>> 00fdf2af7461ba0f83de7b14801f1b7d4b9924e8
        self.stats = StatsService(self.repos)
        self.entities = EntityService(self.repos)
        self.matchmaking = MatchmakingService(self._push_matchmaking)
        self.channels = ChannelService(self._push_ws)
        self.cloudsaves = CloudSaveService(self.repos, self.entities, self.config.data_dir)
        self.login_failures = FailureLimiter()          # per client address: sign-ins and the account API

    def _push_matchmaking(self, profile_id: str, code: int, params: dict) -> None:
        """A matchmaking notification to a player's game over NEX. Sent a moment later, so it arrives
        after the reply to the call that caused it (as with Ubisoft's server)."""
        from ..transport.nex.rmc_codec import NOTIFICATION_METHOD, notification_event

        def send():
            if not self.sessions.push_nex(profile_id, "NotificationProtocol", NOTIFICATION_METHOD,
                                          notification_event("Matchmaking", code, params), call_id=0):
                log.warning("matchmaking: %s has no game connected, code %d not delivered", profile_id, code)
        try:
            asyncio.get_running_loop().call_later(MATCHMAKING_PUSH_DELAY_S, send)
        except RuntimeError:                    # no event loop (admin CLI, tests): send now
            send()

    def _push_ws(self, profile_id: str, notification_type: str, content: dict) -> None:
        """A UbiServices notification over the player's websocket(s) (Ubisoft Connect's and the game's)."""
        async def send():
            if not await self.sessions.push_ws(profile_id, notification_type, content):
                log.info("%s: %s has no websocket open, not delivered", notification_type, profile_id)
        try:
            asyncio.get_running_loop().create_task(send())
        except RuntimeError:                    # no event loop (admin CLI): nobody to tell
            pass

    def default_player_id(self) -> str:
        """Configured default, else the one stored (imported or created once) and kept. A database from
        before this was stored keeps its existing player (the first one created)."""
        if self.config.players.default:
            return self.config.players.default.lower()
        pid = self.repos.kv.get("server", "default_player")
        if pid is None:
            existing = sorted(self.repos.players.all(), key=lambda p: p.created_at)
            pid = existing[0].profile_id if existing else str(uuid.uuid4())
            self.repos.kv.set("server", "default_player", pid)
        return pid

    def seed(self, profile_id: str, name: str | None = None) -> None:
        create_player(profile_id, config=self.config, repos=self.repos, name=name)

    def reset(self, profile_id: str) -> None:
        """Wipe a player; they start again as a new player on their next login. An account that owns the
        player keeps it (same profile id and name; deleting the row would delete the account too)."""
        with self.db.transaction():
            account = self.repos.accounts.by_profile(profile_id)
            player = self.repos.players.get(profile_id)
            self.repos.players.delete(profile_id)
            self.repos.entities.clear(profile_id)
            self.repos.achievements.clear(profile_id)
            if account and player:
                self.seed(profile_id, name=player.name)
                self.repos.accounts.create(account.account_id, account.email, account.password_hash, profile_id)

    @classmethod
    def open(cls, config: Config, assets: Assets | None = None) -> "Services":
        """Open (or create) data/powder.db; a database from before the rename is moved there first."""
        db = Database(move_legacy_db(config.data_dir))
        db.migrate()
        if assets is None:
            if config.server.use_gamedata:
                assets = Assets.load(config.gamedata_dir)
            else:
                log.info("game-data pack switched off (use_gamedata = false): built-in replies only")
                assets = Assets()
        return cls(config=config, db=db, assets=assets)
