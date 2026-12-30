"""Install in disposable homes from local release files. No network calls."""

import hashlib
import io
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = tempfile.TemporaryDirectory(prefix="redtack-package-")
        cls.addClassCleanup(tree.cleanup)
        cls.repo = Path(tree.name)
        for folder in ("scripts", "memory", "examples/import"):
            shutil.copytree(ROOT / folder, cls.repo / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for item in ("redtack", "review", "LICENSE", "SECURITY.md", "demo.sh"):
            shutil.copy2(ROOT / item, cls.repo)
        (cls.repo / "memory" / "private.py").write_text("private = True")
        cls.package()
        cls.archive = next((cls.repo / "dist").glob("*.tar.gz"))

    @classmethod
    def package(cls):
        subprocess.run(
            ["sh", "scripts/package.sh"], cwd=cls.repo, capture_output=True, check=True
        )

    def setUp(self):
        home = tempfile.TemporaryDirectory(prefix="redtack demo ")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.exe = self.home / ".local" / "bin" / "redtack"
        self.env = {"HOME": str(self.home), "PATH": str(self.home)}
        # The installer and installed console script must ignore Python from PATH.
        shim = self.home / "python3"
        shim.write_text("#!/bin/sh\nexit 97\n")
        shim.chmod(0o700)

    def install(self, folder=None, ok=True):
        result = subprocess.run(
            ["/bin/sh", "-s", "--", "--from-dir", str(folder or self.archive.parent)],
            input=(ROOT / "install.sh").read_text(),
            text=True,
            env=self.env,
            cwd=self.home,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stderr

    def test_reproducible_package(self):
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.package()
        self.assertEqual(digest, hashlib.sha256(self.archive.read_bytes()).hexdigest())
        with tarfile.open(self.archive) as tar:
            self.assertNotIn("memory/private.py", tar.getnames())
            self.assertIn("memory/onboarding.py", tar.getnames())
            self.assertFalse(any("__pycache__" in path for path in tar.getnames()))

    def test_offline_install_is_repeatable_and_runs_with_an_untrusted_path(self):
        self.install()
        self.assertTrue(self.exe.is_symlink())
        for cmd in ("doctor", "demo"):
            result = subprocess.run(
                [self.exe, cmd], check=True, capture_output=True, env=self.env, cwd=self.home,
                timeout=30,
            )
            self.assertTrue(result.stdout)
        self.install()
        self.assertFalse(list(self.home.rglob("*.sqlite3")))

    def test_no_overwrite(self):
        self.exe.parent.mkdir(parents=True)
        self.exe.write_text("keep")
        self.install(ok=False)
        self.assertEqual(self.exe.read_text(), "keep")
        self.exe.unlink()
        self.exe.symlink_to(self.home / "other")
        self.install(ok=False)
        self.assertEqual(self.exe.readlink(), self.home / "other")

    def test_checksum_before_unpack(self):
        (self.home / self.archive.name).write_bytes(b"bad data")
        (self.home / (self.archive.name + ".sha256")).write_text("no digest")
        self.assertIn("checksum mismatch", self.install(self.home, ok=False))
        self.assertFalse(self.exe.exists())

    def test_traversal_and_symlinks_rejected(self):
        archive = self.home / self.archive.name
        for path in ("../escape", "memory/cli.py"):
            with self.subTest(path=path):
                with tarfile.open(archive, "w:gz") as tar:
                    member = tarfile.TarInfo(path)
                    if path == "memory/cli.py":
                        member.type = tarfile.SYMTYPE
                        member.linkname = "../../escape"
                    tar.addfile(member, io.BytesIO())
                digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                (self.home / (archive.name + ".sha256")).write_text(f"{digest}  {archive.name}\n")
                self.assertIn("Invalid archive entry", self.install(self.home, ok=False))
                self.assertFalse(self.exe.exists())
