"""Build or verify the installable Hacker Codex plugin using only the standard library."""

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = Path("plugins/hacker")
SKILL = Path("skills/hacker")
ICON = Path("assets/hacker-icon.png")
SOURCES = (
    "SKILL.md",
    "references/config-schema.ts",
    "references/corpus-format.md",
    "references/extensions.md",
    "references/hacker-core.md",
    "references/hacker-loop.md",
    "references/hacker-worker.md",
    "references/mutations.md",
    "references/stages.md",
    "references/task-optimizer.md",
    "examples/classifier.md",
    "scripts/semantic_bootstrap_ollama.py",
    "scripts/task_optimizer.py",
)


def payload(root):
    files = {}
    for name in SOURCES:
        source = root / name
        files[SKILL / name] = (source.read_bytes(), bool(source.stat().st_mode & 0o111))
    files[Path("LICENSE")] = ((root / "LICENSE").read_bytes(), False)
    files[ICON] = ((root / ICON).read_bytes(), False)
    entrypoint = files[SKILL / "SKILL.md"][0].decode()
    frontmatter = entrypoint.split("\n---\n", 1)[0]
    version = re.search(r'^  version: "([^"]+)"$', frontmatter, re.MULTILINE)
    if not version:
        raise ValueError("Missing metadata.version in SKILL.md")
    manifest = {
        "name": "hacker",
        "version": version[1],
        "description": "Improve a candidate through bounded, single-change experiments and full-corpus comparisons.",
        "author": {"name": "ERerGB"},
        "license": "MIT",
        "skills": "./skills/",
        "interface": {
            "displayName": "Hacker",
            "logo": f"./{ICON.as_posix()}",
            "composerIcon": f"./{ICON.as_posix()}",
            "shortDescription": "Run bounded experiments with a project’s own scorer and corpus.",
            "category": "Productivity",
        },
    }
    files[Path(".codex-plugin/plugin.json")] = ((json.dumps(manifest, indent=2) + "\n").encode(), False)
    return files


def build(root, check):
    directory = root / PLUGIN
    files = payload(root)
    current = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink in package: {path}")
        if path.is_file():
            current.add(path.relative_to(directory))
    extra = current - files.keys()
    if extra:
        raise ValueError("Remove unexpected package files before building: " + ", ".join(map(str, sorted(extra))))

    outdated = []
    for name, (content, executable) in files.items():
        destination = directory / name
        if name in current and destination.read_bytes() == content:
            if bool(destination.stat().st_mode & 0o111) == executable:
                continue
        outdated.append(name)
        if not check:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            destination.chmod(0o755 if executable else 0o644)
    if check and outdated:
        raise ValueError("Package is out of date: " + ", ".join(map(str, outdated)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report distribution drift without writing files")
    args = parser.parse_args()
    try:
        build(ROOT, args.check)
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
