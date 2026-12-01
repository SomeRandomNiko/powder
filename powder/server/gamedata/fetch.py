"""Build a minimal Steep game-data pack directly from Ubisoft's UbiServices API using your own account.

    powder-server gamedata fetch [out_dir]

Fetches ONLY game-wide Steep catalogue data (offers + configs/primarystore) from official
public-ubiservices.ubi.com — never saves your credentials or personal data — and writes a verified
gamedata/ pack (with empty stubs for the optional Connect/NEX files, which Powder's built-in handlers
already provide).

Requires Powder's hosts-file redirect to be OFF first (`powder --restore` or "Restore system...").
"""
from __future__ import annotations

import base64
import datetime
import getpass
import ipaddress
import json
import shutil
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ..constants import APP_ID, CONNECT_APP_ID, SANDBOX, SPACE_ID
from . import pack, privacy

UBI_HOST = "public-ubiservices.ubi.com"
BASE_URL = f"https://{UBI_HOST}"
USER_AGENT = "Massgate"
LOGIN_APP_IDS = (APP_ID, CONNECT_APP_ID, "39baebad-39e5-4552-8c25-2c9b919064e2")
OFFER_QUERIES = (
    {"type": "shop"},
    {"type": "progression"},
    {"type": "consumption"},
    {"tags": "MANDATORY_TOKEN"},
    {"tags": "REWARDS"},
    {"tags": "STEEP"},
    {"tags": "TICKET"},
    {"tags": "COSUTME"},
    {"tags": "SKI"},
    {"tags": "SNOWBOARD"},
    {"tags": "WINGSUIT"},
    {"tags": "ROCKETWINGSUIT"},
    {"tags": "PARAGLIDE"},
    {"tags": "SLED"},
    {"tags": "SPEEDRIDING"},
    {"tags": "BASEJUMP"},
)


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Session:
    ticket: str
    session_id: str
    app_id: str
    markers: frozenset[str]


