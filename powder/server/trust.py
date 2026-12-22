"""The local CA in Windows' trusted roots (current user), which Ubisoft Connect needs.

Used by `powder-server admin trust` and by the launcher. Only the CA certificate is installed (never a key);
it is name-constrained to the Ubisoft domains, see tls.py. The current user's store needs no admin rights;
Windows itself asks the user to confirm an install.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import re
import subprocess
import sys
import warnings
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.utils import CryptographyDeprecationWarning

from .tls import CA_NAME, LEGACY_CA_NAMES


class TrustError(RuntimeError):
    pass


class _CERT_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("dwCertEncodingType", wintypes.DWORD),
        ("pbCertEncoded", ctypes.POINTER(ctypes.c_ubyte)),
        ("cbCertEncoded", wintypes.DWORD),
        ("pCertInfo", ctypes.c_void_p),
        ("hCertStore", ctypes.c_void_p),
    ]


def _enum_user_root_certs() -> list[tuple[str, str]]:
    """Return (SHA-1 thumbprint, RFC 4514 subject) for every cert in CurrentUser\\Root via CryptoAPI.

    Locale-independent: avoids parsing localized `certutil` output on non-English Windows.
    """
    if sys.platform != "win32":
        raise TrustError("only needed on Windows (Ubisoft Connect)")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    crypt32.CertOpenStore.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    crypt32.CertOpenStore.restype = ctypes.c_void_p
    crypt32.CertEnumCertificatesInStore.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CERT_CONTEXT)]
    crypt32.CertEnumCertificatesInStore.restype = ctypes.POINTER(_CERT_CONTEXT)
    crypt32.CertCloseStore.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    crypt32.CertCloseStore.restype = wintypes.BOOL

    CERT_STORE_PROV_SYSTEM_W = ctypes.c_void_p(10)
    CERT_SYSTEM_STORE_CURRENT_USER = 0x00010000
    CERT_STORE_READONLY_FLAG = 0x00008000
    store_name = ctypes.c_wchar_p("Root")
    store = crypt32.CertOpenStore(
        CERT_STORE_PROV_SYSTEM_W,
        0,
        None,
        CERT_SYSTEM_STORE_CURRENT_USER | CERT_STORE_READONLY_FLAG,
        ctypes.cast(store_name, ctypes.c_void_p),
    )
    if not store:
        err = ctypes.get_last_error()
        raise TrustError(f"cannot open CurrentUser\\Root store (win32 error {err})")

    certs: list[tuple[str, str]] = []
    ctx = ctypes.POINTER(_CERT_CONTEXT)()
    try:
        while True:
            ctx = crypt32.CertEnumCertificatesInStore(store, ctx)
            if not ctx:
                break
            der = ctypes.string_at(ctx.contents.pbCertEncoded, ctx.contents.cbCertEncoded)
            thumb = hashlib.sha1(der).hexdigest().upper()
            subject = ""
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", CryptographyDeprecationWarning)
                    subject = x509.load_der_x509_certificate(der).subject.rfc4514_string()
            except ValueError:
                pass
            certs.append((thumb, subject))
    finally:
        crypt32.CertCloseStore(store, 0)
    return certs


def thumbprint(ca_pem: Path) -> str:
    """SHA-1 thumbprint as Windows shows it."""
    return x509.load_pem_x509_certificate(ca_pem.read_bytes()).fingerprint(hashes.SHA1()).hex().upper()


def _certutil(*args: str) -> subprocess.CompletedProcess:
    if sys.platform != "win32":
        raise TrustError("only needed on Windows (Ubisoft Connect)")
    return subprocess.run(["certutil", "-user", *args], capture_output=True, text=True, errors="replace",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def trusted_thumbprints() -> set[str]:
    return {thumb for thumb, _ in _enum_user_root_certs()}


def is_trusted(ca_pem: Path) -> bool:
    return thumbprint(ca_pem) in trusted_thumbprints()


def install(ca_pem: Path) -> None:
    """Add the CA to the current user's trusted roots. Windows shows a confirmation dialog; declining it
    makes certutil fail, which raises TrustError."""
    r = _certutil("-addstore", "Root", str(ca_pem))
    if r.returncode or not is_trusted(ca_pem):
        raise TrustError(f"certificate not installed (certutil exit {r.returncode})")


def parse_store(out: str) -> list[tuple[str, str]]:
    """(SHA-1 thumbprint, subject) per certificate in `certutil -store` output."""
    certs = []
    for block in re.split(r"=+ [^\r\n]+ \d+ =+", out)[1:]:
        subject = (re.search(r"^[^:\r\n]+:\s*(.*CN=.*)$", block, re.M)
                   or re.search(r"^Subject:\s*(.*)$", block, re.M))
        thumb = re.search(r"\(sha1\):\s*([0-9a-fA-F ]+)", block, re.I)
        if subject and thumb:
            certs.append((thumb.group(1).replace(" ", "").upper(), subject.group(1).strip()))
    return certs


def installed_cas(names: tuple[str, ...] = (CA_NAME, *LEGACY_CA_NAMES)) -> list[tuple[str, str]]:
    """Every trusted root issued by a Powder server (any data folder's CA has one of these names)."""
    return [(t, s) for t, s in _enum_user_root_certs()
            if any(f"CN={n}" in s for n in names)]


def remove_thumbprint(thumb: str) -> None:
    """Remove one trusted root; Windows shows a confirmation dialog, declining raises TrustError."""
    r = _certutil("-delstore", "Root", thumb)
    if r.returncode or thumb in trusted_thumbprints():
        raise TrustError(f"certificate not removed (certutil exit {r.returncode})")


def remove(ca_pem: Path) -> None:
    thumb = thumbprint(ca_pem)
    if thumb in trusted_thumbprints():
        remove_thumbprint(thumb)


def other_tool_roots() -> list[str]:
    """Trusted roots from capture tooling that should not linger (e.g. mitmproxy)."""
    return ["mitmproxy"] if any("CN=mitmproxy" in s for _, s in _enum_user_root_certs()) else []
