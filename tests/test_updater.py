import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from journal import updater  # noqa: E402


@unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
class Updates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        run = lambda *a: subprocess.run(["openssl", *a], cwd=d, check=True, capture_output=True, text=True).stdout
        run("genrsa", "-out", "k.pem", "2048")
        cls.key = int(run("rsa", "-in", "k.pem", "-noout", "-modulus").split("=")[1], 16)
        cls.exe = b"new installer"
        cls.sums = f"{hashlib.sha256(cls.exe).hexdigest()}  {updater.SETUP}\n0  version-1.1.0\n".encode()
        (d / "sums").write_bytes(cls.sums)
        run("dgst", "-sha256", "-sign", "k.pem", "-out", "sig", "sums")
        cls.sig = (d / "sig").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def get(self, **override):
        files = {updater.SETUP: self.exe, updater.SUMS: self.sums, updater.SIG: self.sig, **override}
        return lambda url: files[url]

    def update(self, version="1.1.0"):
        return {"version": version, "assets": {n: n for n in (updater.SETUP, updater.SUMS, updater.SIG)}}

    def test_good_update_downloads(self):
        path = updater.download(self.update(), self.key, self.get(), self.dir.name)
        self.assertEqual(path.read_bytes(), self.exe)

    def test_tampering_is_refused(self):
        for bad in ({updater.SETUP: b"evil"}, {updater.SUMS: self.sums + b"x  y\n"},
                    {updater.SIG: b"\0" * len(self.sig)}):
            with self.assertRaises(ValueError):
                updater.download(self.update(), self.key, self.get(**bad), self.dir.name)

    def test_old_installer_cannot_pose_as_new(self):
        with self.assertRaises(ValueError):
            updater.download(self.update("2.0.0"), self.key, self.get(), self.dir.name)

    def test_only_newer_versions_offered(self):
        get = lambda url: json.dumps({"tag_name": "v1.10.0", "assets": []})
        self.assertEqual(updater.check("1.9.0", "a/b", get)["version"], "1.10.0")
        self.assertIsNone(updater.check("1.10.0", "a/b", get))


if __name__ == "__main__":
    unittest.main()