def check_not_redirected(host: str = UBI_HOST) -> None:
    """Refuse to run if the hosts file still points Ubisoft at localhost (Powder)."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as e:
        raise FetchError(f"cannot resolve {host}: {e} (check your internet connection)") from None
    for _, _, _, _, sockaddr in infos:
        try:
            if ipaddress.ip_address(sockaddr[0]).is_loopback:
                raise FetchError(
                    f"{host} currently resolves to {sockaddr[0]} (Powder's hosts-file redirect is active).\n"
                    "Run 'python -m powder --restore' (or click 'Restore system...' in Powder) first, "
                    "then run this command again."
                )
        except ValueError:
            continue


def _http_request(method: str, path: str, headers: dict[str, str], body: bytes | None = None,
                  timeout: float = 30.0) -> tuple[int, str, bytes]:
    req = urllib.request.Request(f"{BASE_URL}{path}", data=body, method=method,
                                 headers={"User-Agent": USER_AGENT, "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type") or "application/json"
            return resp.status, ctype, resp.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        msg = raw.decode("utf-8", "replace")[:300]
        raise FetchError(f"HTTP {e.code} for {method} {path}: {msg}") from None
    except OSError as e:
        raise FetchError(f"network error for {method} {path}: {e}") from None


def login(email: str, password: str, *, code_prompt=None, app_id: str | None = None,
          request_fn=_http_request) -> Session:
    """Sign in to official UbiServices with Basic auth (supporting 2FA) -> Session."""
    basic = base64.b64encode(f"{email}:{password}".encode("utf-8")).decode("ascii")
    app_ids = (app_id,) if app_id else LOGIN_APP_IDS
    last_err: FetchError | None = None
    data = None
    used_app = app_ids[0]
    for candidate in app_ids:
        used_app = candidate
        try:
            _, _, raw = request_fn(
                "POST", "/v3/profiles/sessions",
                {"Authorization": f"Basic {basic}", "Ubi-AppId": candidate, "Content-Type": "application/json"},
                b"{}",
            )
            data = json.loads(raw)
            break
        except FetchError as e:
            last_err = e
            if "HTTP 401" in str(e):
                raise FetchError("Ubisoft sign-in failed (invalid email or password)") from None
            continue
    if data is None:
        raise last_err or FetchError("Ubisoft sign-in failed")

    if not data.get("ticket") and data.get("twoFactorAuthenticationTicket"):
        if code_prompt is None:
            raise FetchError("2-Step Verification code required")
        code = code_prompt().strip()
        if not code:
            raise FetchError("2-Step Verification cancelled")
        tfa = data["twoFactorAuthenticationTicket"]
        _, _, raw = request_fn(
            "POST", "/v3/profiles/sessions",
            {"Authorization": f"ubi_2fa_v1 t={tfa}", "Ubi-2faCode": code,
             "Ubi-AppId": used_app, "Content-Type": "application/json"},
            b"{}",
        )
        data = json.loads(raw)

    ticket = data.get("ticket")
    if not ticket:
        raise FetchError(f"Ubisoft sign-in did not return a session ticket: {data.get('message') or 'unknown error'}")
    markers = {
        str(v) for v in (email, data.get("profileId"), data.get("userId"),
                         data.get("nameOnPlatform"), ticket, data.get("sessionId"))
        if v and len(str(v)) >= 6
    }
    return Session(ticket=ticket, session_id=str(data.get("sessionId") or ""), app_id=used_app,
                   markers=frozenset(markers))


def _auth_headers(session: Session) -> dict[str, str]:
    headers = {
        "Authorization": f"Ubi_v1 t={session.ticket}",
        "Ubi-AppId": APP_ID,
        "Ubi-LocaleCode": "en-US",
    }
    if session.session_id:
        headers["Ubi-SessionId"] = session.session_id
    return headers


def fetch_offers(session: Session, *, request_fn=_http_request, progress=None) -> list[dict]:
    """Fetch every Steep store/reward offer across all offer queries, deduplicated by offerId."""
    headers = _auth_headers(session)
    offers: list[dict] = []
    seen: set[str] = set()
    limit = 100
    last_err: FetchError | None = None
    for extra in OFFER_QUERIES:
        offset = 0
        while True:
            params = {**extra, "offset": str(offset), "limit": str(limit)}
            path = f"/v1/spaces/{SPACE_ID}/offers?{urllib.parse.urlencode(params)}"
            try:
                _, _, raw = request_fn("GET", path, headers)
            except FetchError as e:
                last_err = e
                break
            page = json.loads(raw).get("offers") or []
            if not page:
                break
            for o in page:
                oid = o.get("offerId")
                if oid and oid not in seen:
                    seen.add(oid)
                    offers.append(o)
            if progress:
                progress(len(offers), extra, offset)
            if len(page) < limit:
                break
            offset += limit
    if not offers and last_err is not None:
        raise last_err
    return offers


def fetch_primarystore(session: Session, *, request_fn=_http_request) -> list[dict]:
    """Fetch Steep's configs/primarystore (and optional game-wide configs) as http.json fixtures."""
    headers = _auth_headers(session)
    entries: list[dict] = []
    paths = (
        (f"/v1/spaces/{SPACE_ID}/configs/primarystore", True),
        (f"/v1/spaces/{SPACE_ID}/items/all?fields=lastModified,sha256,md5", False),
        (f"/v4/spaces/{SPACE_ID}/configs/events", False),
    )
    for path, required in paths:
        try:
            status, ctype, raw = request_fn("GET", path, headers)
        except FetchError:
            if required:
                raise
            continue
        entries.append({
            "method": "GET",
            "host": UBI_HOST,
            "path": path,
            "status": status,
            "content_type": ctype.split(";", 1)[0].strip() or "application/json",
            "body_b64": base64.b64encode(raw).decode("ascii"),
        })
    return entries


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def write_pack(out: Path, *, http_entries: list[dict], offers: list[dict],
               markers: frozenset[str] = frozenset()) -> dict:
    """Write a complete, verified game-data pack to `out` (atomically) -> manifest."""
    if not offers:
        raise FetchError("no store offers were returned by Ubisoft; nothing written")
    tmp = out.with_name(out.name + ".building")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        (tmp / "connect").mkdir(parents=True)
        _write_json(tmp / "http.json", http_entries)
        _write_json(tmp / "offers.json", {"offers": offers})
        _write_json(tmp / "actions.json", {"actions": []})
        _write_json(tmp / "rmc.json", {})
        _write_json(tmp / "connect" / "http.json", [])
        _write_json(tmp / "connect" / "demux.json", {"patch_info": None, "products": []})

        findings = privacy.check(tmp, set(markers), allowed={APP_ID, SPACE_ID})
        if findings:
            raise FetchError("privacy check failed (personal data found in reply): " + ", ".join(findings[:10]))

        manifest = pack.write_manifest(tmp, {
            "built": datetime.date.today().isoformat(),
            "sandbox": SANDBOX,
            "app_id": APP_ID,
            "space_id": SPACE_ID,
            "contents": {
                "http.json": len(http_entries),
                "offers.json": len(offers),
                "actions.json": 0,
                "rmc.json": 0,
                "connect/http.json": 0,
                "connect/products": 0,
            },
        })
        pack.check(tmp)
        old = out.with_name(out.name + ".old")
        shutil.rmtree(old, ignore_errors=True)
        if out.exists():
            out.rename(old)
        tmp.rename(out)
        shutil.rmtree(old, ignore_errors=True)
        return manifest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_interactive(out: Path, *, ticket: str | None = None, session_id: str = "",
                    app_id: str | None = None, zip_out: Path | None = None) -> dict:
    """Interactive CLI flow: check DNS, sign in, fetch offers + primarystore, write & verify pack."""
    check_not_redirected()
    if ticket:
        session = Session(ticket=ticket.strip(), session_id=session_id.strip(),
                          app_id=app_id or APP_ID, markers=frozenset({ticket.strip()}))
    else:
        print("Sign in with your Ubisoft account (credentials are only sent to official")
        print(f"https://{UBI_HOST} and are never saved or logged).")
        email = input("Ubisoft email: ").strip()
        password = getpass.getpass("Ubisoft password: ")
        if not email or not password:
            raise FetchError("email and password are required")
        session = login(email, password, code_prompt=lambda: input("2-Step Verification code: "), app_id=app_id)
        print("Signed in to Ubisoft.")

    print("Fetching Steep primarystore DLC mappings...")
    http_entries = fetch_primarystore(session)
    print(f"  fetched {len(http_entries)} game config(s)")

    print("Fetching Steep store catalogue (all offers & rewards)...")
    offers = fetch_offers(
        session,
        progress=lambda n, q, off: print(f"  {n} offers collected...", end="\r", flush=True),
    )
    print(f"  collected {len(offers)} unique offers          ")

    manifest = write_pack(out, http_entries=http_entries, offers=offers, markers=session.markers)
    print(f"Pack written and verified at {out} ({len(offers)} offers, {len(http_entries)} configs).")
    if zip_out:
        pack.zip_pack(out, zip_out)
        print(f"Zipped pack to {zip_out}")
    return manifest
