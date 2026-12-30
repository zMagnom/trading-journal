"""Used by the build: checks the tag, then writes SHA256SUMS for signing."""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, ".")
from journal.version import UPDATE_KEY, UPDATE_REPO, VERSION  # noqa: E402

tag, repo = sys.argv[1], sys.argv[2]
if tag != f"v{VERSION}":
    raise SystemExit(f"Tag {tag} does not match VERSION {VERSION} in journal/version.py")
if UPDATE_REPO.lower() != repo.lower() or not UPDATE_KEY:
    raise SystemExit("Set UPDATE_REPO and run tools/make_key.py before releasing")
if len(sys.argv) > 3:
    digest = hashlib.sha256(Path(sys.argv[3]).read_bytes()).hexdigest()
    Path("SHA256SUMS").write_bytes(f"{digest}  TradingJournalSetup.exe\n0  version-{VERSION}\n".encode())
