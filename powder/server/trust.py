"""The local CA in Windows' trusted roots (current user), which Ubisoft Connect needs.

Used by `powder-server admin trust` and by the launcher. Only the CA certificate is installed (never a key);
it is name-constrained to the Ubisoft domains, see tls.py. The current user's store needs no admin rights;
Windows itself asks the user to confirm an install.
"""
from __future__ import annotations

import hashlib
import ssl
import subprocess
import sys
import warnings
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import NameOID

from .tls import CA_NAME, LEGACY_CA_NAMES


class TrustError(RuntimeError):
    pass


def thumbprint(ca_pem: Path) -> str:
    """SHA-1 thumbprint as Windows shows it."""
    return x509.load_pem_x509_certificate(ca_pem.read_bytes()).fingerprint(hashes.SHA1()).hex().upper()


def _require_windows() -> None:
    if sys.platform != "win32":
        raise TrustError("only needed on Windows (Ubisoft Connect)")


def _certutil(*args: str) -> subprocess.CompletedProcess:
    _require_windows()
    try:
        return subprocess.run(["certutil", "-user", *args], capture_output=True, text=True, errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        raise TrustError(f"could not run certutil: {e}") from e


def _certutil_detail(r: subprocess.CompletedProcess) -> str:
    lines = [line.strip() for line in f"{r.stdout}\n{r.stderr}".splitlines() if line.strip()]
    detail = f"certutil exit {r.returncode}"
    if lines:
        detail += f": {' / '.join(lines[-2:])}"
    return detail


def _root_store() -> list[bytes]:
    """DER-encoded X.509 certificates in the current user's trusted roots, read directly via Windows'
    CryptoAPI (independent of Windows' display language, unlike `certutil -store` text)."""
    _require_windows()
    return [raw for raw, encoding, _ in ssl.enum_certificates("ROOT") if encoding == "x509_asn"]


def _parse_der(raw: bytes) -> tuple[str, list[str]] | None:
    """(RFC 4514 subject, CN values) for a DER certificate, or None if unparseable."""
    with warnings.catch_warnings():
        # Windows' built-in Root store can contain legacy CAs with non-positive serial numbers.
        warnings.simplefilter("ignore")
        try:
            cert = x509.load_der_x509_certificate(raw)
        except ValueError:
            return None
    cns = [str(a.value) for a in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
    return cert.subject.rfc4514_string(), cns


def trusted_thumbprints() -> set[str]:
    return {hashlib.sha1(raw).hexdigest().upper() for raw in _root_store()}


def is_trusted(ca_pem: Path) -> bool:
    return thumbprint(ca_pem) in trusted_thumbprints()


def install(ca_pem: Path) -> None:
    """Add the CA to the current user's trusted roots. Windows shows a confirmation dialog; declining it
    makes certutil fail, which raises TrustError."""
    r = _certutil("-addstore", "Root", str(ca_pem))
    if r.returncode:
        raise TrustError(f"certificate not installed ({_certutil_detail(r)})")
    if not is_trusted(ca_pem):
        raise TrustError("certificate not installed (certutil succeeded, but it is not in the Root store)")


def installed_cas(names: tuple[str, ...] = (CA_NAME, *LEGACY_CA_NAMES)) -> list[tuple[str, str]]:
    """Every trusted root issued by a Powder server (any data folder's CA has one of these names)."""
    wanted = set(names)
    found, seen = [], set()
    for raw in _root_store():
        thumb = hashlib.sha1(raw).hexdigest().upper()
        if thumb in seen:
            continue
        parsed = _parse_der(raw)
        if parsed and wanted.intersection(parsed[1]):
            seen.add(thumb)
            found.append((thumb, parsed[0]))
    return found


def remove_thumbprint(thumb: str) -> None:
    """Remove one trusted root; Windows shows a confirmation dialog, declining raises TrustError."""
    thumb = thumb.replace(" ", "").upper()
    r = _certutil("-delstore", "Root", thumb)
    if r.returncode:
        raise TrustError(f"certificate not removed ({_certutil_detail(r)})")
    if thumb in trusted_thumbprints():
        raise TrustError("certificate not removed (still in the Root store)")


def remove(ca_pem: Path) -> None:
    thumb = thumbprint(ca_pem)
    if thumb in trusted_thumbprints():
        remove_thumbprint(thumb)


def other_tool_roots() -> list[str]:
    """Trusted roots from capture tooling that should not linger (e.g. mitmproxy)."""
    for raw in _root_store():
        parsed = _parse_der(raw)
        if parsed and "mitmproxy" in parsed[1]:
            return ["mitmproxy"]
    return []
