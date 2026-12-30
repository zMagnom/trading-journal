"""Run ONCE. Creates your private signing key and writes the public half into journal/version.py.
Needs openssl (included with Git for Windows: run this from Git Bash)."""
import re
import subprocess
from pathlib import Path

key = Path("update-private-key.pem")
if key.exists():
    raise SystemExit(f"{key} already exists. Replacing it would stop installed apps from updating.")
subprocess.run(["openssl", "genrsa", "-out", str(key), "3072"], check=True)
out = subprocess.run(["openssl", "rsa", "-in", str(key), "-noout", "-modulus"],
                     check=True, capture_output=True, text=True).stdout
modulus = int(out.strip().split("=")[1], 16)
version = Path("journal/version.py")
version.write_text(re.sub(r"UPDATE_KEY = \d+", f"UPDATE_KEY = {modulus}", version.read_text()))
print(f"Public key saved to {version}. Keep {key} secret and backed up. Never commit it.")
