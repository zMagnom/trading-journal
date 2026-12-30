"""Check GitHub Releases for a newer version and verify it before running it.

An update is only run if its checksum file carries a valid RSA signature from your private key,
so a tampered download or a hijacked release cannot install itself.
"""
import hashlib
import json
import re
import sqlite3
import tempfile
import urllib.request
from pathlib import Path

from .version import UPDATE_KEY, UPDATE_REPO, VERSION

SETUP, SUMS, SIG = "TradingJournalSetup.exe", "SHA256SUMS", "SHA256SUMS.sig"
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")   # PKCS#1 v1.5


def parse(version):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    if not m:
        raise ValueError(f"Unexpected version '{version}'")
    return tuple(map(int, m.groups()))


def verify(message, signature, modulus, exponent=65537):
    size = (modulus.bit_length() + 7) // 8
    if modulus.bit_length() < 2048 or len(signature) != size:
        return False
    number = int.from_bytes(signature, "big")
    if number >= modulus:
        return False
    tail = SHA256_PREFIX + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail
    return pow(number, exponent, modulus).to_bytes(size, "big") == expected


def fetch(url, limit=200 * 1024 * 1024):
    if not url.startswith("https://"):
        raise ValueError("Updates must use HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": "TradingJournal"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download is unexpectedly large")
    return data


def check(current=VERSION, repo=UPDATE_REPO, get=fetch):
    """Return {'version', 'notes', 'assets'} if a newer release exists, else None."""
    if not repo:
        return None
    release = json.loads(get(f"https://api.github.com/repos/{repo}/releases/latest"))
    if parse(release["tag_name"]) <= parse(current):
        return None
    assets = {a["name"]: a["browser_download_url"] for a in release["assets"]}
    return {"version": release["tag_name"].lstrip("v"), "notes": release.get("body") or "",
            "assets": assets}


def download(update, key=UPDATE_KEY, get=fetch, folder=None):
    """Download and verify the installer; return its path. Raises if anything does not match."""
    assets = update["assets"]
    if not key or not {SETUP, SUMS, SIG} <= assets.keys():
        raise ValueError("This release is not signed, so it was not installed")
    sums = get(assets[SUMS])
    if not verify(sums, get(assets[SIG]), key):
        raise ValueError("Signature check failed, so nothing was installed")
    listed = {}
    for line in sums.decode().splitlines():
        digest, name = line.split()
        listed[name.lstrip("*")] = digest.lower()
    # The version line is signed too, so an old installer cannot be replayed as a new one.
    if listed.get("version-" + update["version"]) != "0":
        raise ValueError("Signed version does not match the release")
    data = get(assets[SETUP])
    if hashlib.sha256(data).hexdigest() != listed.get(SETUP):
        raise ValueError("Download is damaged or altered")
    path = Path(folder or tempfile.mkdtemp(prefix="journal-update-")) / SETUP
    path.write_bytes(data)
    return path


def backup(database, folder):
    """Copy the database safely before an update; keep the five newest copies."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"journal-before-update-from-{VERSION}.db"
    source, copy = sqlite3.connect(database), sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        source.close()
        copy.close()
    for old in sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime)[:-5]:
        old.unlink()
    return target
