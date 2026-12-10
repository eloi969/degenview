"""Windows integration tests with local Git repositories and synthetic profiles."""

from contextlib import closing
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


UPDATER = Path(__file__).with_name("Mettre-a-jour-DegenView-MT5.py")


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        area = self.enterContext(tempfile.TemporaryDirectory(prefix="mt5-update-"))
        self.root = Path(area)
        self.work = self.root / "work"
        self.work.mkdir()
        self.upstream = self.root / "upstream"
        self.upstream.mkdir()
        functions = runpy.run_path(str(UPDATER))
        self.updater = functions["prepare"].__globals__
        self.launcher = self.root / "Lancer-DegenView-MT5.ps1"
        self.updater.update(ROOT=self.root, WORK=self.work, LAUNCHER=self.launcher,
                            UPSTREAM=str(self.upstream))
        self.running = False
        self.fail_new_start = False
        self.launches = []
        self.updater.update(running=lambda: self.running,
                            start_launcher=self.start_simulated_launcher,
                            check_calendar=lambda: None,
                            check_pine=lambda *_: None,
                            toolchain=lambda: {"CARGO_TARGET_DIR": str(self.work)},
                            build=self.build_stub_files)

        self.current = self.updater["checkout"]("rc49")
        git = self.git
        git(self.upstream, "init", "--initial-branch=main")
        self.write_manifest(self.upstream, "0.6.0-rc.49")
        git(self.upstream, "add", "Cargo.toml")
        git(self.upstream, "commit", "-m", "Upstream base")
        git(self.root, "clone", str(self.upstream), str(self.current))
        self.write_manifest(self.current, "0.6.0-rc.49", mt5=True)
        (self.current / "mt5-local.txt").write_text("local development", encoding="utf-8")
        git(self.current, "add", "Cargo.toml", "mt5-local.txt")
        git(self.current, "commit", "-m", "Local adaptations")

        self.original = self.updater["profile"]("rc49")
        self.original.mkdir()
        (self.original / "layout.json").write_text('{"layout":"fixture"}', encoding="utf-8")
        (self.original / "alert_runtime.lock").touch()
        (self.original / "startup.log").write_text(
            "DegenView 0.6.0-rc.49 (old)\nfirst frame presented\n", encoding="utf-8",
        )
        os.utime(self.original / "startup.log", (1_700_000_000, 1_700_000_000))
        self.original_launcher = (
            'DegenView-MT5-rc49-bin\\degenview-calendar-settings-cot.exe\n'
            'DegenView-MT5-production-rc49\n'
        ).encode("utf-8")
        self.launcher.write_bytes(self.original_launcher)
        binaries = self.updater["binaries"]("rc49")
        binaries.mkdir()
        (binaries / "DegenView.ico").write_bytes(b"fixture icon")

    def git(self, repo, *args):
        subprocess.run(
            [self.updater["git_exe"](), "-c", "user.name=Updater Test",
             "-c", "user.email=updater-test@example.invalid", "-c", "commit.gpgsign=false",
             "-c", "tag.gpgsign=false", *args],
            cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    @staticmethod
    def write_manifest(repo, version, *, mt5=False):
        features = '\n[features]\ndefault = ["mt5-local"]\nmt5-local = []\n' if mt5 else ""
        (repo / "Cargo.toml").write_text(
            f'[package]\nversion = "{version}"\n{features}', encoding="utf-8",
        )

    def build_stub_files(self, _repo, _environment):
        debug = self.work / "debug"
        debug.mkdir(exist_ok=True)
        (debug / "degenview.exe").write_bytes(b"placeholder for DegenView")
        (debug / "degenview-pine-check.exe").write_bytes(b"placeholder for the Pine diagnostic")

    def start_simulated_launcher(self):
        key = self.updater["launcher_key"](self.launcher.read_text(encoding="utf-8"))
        self.launches.append(key)
        if key == "rc50" and self.fail_new_start:
            return SimpleNamespace(poll=lambda: 1)
        log = self.updater["profile"](key) / "startup.log"
        log.write_text(f"DegenView 0.6.0-rc.{key[2:]} (test)\nfirst frame presented\n", encoding="utf-8")
        self.running = True
        return SimpleNamespace(poll=lambda: 0)

    def prepare_candidate(self):
        self.write_manifest(self.upstream, "0.6.0-rc.50")
        (self.upstream / "upstream.txt").write_text("upstream change", encoding="utf-8")
        self.git(self.upstream, "add", "Cargo.toml", "upstream.txt")
        self.git(self.upstream, "commit", "-m", "New upstream version")
        self.git(self.upstream, "tag", "-a", "v0.6.0-rc.50", "-m", "Test release")
        candidate = self.updater["checkout"]("rc50")

        with self.assertRaisesRegex(ValueError, "Fusion interrompue"):
            self.updater["prepare"]()
        self.assertTrue((candidate / ".git/MERGE_HEAD").is_file())
        self.assertEqual(self.launcher.read_bytes(), self.original_launcher)
        self.write_manifest(candidate, "0.6.0-rc.50", mt5=True)
        self.git(candidate, "add", "Cargo.toml")
        self.git(candidate, "commit", "-m", "Resolve simulated conflict")
        self.updater["prepare"]()
        self.assertEqual((candidate / "mt5-local.txt").read_text(encoding="utf-8"), "local development")
        self.assertEqual((candidate / "upstream.txt").read_text(encoding="utf-8"), "upstream change")
        self.updater["install"](check_only=True)

    def seed_profile(self):
        database = self.enterContext(closing(sqlite3.connect(self.original / "degenview.sqlite")))
        database.execute("PRAGMA journal_mode=WAL")
        database.execute("CREATE TABLE layout (name TEXT)")
        database.execute("INSERT INTO layout VALUES ('saved before the update')")
        database.commit()
        self.assertTrue((self.original / "degenview.sqlite-wal").is_file())

    def assert_profile(self, folder, layout):
        with closing(sqlite3.connect(folder / "degenview.sqlite")) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT name FROM layout").fetchone(), (layout,))
        self.assertEqual((folder / "layout.json").read_text(encoding="utf-8"), '{"layout":"fixture"}')
        self.assertFalse((folder / "alert_runtime.lock").exists())

    def test_backup_copies_committed_wal_data_and_excludes_runtime_files(self):
        self.seed_profile()
        backup = self.root / "backup"
        target = self.root / "target"
        self.updater["copy_profile"](self.original, backup, target)

        for folder in (backup, target):
            self.assertFalse((folder / "degenview.sqlite-wal").exists())
            self.assertFalse((folder / "degenview.sqlite-shm").exists())
            self.assert_profile(folder, "saved before the update")
        self.assertTrue((backup / "startup.log").is_file())
        self.assertFalse((target / "startup.log").exists())

    def test_install_then_return_uses_the_previous_profile(self):
        self.seed_profile()
        self.prepare_candidate()
        self.updater["install"]()
        target = self.updater["profile"]("rc50")
        self.assert_profile(target, "saved before the update")
        with closing(sqlite3.connect(target / "degenview.sqlite")) as db:
            db.execute("UPDATE layout SET name = 'saved after the update'")
            db.commit()
        self.running = False
        self.updater["previous"]()

        self.assertEqual(self.launches, ["rc50", "rc49"])
        self.assertEqual(self.launcher.read_bytes(), self.original_launcher)
        with closing(sqlite3.connect(self.original / "degenview.sqlite")) as db:
            self.assertEqual(db.execute("SELECT name FROM layout").fetchone(), ("saved before the update",))
        self.assert_profile(target, "saved after the update")

    def test_failed_start_restores_launcher_and_can_retry_with_migrated_profile(self):
        self.seed_profile()
        self.prepare_candidate()
        self.fail_new_start = True
        with self.assertRaisesRegex(ValueError, "a renvoyé une erreur"):
            self.updater["install"]()

        self.assertEqual(self.launches, ["rc50", "rc49"])
        self.assertEqual(self.launcher.read_bytes(), self.original_launcher)
        self.assert_profile(self.updater["profile"]("rc50"), "saved before the update")
        self.running = False
        self.fail_new_start = False
        with patch("builtins.input", return_value="o"):
            self.updater["install"]()
        self.assertEqual(self.launches, ["rc50", "rc49", "rc50"])
        self.assertEqual(self.updater["launcher_key"](self.launcher.read_text(encoding="utf-8")), "rc50")

    def test_install_refuses_to_change_launcher_when_degenview_is_open(self):
        self.prepare_candidate()
        self.running = True
        with self.assertRaisesRegex(ValueError, "Fermez DegenView"):
            self.updater["install"]()

        self.assertEqual(self.launcher.read_bytes(), self.original_launcher)
        self.assertFalse(self.updater["profile"]("rc50").exists())
        self.assertEqual(self.launches, [])
