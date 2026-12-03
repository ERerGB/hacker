import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/task_optimizer.py"


class TaskOptimizerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_cli(self, task, *args):
        return subprocess.run([sys.executable, str(SCRIPT), self.root / task, *args],
                              capture_output=True, text=True)

    def draft(self, name):
        path = self.root / (name + ".md")
        path.write_text(name, encoding="utf-8")
        return path

    def record(self, *args):
        result = self.run_cli("task", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def save(self, recipe, parent):
        return self.record("save", recipe, "--parent", parent)["revision"]

    def test_resume_retry_pin_and_restore(self):
        a, b = self.draft("直接检查"), self.draft("组合验证")
        self.assertIsNone(self.record("show")["revision"])
        first = self.save(a, "root")
        self.assertEqual(first, hashlib.sha256(b"hacker-optimizer\0root\0" + a.read_bytes()).hexdigest())
        self.assertEqual(self.save(a, "root"), first)
        self.assertEqual(self.save(a, first), first)
        second = self.save(b, first)
        third = self.save(a, second)
        self.assertEqual(len({first, second, third}), 3)
        self.assertEqual(self.record("show", "--revision", second),
                         {"revision": second, "parent": first, "recipe": "组合验证"})
        self.assertEqual(self.record("show"), {"revision": third, "parent": second, "recipe": "直接检查"})
        self.assertIsNone(json.loads(self.run_cli("other-task", "show").stdout)["revision"])
        for ref in ("1", first[:8], "f" * 64):
            self.assertNotEqual(self.run_cli("task", "show", "--revision", ref).returncode, 0)

    def test_existing_numeric_pins_survive_migration(self):
        directory = self.root / "task" / "optimizer"
        directory.mkdir(parents=True)
        old = directory / "1.md"
        old.write_bytes(b"first\r\n")
        (directory / "2.md").write_bytes(b"second")
        first = self.record("show", "--revision", "1")
        second = self.record("show")
        self.assertEqual(first["recipe"], "first\r\n")
        self.assertEqual(second["parent"], first["revision"])
        self.assertFalse((directory / "history.sqlite3").exists())
        third = self.save(self.draft("third"), "2")
        self.assertEqual(self.record("show")["parent"], second["revision"])
        self.assertEqual(self.record("show", "--revision", "1"), first)
        self.assertEqual(self.record("show", "--revision", second["revision"]), second)
        self.assertEqual(old.read_bytes(), b"first\r\n")
        self.assertNotEqual(third, second["revision"])
        self.assertNotEqual(self.run_cli("task", "show", "--revision", "3").returncode, 0)

    def test_incomplete_import_rolls_back(self):
        directory = self.root / "task" / "optimizer"
        directory.mkdir(parents=True)
        (directory / "2.md").write_bytes(b"second")
        recipe = self.draft("new")
        self.assertNotEqual(self.run_cli("task", "save", recipe, "--parent", "root").returncode, 0)
        (directory / "1.md").write_bytes(b"first")
        old_head = self.record("show")["revision"]
        self.save(recipe, old_head)
        self.assertEqual(self.record("show", "--revision", "2")["revision"], old_head)

    def test_detects_modified_snapshot(self):
        first = self.save(self.draft("original"), "root")
        with sqlite3.connect(self.root / "task/optimizer/history.sqlite3") as db:
            db.execute("UPDATE revisions SET recipe = ? WHERE id = ?", (b"changed", first))
        self.assertIn("hash mismatch", self.run_cli("task", "show", "--revision", first).stderr)

    def test_two_writers_cannot_fork(self):
        drafts = [self.draft("first"), self.draft("second")]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda p: self.run_cli("task", "save", p, "--parent", "root"), drafts))
        self.assertEqual(sorted(result.returncode for result in results), [0, 1])
        head = json.loads(self.run_cli("task", "show").stdout)
        self.assertRegex(head["revision"], r"^[0-9a-f]{64}$")
        self.assertIsNone(head["parent"])
        winner = next(i for i, result in enumerate(results) if result.returncode == 0)
        self.assertEqual(head["recipe"], drafts[winner].read_text(encoding="utf-8"))
