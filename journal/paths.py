import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)   # True inside the packaged .exe
RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def data_dir():
    """The installed app keeps data outside its program folder, so updates never touch it."""
    if FROZEN:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "TradingJournal"
    return RESOURCES / "data"
