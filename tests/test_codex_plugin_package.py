"""Distribution checks run by the repository's offline test job."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import build_codex_plugin as package


class PluginPackageTests(unittest.TestCase):
    def test_committed_distribution_matches_sources(self):
        package.build(package.ROOT, check=True)
        directory = package.ROOT / package.PLUGIN
        interface = json.loads((directory / ".codex-plugin/plugin.json").read_text())["interface"]
        for key in ("logo", "composerIcon"):
            image = (directory / interface[key]).read_bytes()
            self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_check_reports_drift_without_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in (*package.SOURCES, "LICENSE", package.ICON):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(package.ROOT / name, root / name)
            package.build(root, check=False)
            package.build(root, check=True)

            entry = root / package.PLUGIN / package.SKILL / "SKILL.md"
            entry.write_text("stale")
            with self.assertRaisesRegex(ValueError, "out of date"):
                package.build(root, check=True)
            self.assertEqual(entry.read_text(), "stale")
            package.build(root, check=False)
            self.assertEqual(entry.read_bytes(), (root / "SKILL.md").read_bytes())

            extra = entry.with_name("scratchpad.md")
            extra.write_text("local")
            with self.assertRaisesRegex(ValueError, "unexpected package files"):
                package.build(root, check=True)
